package com.example.dyslexiaapp.document;

import org.apache.pdfbox.pdmodel.PDDocument;
import org.apache.pdfbox.pdmodel.PDPage;
import org.apache.pdfbox.pdmodel.common.PDRectangle;
import org.apache.poi.xwpf.usermodel.XWPFDocument;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;

import java.io.ByteArrayOutputStream;
import java.nio.charset.StandardCharsets;

import static org.assertj.core.api.Assertions.assertThat;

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
}
