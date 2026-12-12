package com.example.dyslexiaapp.document;

import java.util.Optional;

public class UnavailableHandwritingOcrClient implements HandwritingOcrClient {
    @Override public boolean isAvailable() { return false; }
    @Override public Optional<OcrResult> recognizePng(byte[] pngBytes, String model, String language, String sourceType) {
        return Optional.empty();
    }
}
