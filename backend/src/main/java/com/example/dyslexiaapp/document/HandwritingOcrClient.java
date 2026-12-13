package com.example.dyslexiaapp.document;

import java.io.IOException;
import java.util.Optional;

public interface HandwritingOcrClient {
    boolean isAvailable();

    Optional<OcrResult> recognizePng(byte[] pngBytes, String model, String language, String sourceType) throws IOException;

    record OcrResult(String rawText, String reconstructedText, double confidence,
                     String extractionEngine,
                     java.util.List<DocumentExtractionResponse.ReconstructedWordSpan> wordSpans) { }
}
