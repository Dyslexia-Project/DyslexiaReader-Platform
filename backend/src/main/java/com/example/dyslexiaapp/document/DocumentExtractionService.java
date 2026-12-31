package com.example.dyslexiaapp.document;

import com.example.dyslexiaapp.quota.QuotaEnforcementService;
import org.apache.pdfbox.Loader;
import org.apache.pdfbox.pdmodel.PDDocument;
import org.apache.pdfbox.pdmodel.PDPage;
import org.apache.pdfbox.rendering.ImageType;
import org.apache.pdfbox.rendering.PDFRenderer;
import org.apache.poi.xwpf.usermodel.IBodyElement;
import org.apache.poi.xwpf.usermodel.XWPFDocument;
import org.apache.poi.xwpf.usermodel.XWPFParagraph;
import org.apache.poi.xwpf.usermodel.XWPFTable;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.http.HttpStatus;
import org.springframework.lang.Nullable;
import org.springframework.stereotype.Service;
import org.springframework.web.server.ResponseStatusException;

import javax.imageio.ImageIO;
import javax.imageio.ImageReader;
import javax.imageio.stream.ImageInputStream;
import java.awt.image.BufferedImage;
import java.io.ByteArrayInputStream;
import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.nio.ByteBuffer;
import java.nio.charset.CharacterCodingException;
import java.nio.charset.CodingErrorAction;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.Iterator;
import java.util.List;
import java.util.Map;
import java.util.Optional;

@Service
public class DocumentExtractionService {
    private static final String PAGE_SEPARATOR = "\n\n";
    private static final int MAX_SCANNED_OCR_PAGES_PER_REQUEST = 20;
    private static final Map<String, String> LANGUAGES = Map.of(
            "en-US", "en-US", "en-GB", "en-GB", "ro-RO", "ro-RO", "bilingual-en-ro", "bilingual-en-ro");
    private static final Map<String, String> MODELS = Map.of(
            "trocr", "trocr", "crnn", "crnn", "ppocrv6", "ppocrv6");

    private final HandwritingOcrClient ocrClient;
    private final int maxPages;
    private final float renderDpi;

    @Autowired
    public DocumentExtractionService(HandwritingOcrClient ocrClient,
            @Value("${app.documents.max-pages:80}") int maxPages,
            @Value("${app.documents.pdf-render-dpi:120}") float renderDpi) {
        this.ocrClient = ocrClient;
        this.maxPages = maxPages;
        this.renderDpi = renderDpi;
    }

    public DocumentExtractionResponse extract(byte[] bytes,
            DocumentExtractionResponse.Format format, String language, String model, String imageSourceType) {
        return extract(bytes, format, language, model, imageSourceType, null, null);
    }

