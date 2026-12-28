package com.example.dyslexiaapp.quota;

import org.springframework.http.HttpStatus;

public class QuotaExceededException extends RuntimeException {
    private final HttpStatus status;
    private final String errorCode;
    private final String fallbackRecommendation;

    public QuotaExceededException(HttpStatus status, String errorCode, String fallbackRecommendation, String message) {
        super(message);
        this.status = status;
        this.errorCode = errorCode;
        this.fallbackRecommendation = fallbackRecommendation;
    }

    public HttpStatus getStatus() { return status; }
    public String getErrorCode() { return errorCode; }
    public String getFallbackRecommendation() { return fallbackRecommendation; }
}
