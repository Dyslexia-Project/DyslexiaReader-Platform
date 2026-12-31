package com.example.dyslexiaapp.document;

import org.springframework.core.io.ByteArrayResource;
import org.springframework.http.MediaType;
import org.springframework.http.client.MultipartBodyBuilder;
import org.springframework.web.client.RestClient;
import org.springframework.web.client.RestClientException;

import java.io.IOException;
import java.util.List;
import java.util.Optional;

public class HttpHandwritingOcrClient implements HandwritingOcrClient {
    private final RestClient restClient;

    public HttpHandwritingOcrClient(RestClient restClient) { this.restClient = restClient; }

    @Override public boolean isAvailable() { return true; }

    @Override
    public Optional<OcrResult> recognizePng(byte[] pngBytes, String model, String language, String sourceType) throws IOException {
        return recognizeImage(pngBytes, model, language, sourceType, MediaType.IMAGE_PNG_VALUE, "scanned-page.png");
    }

    @Override
    public Optional<OcrResult> recognizeImage(byte[] imageBytes, String model, String language,
            String sourceType, String mediaType, String filename) throws IOException {
        final String resolvedFilename = (filename == null || filename.isBlank()) ? "scanned-page.png" : filename;
        MediaType contentType;
        try {
            contentType = (mediaType == null || mediaType.isBlank())
                    ? MediaType.IMAGE_PNG
                    : MediaType.parseMediaType(mediaType);
        } catch (RuntimeException ex) {
            contentType = MediaType.IMAGE_PNG;
        }
        MultipartBodyBuilder parts = new MultipartBodyBuilder();
        parts.part("file", new ByteArrayResource(imageBytes) {
            @Override public String getFilename() { return resolvedFilename; }
        }).contentType(contentType);
        parts.part("model", model);
        parts.part("language", language);
        parts.part("source_type", sourceType);
        try {
            MlRecognitionResponse body = restClient.post()
                    .uri("/ml/v1/handwriting/recognize")
                    .contentType(MediaType.MULTIPART_FORM_DATA)
                    .body(parts.build())
                    .retrieve()
                    .body(MlRecognitionResponse.class);
            if (body == null) throw new IOException("ML service returned an empty response");
            List<DocumentExtractionResponse.ReconstructedWordSpan> spans = body.wordSpans() == null
                    ? List.of()
                    : body.wordSpans().stream().map(span -> new DocumentExtractionResponse.ReconstructedWordSpan(
                            span.start(), span.end(), span.literalText(), span.reconstructedText(),
                            span.confidence(), span.correctionKind())).toList();
            return Optional.of(new OcrResult(body.rawText(), body.reconstructedText(), body.overallConfidence(),
                    body.extractionEngine(), spans));
        } catch (RestClientException exception) {
            throw new IOException("ML handwriting recognition request failed", exception);
        }
    }

    private record MlRecognitionResponse(String rawText, String reconstructedText,
            double overallConfidence, String extractionEngine, List<MlWordSpan> wordSpans) { }
    private record MlWordSpan(int start, int end, String literalText, String reconstructedText,
            double confidence, String correctionKind) { }
}