    public DocumentExtractionResponse extract(byte[] bytes,
            DocumentExtractionResponse.Format format,
            String language,
            String model,
            String imageSourceType,
            @Nullable QuotaEnforcementService quotaService,
            @Nullable QuotaEnforcementService.CallerScope caller) {
        if (bytes.length == 0) throw badRequest("Uploaded file is empty");
        if (!LANGUAGES.containsKey(language)) throw badRequest("Unsupported language; choose en-US, en-GB, ro-RO, or bilingual-en-ro");
        if (!MODELS.containsKey(model)) throw badRequest("Unsupported OCR model; choose trocr, crnn, or ppocrv6");
        try {
            return switch (format) {
                case PDF -> extractPdf(bytes, language, model, quotaService, caller);
                case DOCX -> extractDocx(bytes, language);
                case TXT -> extractText(bytes, language);
                case IMAGE -> extractImage(bytes, language, model, imageSourceType, quotaService, caller);
            };
        } catch (ResponseStatusException exception) {
            throw exception;
        } catch (com.example.dyslexiaapp.quota.QuotaExceededException exception) {
            throw exception;
        } catch (IOException | RuntimeException exception) {
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST,
                    "The uploaded file is invalid or could not be read", exception);
        }
    }

    private DocumentExtractionResponse extractPdf(
            byte[] bytes,
            String language,
            String model,
            @Nullable QuotaEnforcementService quotaService,
            @Nullable QuotaEnforcementService.CallerScope caller) throws IOException {
        List<DocumentExtractionResponse.ExtractedPage> pages = new ArrayList<>();
        List<String> rawPages = new ArrayList<>();
        List<String> reconstructedPages = new ArrayList<>();
        List<DocumentExtractionResponse.ReconstructedWordSpan> wordSpans = new ArrayList<>();
        List<QuotaEnforcementService.Reservation> reservations = new ArrayList<>();
        boolean scannedPdf = false;
        boolean fallbackUsed = false;
        String ocrEngine = null;
        int scannedOcrPages = 0;

        try (PDDocument pdf = Loader.loadPDF(bytes)) {
            if (pdf.getNumberOfPages() < 1)
                throw badRequest("PDF must contain at least one page");
            if (pdf.getNumberOfPages() > maxPages)
                throw new ResponseStatusException(HttpStatus.PAYLOAD_TOO_LARGE,
                        "PDF exceeds the configured limit of " + maxPages + " pages");
            PDFRenderer renderer = new PDFRenderer(pdf);
            List<Boolean> digitalPageFlags = new ArrayList<>(pdf.getNumberOfPages());
            for (int i = 0; i < pdf.getNumberOfPages(); i++) {
                String text = PdfLayoutCleaner.extractPageText(pdf, i);
                String rawText = text;
                double confidence = 1.0;
                boolean isDigital = !text.isBlank();
                if (!isDigital) {
                    scannedPdf = true;
                    scannedOcrPages++;
                    if (scannedOcrPages > MAX_SCANNED_OCR_PAGES_PER_REQUEST) {
                        throw new ResponseStatusException(HttpStatus.PAYLOAD_TOO_LARGE,
                                "Scanned PDF exceeds the maximum of " + MAX_SCANNED_OCR_PAGES_PER_REQUEST + " OCR pages per request");
                    }
                    ensureSafeRasterSize(pdf.getPage(i));
                    BufferedImage pageImage = renderer.renderImageWithDPI(i, renderDpi, ImageType.RGB);
                    byte[] png = toPng(pageImage);
                    Optional<HandwritingOcrClient.OcrResult> result;
                    QuotaEnforcementService.Reservation res = null;
                    if (ocrClient.isAvailable()) {
                        res = (quotaService != null && caller != null)
                                ? quotaService.reserveOrThrow(caller, QuotaEnforcementService.ResourceType.OCR_PAGES, 1)
                                : null;
                        if (res != null) {
                            reservations.add(res);
                        }
                        try {
                            result = ocrClient.recognizePng(png, model, language, "SCANNED_PDF");
                        } catch (IOException exception) {
                            throw new ResponseStatusException(HttpStatus.SERVICE_UNAVAILABLE,
                                    "Handwriting OCR service is unavailable", exception);
                        }
                    } else {
                        result = Optional.empty();
                    }
                    if (result.isPresent()) {
                        HandwritingOcrClient.OcrResult recognized = result.get();
                        validateOcrResult(recognized);
                        rawText = recognized.rawText();
                        text = recognized.reconstructedText();
                        confidence = recognized.confidence();
                        ocrEngine = recognized.extractionEngine();
                        int pageOffset = reconstructedLength(reconstructedPages);
                        for (DocumentExtractionResponse.ReconstructedWordSpan span : recognized.wordSpans()) {
                            wordSpans.add(new DocumentExtractionResponse.ReconstructedWordSpan(
                                    span.start() + pageOffset, span.end() + pageOffset, span.literalText(),
                                    span.reconstructedText(), span.confidence(), span.correctionKind()));
                        }
                    } else {
                        if (quotaService != null && res != null) {
                            reservations.remove(res);
                            quotaService.rollbackReservation(res);
                        }
                        fallbackUsed = true;
                        confidence = 0.0;
                        rawText = "";
                    }
                }
                digitalPageFlags.add(isDigital);
                pages.add(new DocumentExtractionResponse.ExtractedPage(i + 1, text, confidence));
                rawPages.add(rawText);
                reconstructedPages.add(text);
            }
            if (!scannedPdf && !reconstructedPages.isEmpty()) {
                List<String> cleanedDigital = PdfLayoutCleaner.cleanMultiPageText(reconstructedPages);
                for (int i = 0; i < cleanedDigital.size(); i++) {
                    if (digitalPageFlags.get(i)) {
                        String cleanText = cleanedDigital.get(i);
                        rawPages.set(i, cleanText);
                        reconstructedPages.set(i, cleanText);
                        pages.set(i, new DocumentExtractionResponse.ExtractedPage(
                                i + 1, cleanText, pages.get(i).confidence()));
                    }
                }
            }
        } catch (IOException | RuntimeException ex) {
            if (quotaService != null) {
                for (QuotaEnforcementService.Reservation res : reservations) {
                    quotaService.rollbackReservation(res);
                }
            }
            throw ex;
        }

        if (quotaService != null) {
            for (QuotaEnforcementService.Reservation res : reservations) {
                quotaService.commitUsageEvent(res);
            }
        }

        String rawText = String.join(PAGE_SEPARATOR, rawPages);
        String reconstructedText = String.join(PAGE_SEPARATOR, reconstructedPages);
        String engine = fallbackUsed ? "mock-fallback" : (ocrEngine == null ? "pdfbox-native" : ocrEngine);
        double confidence = pages.stream().mapToDouble(DocumentExtractionResponse.ExtractedPage::confidence)
                .average().orElse(0.0);
        return response(scannedPdf ? "SCANNED_PDF" : "DIGITAL_PDF", engine, language,
                pages, rawText, reconstructedText, confidence, wordSpans);
    }

    private DocumentExtractionResponse extractDocx(byte[] bytes, String language) throws IOException {
        List<String> paragraphs = new ArrayList<>();
        try (XWPFDocument doc = new XWPFDocument(new ByteArrayInputStream(bytes))) {
            for (IBodyElement element : doc.getBodyElements()) {
                if (element instanceof XWPFParagraph paragraph) {
                    addIfNotBlank(paragraphs, paragraph.getText());
                } else if (element instanceof XWPFTable table) {
                    table.getRows().forEach(row -> row.getTableCells().forEach(cell ->
                            cell.getParagraphs().forEach(paragraph -> addIfNotBlank(paragraphs, paragraph.getText()))));
                }
            }
        }
        return oneLogicalPage("DOCX", "poi-docx", language, String.join("\n", paragraphs), 1.0);
    }

    private DocumentExtractionResponse extractText(byte[] bytes, String language) {
        final String text;
        try {
            text = StandardCharsets.UTF_8.newDecoder()
                    .onMalformedInput(CodingErrorAction.REPORT)
                    .onUnmappableCharacter(CodingErrorAction.REPORT)
                    .decode(ByteBuffer.wrap(bytes)).toString().strip();
        } catch (CharacterCodingException exception) {
            throw badRequest("TXT files must use UTF-8 encoding");
        }
        return oneLogicalPage("PLAIN_TEXT", "utf8-plain", language, text, 1.0);
    }

    private DocumentExtractionResponse extractImage(
            byte[] bytes,
            String language,
            String model,
            String imageSourceType,
            @Nullable QuotaEnforcementService quotaService,
            @Nullable QuotaEnforcementService.CallerScope caller) throws IOException {
        if (!List.of("HANDWRITTEN_IMAGE", "PRINTED_IMAGE").contains(imageSourceType))
            throw badRequest("Image sourceType must be HANDWRITTEN_IMAGE or PRINTED_IMAGE");

        byte[] payloadForOcr;
        if (isWebp(bytes)) {
            payloadForOcr = bytes;
        } else {
            BufferedImage image = readBoundedImage(bytes);
            payloadForOcr = toPng(image);
        }

        if (!ocrClient.isAvailable()) {
            return oneLogicalPage(imageSourceType, "mock-fallback", language, "", 0.0);
        }

        QuotaEnforcementService.Reservation reservation = (quotaService != null && caller != null)
                ? quotaService.reserveOrThrow(caller, QuotaEnforcementService.ResourceType.OCR_PAGES, 1)
                : null;
        Optional<HandwritingOcrClient.OcrResult> result;
        try {
            result = ocrClient.recognizePng(payloadForOcr, model, language, imageSourceType);
            if (result.isPresent()) {
                validateOcrResult(result.get());
            }
        } catch (IOException exception) {
            if (quotaService != null && reservation != null) {
                quotaService.rollbackReservation(reservation);
            }
            throw new ResponseStatusException(HttpStatus.SERVICE_UNAVAILABLE,
                    "Handwriting OCR service is unavailable", exception);
        } catch (RuntimeException exception) {
            if (quotaService != null && reservation != null) {
                quotaService.rollbackReservation(reservation);
            }
            throw exception;
        }

        if (result.isEmpty()) {
            if (quotaService != null && reservation != null) {
                quotaService.rollbackReservation(reservation);
            }
            return oneLogicalPage(imageSourceType, "mock-fallback", language, "", 0.0);
        }

        if (quotaService != null && reservation != null) {
            quotaService.commitUsageEvent(reservation);
        }
        HandwritingOcrClient.OcrResult recognized = result.get();
        return new DocumentExtractionResponse(1, imageSourceType, recognized.extractionEngine(), language, 1,
                recognized.rawText(), recognized.reconstructedText(), recognized.confidence(),
                List.of(new DocumentExtractionResponse.ExtractedPage(1, recognized.reconstructedText(),
                        recognized.confidence())), recognized.wordSpans());
    }

    private static boolean isWebp(byte[] bytes) {
        return bytes.length >= 12
                && bytes[0] == 'R' && bytes[1] == 'I' && bytes[2] == 'F' && bytes[3] == 'F'
                && bytes[8] == 'W' && bytes[9] == 'E' && bytes[10] == 'B' && bytes[11] == 'P';
    }

    private static BufferedImage readBoundedImage(byte[] bytes) throws IOException {
        try (ImageInputStream input = ImageIO.createImageInputStream(new ByteArrayInputStream(bytes))) {
            if (input == null) throw badRequest("Uploaded image could not be decoded");
            Iterator<ImageReader> readers = ImageIO.getImageReaders(input);
            if (!readers.hasNext()) throw badRequest("Uploaded image format is unsupported");
            ImageReader reader = readers.next();
            try {
                reader.setInput(input, true, true);
                int width = reader.getWidth(0);
                int height = reader.getHeight(0);
                if (width < 1 || height < 1 || width > 10_000 || height > 10_000
                        || (long) width * height > 25_000_000L)
                    throw new ResponseStatusException(HttpStatus.PAYLOAD_TOO_LARGE,
                            "Image exceeds the safe dimensions limit");
                return reader.read(0);
            } finally {
                reader.dispose();
            }
        }
    }

    private DocumentExtractionResponse oneLogicalPage(String sourceType, String engine,
            String language, String text, double confidence) {
        return response(sourceType, engine, language,
                List.of(new DocumentExtractionResponse.ExtractedPage(1, text, confidence)), text, text,
                confidence, List.of());
    }

    private DocumentExtractionResponse response(String sourceType, String engine, String language,
            List<DocumentExtractionResponse.ExtractedPage> pages, String rawText, String reconstructedText,
            double confidence, List<DocumentExtractionResponse.ReconstructedWordSpan> wordSpans) {
        return new DocumentExtractionResponse(1, sourceType, engine, language, pages.size(), rawText,
                reconstructedText, confidence, List.copyOf(pages), List.copyOf(wordSpans));
    }

    private static int reconstructedLength(List<String> previousPages) {
        return previousPages.stream().mapToInt(String::length).sum()
                + previousPages.size() * PAGE_SEPARATOR.length();
    }

    private static void validateOcrResult(HandwritingOcrClient.OcrResult result) {
        if (result.rawText() == null || result.reconstructedText() == null || result.wordSpans() == null
                || !Double.isFinite(result.confidence())
                || result.confidence() < 0 || result.confidence() > 1
                || !List.of("trocr-onnx", "crnn-bilstm-ctc", "tesseract-printed", "mock-fallback")
                        .contains(result.extractionEngine()))
            throw new ResponseStatusException(HttpStatus.BAD_GATEWAY,
                    "OCR service returned a response outside the document extraction contract");
        for (DocumentExtractionResponse.ReconstructedWordSpan span : result.wordSpans()) {
            if (span.start() < 0 || span.end() < span.start() || span.end() > result.reconstructedText().length()
                    || span.literalText() == null || span.reconstructedText() == null
                    || !Double.isFinite(span.confidence()) || span.confidence() < 0 || span.confidence() > 1
                    || !List.of("NONE", "MIRROR_REVERSAL", "TRANSPOSITION", "PHONETIC_SPELLING",
                                "DIACRITIC_RESTORATION", "LOW_CONFIDENCE").contains(span.correctionKind()))
                throw new ResponseStatusException(HttpStatus.BAD_GATEWAY,
                        "OCR service returned word spans outside the document extraction contract");
        }
    }

    private static void addIfNotBlank(List<String> values, String value) {
        String normalized = normalize(value);
        if (!normalized.isBlank()) values.add(normalized);
    }

    private static String normalize(String text) {
        return text == null ? "" : text.replaceAll("[\\t\\x0B\\f\\r]+", " ")
                .replaceAll(" *\\n *", "\n").strip();
    }

    private void ensureSafeRasterSize(PDPage page) {
        double scale = renderDpi * page.getUserUnit() / 72.0;
        double width = page.getMediaBox().getWidth() * scale;
        double height = page.getMediaBox().getHeight() * scale;
        if (!Double.isFinite(width) || !Double.isFinite(height) || width < 1 || height < 1
                || width > 10_000 || height > 10_000 || width * height > 25_000_000) {
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST,
                    "A scanned PDF page exceeds the safe rasterization dimensions");
        }
    }

    private static byte[] toPng(BufferedImage image) throws IOException {
        try (ByteArrayOutputStream output = new ByteArrayOutputStream()) {
            if (!ImageIO.write(image, "png", output)) throw new IOException("PNG encoder is unavailable");
            return output.toByteArray();
        }
    }

    private static ResponseStatusException badRequest(String message) {
        return new ResponseStatusException(HttpStatus.BAD_REQUEST, message);
    }
}
