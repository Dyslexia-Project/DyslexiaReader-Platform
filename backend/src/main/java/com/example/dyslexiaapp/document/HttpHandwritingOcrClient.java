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
    public Optional<OcrResult> recognizePng(byte[] pngBytes, String model, String language) throws IOException {
        MultipartBodyBuilder parts = new MultipartBodyBuilder();
        parts.part("file", new ByteArrayResource(pngBytes) {
            @Override public String getFilename() { return "scanned-page.png"; }
        }).contentType(MediaType.IMAGE_PNG);
        parts.part("model", model);
        parts.part("language", language);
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
            String engine = switch (model) {
                case "trocr" -> "trocr-onnx";
                case "crnn" -> "crnn-bilstm-ctc";
                default -> throw new IOException("Unsupported model requested for OCR");
            };
            return Optional.of(new OcrResult(body.rawText(), body.reconstructedText(), body.confidence(), engine, spans));
        } catch (RestClientException exception) {
            throw new IOException("ML handwriting recognition request failed", exception);
        }
    }

    private record MlRecognitionResponse(String rawText, String reconstructedText,
            double confidence, List<MlWordSpan> wordSpans) { }
    private record MlWordSpan(int start, int end, String literalText, String reconstructedText,
            double confidence, String correctionKind) { }
}
