package com.example.dyslexiaapp.document;

import com.example.dyslexiaapp.quota.QuotaEnforcementService;
import org.apache.pdfbox.pdmodel.PDDocument;
import org.apache.pdfbox.pdmodel.PDPage;
import org.apache.pdfbox.pdmodel.PDPageContentStream;
import org.apache.pdfbox.pdmodel.common.PDRectangle;
import org.apache.pdfbox.pdmodel.font.PDType1Font;
import org.apache.pdfbox.pdmodel.font.Standard14Fonts;
import org.apache.poi.xwpf.usermodel.XWPFDocument;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;

import java.io.ByteArrayOutputStream;
import java.nio.charset.StandardCharsets;
import java.util.List;
import java.util.Optional;
import java.util.concurrent.atomic.AtomicInteger;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.anyInt;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

class DocumentExtractionServiceTest {
    private DocumentExtractionService service;

    @BeforeEach
    void setUp() {
        service = new DocumentExtractionService(new UnavailableHandwritingOcrClient(), 80, 120f);
    }

    @Test
    void extractsUtf8PlainTextIntoSchemaResponse() {
        String text = "Readable plain text.";

        DocumentExtractionResponse result = service.extract(text.getBytes(StandardCharsets.UTF_8),
                DocumentExtractionResponse.Format.TXT, "en-US", "trocr", "HANDWRITTEN_IMAGE");

        assertThat(result.schemaVersion()).isEqualTo(1);
        assertThat(result.sourceType()).isEqualTo("PLAIN_TEXT");
        assertThat(result.extractionEngine()).isEqualTo("utf8-plain");
        assertThat(result.rawText()).isEqualTo(text);
        assertThat(result.reconstructedText()).isEqualTo(text);
        assertThat(result.pageCount()).isEqualTo(1);
        assertThat(result.pages()).singleElement().satisfies(page -> {
            assertThat(page.pageNumber()).isEqualTo(1);
            assertThat(page.text()).isEqualTo(text);
            assertThat(page.confidence()).isEqualTo(1.0);
        });
        assertThat(result.wordSpans()).isEmpty();
    }

    @Test
    void extractsDocxParagraphsWithoutInventingSourcePagination() throws Exception {
        byte[] docxBytes;
        try (XWPFDocument document = new XWPFDocument(); ByteArrayOutputStream output = new ByteArrayOutputStream()) {
            document.createParagraph().createRun().setText("First paragraph.");
            document.createParagraph().createRun().setText("Second paragraph.");
            document.write(output);
            docxBytes = output.toByteArray();
        }

        DocumentExtractionResponse result = service.extract(docxBytes,
                DocumentExtractionResponse.Format.DOCX, "en-GB", "trocr", "HANDWRITTEN_IMAGE");

        assertThat(result.sourceType()).isEqualTo("DOCX");
        assertThat(result.extractionEngine()).isEqualTo("poi-docx");
        assertThat(result.pageCount()).isEqualTo(1);
        assertThat(result.rawText()).isEqualTo("First paragraph.\nSecond paragraph.");
        assertThat(result.pages()).singleElement().satisfies(page -> assertThat(page.pageNumber()).isEqualTo(1));
    }

    @Test
    void detectsScannedPdfAndUsesExplicitFallbackWhenOcrIsDisabled() throws Exception {
        byte[] pdfBytes;
        try (PDDocument pdf = new PDDocument(); ByteArrayOutputStream output = new ByteArrayOutputStream()) {
            pdf.addPage(new PDPage(new PDRectangle(72, 72)));
            pdf.save(output);
            pdfBytes = output.toByteArray();
        }

        DocumentExtractionResponse result = service.extract(pdfBytes,
                DocumentExtractionResponse.Format.PDF, "ro-RO", "crnn", "HANDWRITTEN_IMAGE");

        assertThat(result.sourceType()).isEqualTo("SCANNED_PDF");
        assertThat(result.extractionEngine()).isEqualTo("mock-fallback");
        assertThat(result.pageCount()).isEqualTo(1);
        assertThat(result.overallConfidence()).isZero();
        assertThat(result.pages()).singleElement().satisfies(page -> {
            assertThat(page.pageNumber()).isEqualTo(1);
            assertThat(page.text()).isEmpty();
            assertThat(page.confidence()).isZero();
        });
    }

