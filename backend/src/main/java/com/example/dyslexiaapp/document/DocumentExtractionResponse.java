package com.example.dyslexiaapp.document;

import com.fasterxml.jackson.annotation.JsonInclude;
import io.swagger.v3.oas.annotations.media.Schema;

import java.util.List;

@Schema(name = "DocumentExtractionResponse", additionalProperties = Schema.AdditionalPropertiesValue.FALSE)
public record DocumentExtractionResponse(
        @Schema(allowableValues = {"1"}) int schemaVersion,
        @Schema(allowableValues = {"DIGITAL_PDF", "SCANNED_PDF", "DOCX", "PLAIN_TEXT", "PRINTED_IMAGE", "HANDWRITTEN_IMAGE"}) String sourceType,
        @Schema(allowableValues = {"pdfbox-native", "poi-docx", "utf8-plain", "tesseract-printed", "trocr-onnx", "crnn-bilstm-ctc", "ppocrv6-onnx", "mock-fallback"}) String extractionEngine,
        @Schema(allowableValues = {"en-US", "en-GB", "ro-RO", "bilingual-en-ro"}) String language,
        @Schema(minimum = "1", maximum = "500") int pageCount,
        String rawText,
        String reconstructedText,
        @Schema(minimum = "0.0", maximum = "1.0") double overallConfidence,
        List<ExtractedPage> pages,
        List<ReconstructedWordSpan> wordSpans) {

    public enum Format { PDF, DOCX, TXT, IMAGE }

    @Schema(name = "ExtractedPage", additionalProperties = Schema.AdditionalPropertiesValue.FALSE)
    public record ExtractedPage(
            @Schema(minimum = "1") int pageNumber,
            String text,
            @JsonInclude(JsonInclude.Include.NON_NULL)
            @Schema(description = "Optional literal page text prior to dyslexia-aware post-correction.")
            String rawText,
            @Schema(minimum = "0.0", maximum = "1.0") double confidence) {

        public ExtractedPage(int pageNumber, String text, double confidence) {
            this(pageNumber, text, null, confidence);
        }
    }

    @Schema(name = "ReconstructedWordSpan", additionalProperties = Schema.AdditionalPropertiesValue.FALSE)
    public record ReconstructedWordSpan(
            @Schema(minimum = "0") int start,
            @Schema(minimum = "0") int end,
            String literalText,
            String reconstructedText,
            @Schema(minimum = "0.0", maximum = "1.0") double confidence,
            @Schema(allowableValues = {"NONE", "MIRROR_REVERSAL", "TRANSPOSITION", "PHONETIC_SPELLING", "DIACRITIC_RESTORATION", "LOW_CONFIDENCE"})
            String correctionKind) { }
}
