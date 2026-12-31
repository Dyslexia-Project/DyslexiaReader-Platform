package com.example.dyslexiaapp.document;

import java.io.IOException;
import java.util.Optional;

public interface HandwritingOcrClient {
    boolean isAvailable();

    Optional<OcrResult> recognizePng(byte[] pngBytes, String model, String language, String sourceType) throws IOException;

    /**
     * Recognizes an image, forwarding the true media type and filename to the ML service so that
     * WebP uploads arrive labeled {@code image/webp} / {@code scanned-page.webp} instead of being
     * mislabeled as PNG. The default implementation delegates to {@link #recognizePng} for clients
     * that do not inspect media type (e.g. test doubles and the unavailable stub).
     */
    default Optional<OcrResult> recognizeImage(byte[] imageBytes, String model, String language,
            String sourceType, String mediaType, String filename) throws IOException {
        return recognizePng(imageBytes, model, language, sourceType);
    }

    record OcrResult(String rawText, String reconstructedText, double confidence,
                     String extractionEngine,
                     java.util.List<DocumentExtractionResponse.ReconstructedWordSpan> wordSpans) { }
}