    @Test
    void stripsRepeatingHeadersPageNumbersAndDehyphenatesMultiPagePdf() throws Exception {
        byte[] pdfBytes;
        PDType1Font font = new PDType1Font(Standard14Fonts.FontName.HELVETICA);
        try (PDDocument pdf = new PDDocument(); ByteArrayOutputStream output = new ByteArrayOutputStream()) {
            for (int p = 1; p <= 3; p++) {
                PDPage page = new PDPage(PDRectangle.LETTER);
                pdf.addPage(page);
                try (PDPageContentStream cs = new PDPageContentStream(pdf, page)) {
                    drawLine(cs, font, 10, 50, 760, "Dyslexia Research Quarterly - Page " + p);
                    drawLine(cs, font, 12, 50, 680, "Page " + p + " contains compre-");
                    drawLine(cs, font, 12, 50, 660, "hensible body prose.");
                    drawLine(cs, font, 10, 290, 40, String.valueOf(p));
                }
            }
            pdf.save(output);
            pdfBytes = output.toByteArray();
        }

        DocumentExtractionResponse result = service.extract(pdfBytes,
                DocumentExtractionResponse.Format.PDF, "en-US", "trocr", "HANDWRITTEN_IMAGE");

        assertThat(result.sourceType()).isEqualTo("DIGITAL_PDF");
        assertThat(result.pageCount()).isEqualTo(3);
        assertThat(result.reconstructedText()).doesNotContain("Dyslexia Research Quarterly");
        assertThat(result.reconstructedText()).contains("comprehensible body prose.");
        for (DocumentExtractionResponse.ExtractedPage page : result.pages()) {
            assertThat(page.text()).doesNotEndWith(String.valueOf(page.pageNumber()));
        }
    }

    @Test
    void preservesReadingOrderForTwoColumnAcademicPdf() throws Exception {
        byte[] pdfBytes;
        PDType1Font font = new PDType1Font(Standard14Fonts.FontName.HELVETICA);
        try (PDDocument pdf = new PDDocument(); ByteArrayOutputStream output = new ByteArrayOutputStream()) {
            PDPage page = new PDPage(PDRectangle.LETTER); // 612 x 792
            pdf.addPage(page);
            try (PDPageContentStream cs = new PDPageContentStream(pdf, page)) {
                // Full-width top banner spanning across center gutter
                drawLine(cs, font, 14, 72, 740, "Two Column Academic Paper Title Spanning Across The Entire Page Width");
                // Interleaved Y coordinates across left (x=50) and right (x=340) columns
                drawLine(cs, font, 11, 50, 660, "Left column line one.");
                drawLine(cs, font, 11, 340, 660, "Right column line one.");
                drawLine(cs, font, 11, 50, 640, "Left column line two.");
                drawLine(cs, font, 11, 340, 640, "Right column line two.");
                drawLine(cs, font, 11, 50, 620, "Left column line three.");
                drawLine(cs, font, 11, 340, 620, "Right column line three.");
            }
            pdf.save(output);
            pdfBytes = output.toByteArray();
        }

        DocumentExtractionResponse result = service.extract(pdfBytes,
                DocumentExtractionResponse.Format.PDF, "en-US", "trocr", "HANDWRITTEN_IMAGE");

        String text = result.reconstructedText();
        int idxTitle = text.indexOf("Two Column Academic Paper Title");
        int idxLeft3 = text.indexOf("Left column line three.");
        int idxRight1 = text.indexOf("Right column line one.");
        assertThat(idxTitle).isGreaterThanOrEqualTo(0);
        assertThat(idxLeft3).isGreaterThan(idxTitle);
        assertThat(idxRight1).isGreaterThan(idxLeft3);
    }

    private static void drawLine(
            PDPageContentStream cs, PDType1Font font, float size, float x, float y, String text) throws Exception {
        cs.beginText();
        cs.setFont(font, size);
        cs.newLineAtOffset(x, y);
        cs.showText(text);
        cs.endText();
    }

