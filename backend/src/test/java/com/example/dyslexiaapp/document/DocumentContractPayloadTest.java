package com.example.dyslexiaapp.document;

import com.fasterxml.jackson.databind.ObjectMapper;
import org.junit.jupiter.api.Test;

import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;

class DocumentContractPayloadTest {
    @Test
    void serializeActualExtractionResponseForSchemaValidation() throws Exception {
        var service = new DocumentExtractionService(new UnavailableHandwritingOcrClient(), 80, 120f);
        var result = service.extract("Reading example".getBytes(StandardCharsets.UTF_8),
                DocumentExtractionResponse.Format.TXT, "en-US", "trocr", "HANDWRITTEN_IMAGE");
        Path output = Path.of("build", "contract-payloads", "document-extract-v1.json");
        Files.createDirectories(output.getParent());
        new ObjectMapper().writeValue(output.toFile(), result);
    }
}
