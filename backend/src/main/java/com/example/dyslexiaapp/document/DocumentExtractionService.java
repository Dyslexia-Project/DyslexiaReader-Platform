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
import java.awt.geom.AffineTransform;
import java.awt.image.AffineTransformOp;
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
    private static final long MAX_IMAGE_PIXELS = 25_000_000L;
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
            @Value("${app.documents.pdf-render-dpi:200}") float renderDpi) {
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
                pages.add(new DocumentExtractionResponse.ExtractedPage(i + 1, text,
                        rawText.equals(text) ? null : rawText, confidence));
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
        String mediaType;
        String filename;
        if (isWebp(bytes)) {
            enforceWebpPixelBound(bytes);
            payloadForOcr = bytes;
            mediaType = "image/webp";
            filename = "scanned-page.webp";
        } else {
            BufferedImage image = readBoundedImage(bytes);
            image = applyExifOrientation(image, exifOrientation(bytes));
            payloadForOcr = toPng(image);
            mediaType = "image/png";
            filename = "scanned-page.png";
        }

        if (!ocrClient.isAvailable()) {
            return oneLogicalPage(imageSourceType, "mock-fallback", language, "", 0.0);
        }

        QuotaEnforcementService.Reservation reservation = (quotaService != null && caller != null)
                ? quotaService.reserveOrThrow(caller, QuotaEnforcementService.ResourceType.OCR_PAGES, 1)
                : null;
        Optional<HandwritingOcrClient.OcrResult> result;
        try {
            result = ocrClient.recognizeImage(payloadForOcr, model, language, imageSourceType, mediaType, filename);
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
        String imageRaw = recognized.rawText();
        String imageText = recognized.reconstructedText();
        return new DocumentExtractionResponse(1, imageSourceType, recognized.extractionEngine(), language, 1,
                imageRaw, imageText, recognized.confidence(),
                List.of(new DocumentExtractionResponse.ExtractedPage(1, imageText,
                        imageRaw != null && !imageRaw.equals(imageText) ? imageRaw : null,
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
                        || (long) width * height > MAX_IMAGE_PIXELS)
                    throw new ResponseStatusException(HttpStatus.PAYLOAD_TOO_LARGE,
                            "Image exceeds the safe dimensions limit");
                return reader.read(0);
            } finally {
                reader.dispose();
            }
        }
    }

    /**
     * Enforces the same {@link #MAX_IMAGE_PIXELS} cap on WebP images that {@link #readBoundedImage}
     * applies to other formats, by parsing the RIFF/WebP header dimensions without decoding pixels.
     * WebP bytes are forwarded as-is to the ML service, so this is the only Java-side pixel guard.
     */
    private static void enforceWebpPixelBound(byte[] bytes) {
        long[] wh = webpDimensions(bytes);
        if (wh == null) {
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST,
                    "Uploaded WebP image has a malformed or unsupported header");
        }
        long width = wh[0];
        long height = wh[1];
        if (width < 1 || height < 1 || width > 10_000 || height > 10_000
                || width * height > MAX_IMAGE_PIXELS) {
            throw new ResponseStatusException(HttpStatus.PAYLOAD_TOO_LARGE,
                    "Image exceeds the safe dimensions limit");
        }
    }

    /**
     * Reads width/height from a RIFF/WebP header, supporting {@code VP8 } (lossy),
     * {@code VP8L} (lossless), and {@code VP8X} (extended) chunks. Returns {@code null} on any
     * malformed or unsupported layout so callers can reject the upload.
     */
    private static long[] webpDimensions(byte[] b) {
        if (!isWebp(b) || b.length < 20) return null;
        String chunk = new String(b, 12, 4, StandardCharsets.US_ASCII);
        try {
            switch (chunk) {
                case "VP8 " -> {
                    // Lossy VP8 bitstream (RFC 6386 §9.1): 3-byte uncompressed frame tag at
                    // bytes 20..22 (bit 0 == 0 indicates keyframe), 3-byte start code 0x9d 0x01 0x2a
                    // at bytes 23..25, then little-endian 14-bit width (26..27) and height (28..29).
                    if (b.length < 30) return null;
                    if ((b[20] & 0x01) != 0) return null;
                    int base = 23;
                    if ((b[base] & 0xFF) != 0x9d || (b[base + 1] & 0xFF) != 0x01 || (b[base + 2] & 0xFF) != 0x2a) {
                        return null;
                    }
                    int w = ((b[base + 3] & 0xFF) | ((b[base + 4] & 0xFF) << 8)) & 0x3FFF;
                    int h = ((b[base + 5] & 0xFF) | ((b[base + 6] & 0xFF) << 8)) & 0x3FFF;
                    return new long[] {w, h};
                }
                case "VP8L" -> {
                    // Lossless: signature byte 0x2f, then 14-bit (w-1) and 14-bit (h-1).
                    if (b.length < 25) return null;
                    if ((b[20] & 0xFF) != 0x2f) return null;
                    int bits = (b[21] & 0xFF)
                            | ((b[22] & 0xFF) << 8)
                            | ((b[23] & 0xFF) << 16)
                            | ((b[24] & 0xFF) << 24);
                    int w = (bits & 0x3FFF) + 1;
                    int h = ((bits >> 14) & 0x3FFF) + 1;
                    return new long[] {w, h};
                }
                case "VP8X" -> {
                    // Extended: 1 flags byte, 3 reserved bytes, then 24-bit (w-1) and 24-bit (h-1).
                    if (b.length < 30) return null;
                    int base = 24;
                    int w = ((b[base] & 0xFF) | ((b[base + 1] & 0xFF) << 8) | ((b[base + 2] & 0xFF) << 16)) + 1;
                    int h = ((b[base + 3] & 0xFF) | ((b[base + 4] & 0xFF) << 8) | ((b[base + 5] & 0xFF) << 16)) + 1;
                    return new long[] {w, h};
                }
                default -> {
                    return null;
                }
            }
        } catch (RuntimeException ex) {
            return null;
        }
    }

    /**
     * Reads the JPEG EXIF {@code Orientation} tag (APP1 {@code Exif\0\0}, TIFF IFD0 tag 0x0112),
     * handling both {@code MM} (big-endian) and {@code II} (little-endian) byte orders. Returns the
     * orientation in [1..8], defaulting to {@code 1} on non-JPEG input or malformed EXIF so callers
     * never rotate when the value is uncertain.
     */
    static int exifOrientation(byte[] b) {
        if (b == null || b.length < 4) return 1;
        if ((b[0] & 0xFF) != 0xFF || (b[1] & 0xFF) != 0xD8) return 1; // not a JPEG SOI
        int offset = 2;
        while (offset + 4 <= b.length) {
            if ((b[offset] & 0xFF) != 0xFF) return 1; // expected a marker
            int marker = b[offset + 1] & 0xFF;
            if (marker == 0xD9 || marker == 0xDA) return 1; // EOI or start of scan: no EXIF
            int segLength = ((b[offset + 2] & 0xFF) << 8) | (b[offset + 3] & 0xFF);
            if (segLength < 2) return 1;
            int segStart = offset + 4;
            int segEnd = offset + 2 + segLength;
            if (segEnd > b.length) return 1;
            if (marker == 0xE1 && segStart + 6 <= b.length
                    && b[segStart] == 'E' && b[segStart + 1] == 'x' && b[segStart + 2] == 'i'
                    && b[segStart + 3] == 'f' && b[segStart + 4] == 0 && b[segStart + 5] == 0) {
                return readExifOrientation(b, segStart + 6, segEnd);
            }
            offset = segEnd;
        }
        return 1;
    }

    private static int readExifOrientation(byte[] b, int tiffStart, int limit) {
        if (tiffStart + 8 > limit) return 1;
        boolean bigEndian;
        if (b[tiffStart] == 'M' && b[tiffStart + 1] == 'M') {
            bigEndian = true;
        } else if (b[tiffStart] == 'I' && b[tiffStart + 1] == 'I') {
            bigEndian = false;
        } else {
            return 1;
        }
        long ifdOffset = readUInt(b, tiffStart + 4, 4, bigEndian);
        long ifdStart = tiffStart + ifdOffset;
        if (ifdStart + 2 > limit) return 1;
        long entryCount = readUInt(b, (int) ifdStart, 2, bigEndian);
        long entriesBase = ifdStart + 2;
        for (long i = 0; i < entryCount; i++) {
            long entry = entriesBase + i * 12L;
            if (entry + 12 > limit) return 1;
            int tag = (int) readUInt(b, (int) entry, 2, bigEndian);
            if (tag == 0x0112) {
                int type = (int) readUInt(b, (int) entry + 2, 2, bigEndian);
                // SHORT (type 3) value is stored in the first 2 bytes of the value field.
                int valueOffset = (int) entry + 8;
                int size = (type == 3) ? 2 : 4;
                if (valueOffset + size > limit) return 1;
                int value = (int) readUInt(b, valueOffset, size, bigEndian);
                return (value >= 1 && value <= 8) ? value : 1;
            }
        }
        return 1;
    }

    private static long readUInt(byte[] b, int offset, int length, boolean bigEndian) {
        long value = 0;
        for (int i = 0; i < length; i++) {
            int shift = bigEndian ? (length - 1 - i) : i;
            value |= (long) (b[offset + i] & 0xFF) << (8 * shift);
        }
        return value;
    }

    /**
     * Applies the EXIF {@code Orientation} transform (values 2..8) to a decoded image so that
     * portrait phone photos reach the ML service upright. Orientation {@code 1} returns the input
     * unchanged.
     */
    static BufferedImage applyExifOrientation(BufferedImage image, int orientation) {
        if (image == null || orientation <= 1 || orientation > 8) return image;
        int w = image.getWidth();
        int h = image.getHeight();
        AffineTransform t = new AffineTransform();
        boolean swapDims = orientation >= 5;
        switch (orientation) {
            case 2 -> { // mirror horizontal
                t.scale(-1, 1);
                t.translate(-w, 0);
            }
            case 3 -> { // rotate 180
                t.translate(w, h);
                t.rotate(Math.PI);
            }
            case 4 -> { // mirror vertical
                t.scale(1, -1);
                t.translate(0, -h);
            }
            case 5 -> { // mirror horizontal then rotate 90 CW
                t.rotate(Math.PI / 2);
                t.scale(1, -1);
            }
            case 6 -> { // rotate 90 CW
                t.translate(h, 0);
                t.rotate(Math.PI / 2);
            }
            case 7 -> { // mirror horizontal then rotate 90 CCW
                t.scale(-1, 1);
                t.translate(-h, 0);
                t.translate(0, w);
                t.rotate(-Math.PI / 2);
            }
            case 8 -> { // rotate 90 CCW
                t.translate(0, w);
                t.rotate(-Math.PI / 2);
            }
            default -> {
                return image;
            }
        }
        int outW = swapDims ? h : w;
        int outH = swapDims ? w : h;
        int outType = image.getType() == BufferedImage.TYPE_CUSTOM
                ? BufferedImage.TYPE_INT_RGB : image.getType();
        BufferedImage dst = new BufferedImage(outW, outH, outType);
        AffineTransformOp op = new AffineTransformOp(t, AffineTransformOp.TYPE_BILINEAR);
        op.filter(image, dst);
        return dst;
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
                || !List.of("trocr-onnx", "crnn-bilstm-ctc", "ppocrv6-onnx", "tesseract-printed", "mock-fallback")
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