    @Test
    void multiPageScannedPdfWordSpansAccountForPageSeparators() throws Exception {
        byte[] pdfBytes;
        try (PDDocument pdf = new PDDocument(); ByteArrayOutputStream output = new ByteArrayOutputStream()) {
            pdf.addPage(new PDPage(new PDRectangle(72, 72)));
            pdf.addPage(new PDPage(new PDRectangle(72, 72)));
            pdf.save(output);
            pdfBytes = output.toByteArray();
        }

        AtomicInteger pageCall = new AtomicInteger();
        HandwritingOcrClient multiPageOcr = new HandwritingOcrClient() {
            @Override
            public boolean isAvailable() {
                return true;
            }

            @Override
            public Optional<OcrResult> recognizePng(byte[] pngBytes, String model, String language, String sourceType) {
                if (pageCall.getAndIncrement() == 0) {
                    return Optional.of(new OcrResult(
                            "dird",
                            "bird",
                            0.95,
                            "trocr-onnx",
                            List.of(new DocumentExtractionResponse.ReconstructedWordSpan(
                                    0, 4, "dird", "bird", 0.95, "MIRROR_REVERSAL"))));
                }
                return Optional.of(new OcrResult(
                        "hte",
                        "the",
                        0.92,
                        "trocr-onnx",
                        List.of(new DocumentExtractionResponse.ReconstructedWordSpan(
                                0, 3, "hte", "the", 0.92, "TRANSPOSITION"))));
            }
        };
        DocumentExtractionService ocrService = new DocumentExtractionService(multiPageOcr, 80, 120f);

        DocumentExtractionResponse result = ocrService.extract(pdfBytes,
                DocumentExtractionResponse.Format.PDF, "en-US", "trocr", "HANDWRITTEN_IMAGE");

        assertThat(result.reconstructedText()).isEqualTo("bird\n\nthe");
        assertThat(result.wordSpans()).hasSize(2);
        for (DocumentExtractionResponse.ReconstructedWordSpan span : result.wordSpans()) {
            assertThat(result.reconstructedText().substring(span.start(), span.end()))
                    .isEqualTo(span.reconstructedText());
        }
    }

    @Test
    void scannedPdfRollsBackQuotaWhenOcrReturnsEmpty() throws Exception {
        byte[] pdfBytes;
        try (PDDocument pdf = new PDDocument(); ByteArrayOutputStream output = new ByteArrayOutputStream()) {
            pdf.addPage(new PDPage(new PDRectangle(72, 72)));
            pdf.save(output);
            pdfBytes = output.toByteArray();
        }

        HandwritingOcrClient emptyOcr = new HandwritingOcrClient() {
            @Override public boolean isAvailable() { return true; }
            @Override public Optional<OcrResult> recognizePng(byte[] pngBytes, String model, String language, String sourceType) {
                return Optional.empty();
            }
        };
        QuotaEnforcementService quotaService = mock(QuotaEnforcementService.class);
        QuotaEnforcementService.CallerScope caller =
                new QuotaEnforcementService.CallerScope(null, "anon:test", false);
        QuotaEnforcementService.Reservation reservation = new QuotaEnforcementService.Reservation(
                caller, QuotaEnforcementService.ResourceType.OCR_PAGES, "2026-12", 1, true);
        when(quotaService.reserveOrThrow(caller, QuotaEnforcementService.ResourceType.OCR_PAGES, 1))
                .thenReturn(reservation);

        DocumentExtractionService ocrService = new DocumentExtractionService(emptyOcr, 80, 120f);
        DocumentExtractionResponse result = ocrService.extract(pdfBytes,
                DocumentExtractionResponse.Format.PDF, "en-US", "trocr", "HANDWRITTEN_IMAGE",
                quotaService, caller);

        assertThat(result.extractionEngine()).isEqualTo("mock-fallback");
        verify(quotaService).rollbackReservation(reservation);
        verify(quotaService, never()).commitUsageEvent(any());
    }
}
