package com.example.dyslexiaapp.speech;

import com.fasterxml.jackson.databind.ObjectMapper;
import org.junit.jupiter.api.Test;

import java.nio.file.Files;
import java.nio.file.Path;
import java.util.List;

class SpeechContractPayloadTest {
    @Test
    void serializeResponseForSchemaValidation() throws Exception {
        var response = new SpeechDtos.SynthesizeResponse(
                1, "cloud", "en-US-Neural2-F", "en-US", 1.0, false,
                "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855",
                4, "audio/mpeg", "", SpeechDtos.TimingGranularity.WORD_AND_SENTENCE,
                List.of(new SpeechDtos.SpeechMark(0, 100, "word", 0, 4, "word")));
        Path output = Path.of("build", "contract-payloads", "speech-synthesis.json");
        Files.createDirectories(output.getParent());
        new ObjectMapper().writeValue(output.toFile(), response);
    }
}
