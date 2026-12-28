package com.example.dyslexiaapp.quota;

import com.example.dyslexiaapp.document.DocumentExtractionResponse;
import com.example.dyslexiaapp.document.HandwritingOcrClient;
import com.example.dyslexiaapp.speech.CloudTtsUnavailableException;
import com.example.dyslexiaapp.speech.GoogleCloudTtsClient;
import com.example.dyslexiaapp.speech.SsmlMarkBuilder;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.jayway.jsonpath.JsonPath;
import org.junit.jupiter.api.Tag;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.test.context.TestConfiguration;
import org.springframework.boot.webmvc.test.autoconfigure.AutoConfigureMockMvc;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Import;
import org.springframework.context.annotation.Primary;
import org.springframework.http.HttpHeaders;
import org.springframework.http.MediaType;
import org.springframework.mock.web.MockMultipartFile;
import org.springframework.test.context.DynamicPropertyRegistry;
import org.springframework.test.context.DynamicPropertySource;
import org.springframework.test.web.servlet.MockMvc;
import org.testcontainers.containers.PostgreSQLContainer;
import org.testcontainers.junit.jupiter.Container;
import org.testcontainers.junit.jupiter.Testcontainers;

import javax.imageio.ImageIO;
import java.awt.image.BufferedImage;
import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.util.Base64;
import java.util.List;
import java.util.Optional;
import java.util.concurrent.atomic.AtomicBoolean;

import static org.assertj.core.api.Assertions.assertThat;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.delete;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.multipart;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

@Tag("postgres-integration")
@Testcontainers
@SpringBootTest(properties = {
        "app.security.demo-mode=true",
        "app.billing.simulation-enabled=true",
        "dyslexia.tts.demo-mode=true",
        "spring.main.allow-bean-definition-overriding=true"
})
@AutoConfigureMockMvc
@Import(QuotaRollbackAndAuthIntegrationTest.FaultInjectionConfig.class)
class QuotaRollbackAndAuthIntegrationTest {

    @Container
    static final PostgreSQLContainer<?> postgres = new PostgreSQLContainer<>("postgres:16-alpine");

    @DynamicPropertySource
    static void database(DynamicPropertyRegistry registry) {
        registry.add("spring.datasource.url", postgres::getJdbcUrl);
        registry.add("spring.datasource.username", postgres::getUsername);
        registry.add("spring.datasource.password", postgres::getPassword);
    }

    @Autowired MockMvc mvc;
    @Autowired FaultControls faults;

    @Test
    void pkceAuthTenantIsolationIdempotencyRollbackAndTierUpgradeWorkEndToEnd() throws Exception {
        // 1. Register & login User A and User B via local HS256 JWT issuer
        String regA = mvc.perform(post("/api/v1/auth/register")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"name\":\"Alice\",\"email\":\"alice@example.com\",\"password\":\"StrongPass123!\"}"))
                .andExpect(status().isCreated())
                .andExpect(jsonPath("$.accessToken").isNotEmpty())
                .andReturn().getResponse().getContentAsString();
        String tokenA = JsonPath.read(regA, "$.accessToken");

        mvc.perform(post("/api/v1/auth/login")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"email\":\"alice@example.com\",\"password\":\"WrongPass!\"}"))
                .andExpect(status().isUnauthorized());

        String regB = mvc.perform(post("/api/v1/auth/register")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"name\":\"Bob\",\"email\":\"bob@example.com\",\"password\":\"AnotherPass123!\"}"))
                .andExpect(status().isCreated())
                .andReturn().getResponse().getContentAsString();
        String tokenB = JsonPath.read(regB, "$.accessToken");

        // 2. PKCE S256 security rejections + happy path + device auto-registration
        String verifier = "dBjftJeZ4CVP-mB92K27uhbUJU1p1r_wW1gFWFOEjXk-extra-entropy-12345";
        String challenge = Base64.getUrlEncoder().withoutPadding().encodeToString(
                MessageDigest.getInstance("SHA-256").digest(verifier.getBytes(StandardCharsets.US_ASCII)));

        // Reject non-loopback redirect URI and non-S256 method
        mvc.perform(post("/api/v1/oauth/authorize")
                        .header(HttpHeaders.AUTHORIZATION, "Bearer " + tokenA)
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"clientId\":\"dyslexia-reader-desktop-cpp\",\"redirectUri\":\"https://evil.example/cb\","
                                + "\"codeChallenge\":\"" + challenge + "\",\"codeChallengeMethod\":\"S256\",\"state\":\"s1\"}"))
                .andExpect(status().isBadRequest());

        mvc.perform(post("/api/v1/oauth/authorize")
                        .header(HttpHeaders.AUTHORIZATION, "Bearer " + tokenA)
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"clientId\":\"dyslexia-reader-desktop-cpp\",\"redirectUri\":\"http://127.0.0.1:49152/callback\","
                                + "\"codeChallenge\":\"" + challenge + "\",\"codeChallengeMethod\":\"plain\",\"state\":\"s1\"}"))
                .andExpect(status().isBadRequest());

        String authRes = mvc.perform(post("/api/v1/oauth/authorize")
                        .header(HttpHeaders.AUTHORIZATION, "Bearer " + tokenA)
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"clientId\":\"dyslexia-reader-desktop-cpp\",\"redirectUri\":\"http://127.0.0.1:49152/callback\","
                                + "\"codeChallenge\":\"" + challenge + "\",\"codeChallengeMethod\":\"S256\",\"state\":\"s1\"}"))
                .andExpect(status().isOk())
                .andReturn().getResponse().getContentAsString();
        String code = JsonPath.read(authRes, "$.code");

        // Wrong verifier rejected
        mvc.perform(post("/api/v1/oauth/token")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"code\":\"" + code + "\",\"codeVerifier\":\"wrong-verifier-aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa\","
                                + "\"clientId\":\"dyslexia-reader-desktop-cpp\",\"redirectUri\":\"http://127.0.0.1:49152/callback\"}"))
                .andExpect(status().isUnauthorized());

        // Valid exchange succeeds and registers device
        String tokenRes = mvc.perform(post("/api/v1/oauth/token")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"code\":\"" + code + "\",\"codeVerifier\":\"" + verifier + "\","
                                + "\"clientId\":\"dyslexia-reader-desktop-cpp\",\"redirectUri\":\"http://127.0.0.1:49152/callback\","
                                + "\"deviceName\":\"Alice Win11\",\"platform\":\"Windows\"}"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.accessToken").isNotEmpty())
                .andExpect(jsonPath("$.deviceId").isNotEmpty())
                .andReturn().getResponse().getContentAsString();
        String desktopJwtA = JsonPath.read(tokenRes, "$.accessToken");

        // Replaying the same authorization code must fail
        mvc.perform(post("/api/v1/oauth/token")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"code\":\"" + code + "\",\"codeVerifier\":\"" + verifier + "\","
                                + "\"clientId\":\"dyslexia-reader-desktop-cpp\",\"redirectUri\":\"http://127.0.0.1:49152/callback\"}"))
                .andExpect(status().isUnauthorized());

        // Device visible to Alice, hidden from Bob
        mvc.perform(get("/api/v1/devices").header(HttpHeaders.AUTHORIZATION, "Bearer " + desktopJwtA))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.length()").value(1));
        mvc.perform(get("/api/v1/devices").header(HttpHeaders.AUTHORIZATION, "Bearer " + tokenB))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.length()").value(0));

        // 3. Idempotency-Key deduplication, conflict detection, and per-user isolation
        String ttsBody1 = "{\"text\":\"Hello dyslexia reader test.\",\"voiceId\":\"en-US-Neural2-F\",\"speed\":1.0,\"language\":\"en-US\"}";
        int len1 = "Hello dyslexia reader test.".length();

        mvc.perform(post("/api/v1/speech/synthesize")
                        .header(HttpHeaders.AUTHORIZATION, "Bearer " + desktopJwtA)
                        .header("Idempotency-Key", "idem-shared-key-1")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content(ttsBody1))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.cacheHit").value(false));

        // Retry with same Idempotency-Key must NOT double charge Alice
        mvc.perform(post("/api/v1/speech/synthesize")
                        .header(HttpHeaders.AUTHORIZATION, "Bearer " + desktopJwtA)
                        .header("Idempotency-Key", "idem-shared-key-1")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content(ttsBody1))
                .andExpect(status().isOk());

        // Same Idempotency-Key with different payload returns 409 Conflict
        mvc.perform(post("/api/v1/speech/synthesize")
                        .header(HttpHeaders.AUTHORIZATION, "Bearer " + desktopJwtA)
                        .header("Idempotency-Key", "idem-shared-key-1")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"text\":\"Different sentence.\",\"voiceId\":\"en-US-Neural2-F\",\"speed\":1.0,\"language\":\"en-US\"}"))
                .andExpect(status().isConflict())
                .andExpect(jsonPath("$.error").value("IDEMPOTENCY_CONFLICT"));

        // User B using the exact same Idempotency-Key with different text must NOT collide with Alice
        mvc.perform(post("/api/v1/speech/synthesize")
                        .header(HttpHeaders.AUTHORIZATION, "Bearer " + tokenB)
                        .header("Idempotency-Key", "idem-shared-key-1")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"text\":\"Bob private text.\",\"voiceId\":\"en-US-Neural2-F\",\"speed\":1.0,\"language\":\"en-US\"}"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.characterCount").value("Bob private text.".length()));

        // Repeat Alice's sentence WITHOUT Idempotency-Key hits SHA-256 cache -> 0 extra billed chars, increments saved chars
        mvc.perform(post("/api/v1/speech/synthesize")
                        .header(HttpHeaders.AUTHORIZATION, "Bearer " + desktopJwtA)
                        .contentType(MediaType.APPLICATION_JSON)
                        .content(ttsBody1))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.cacheHit").value(true));

        mvc.perform(get("/api/v1/usage/summary").header(HttpHeaders.AUTHORIZATION, "Bearer " + desktopJwtA))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.tier").value("FREE"))
                .andExpect(jsonPath("$.ttsCharsLimit").value(10000))
                .andExpect(jsonPath("$.ttsCharsUsed").value(len1))
                .andExpect(jsonPath("$.ttsCacheHitCharsSaved").value(len1));

        // 4. Atomic TTS quota rollback on simulated upstream provider failure
        faults.failNextTts.set(true);
        mvc.perform(post("/api/v1/speech/synthesize")
                        .header(HttpHeaders.AUTHORIZATION, "Bearer " + desktopJwtA)
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"text\":\"This upstream TTS call will fail and must roll back.\",\"voiceId\":\"en-US-Neural2-F\",\"speed\":1.0,\"language\":\"en-US\"}"))
                .andExpect(status().isServiceUnavailable())
                .andExpect(jsonPath("$.fallbackRecommendation").value("LOCAL_TTS"));
        faults.failNextTts.set(false);

        mvc.perform(get("/api/v1/usage/summary").header(HttpHeaders.AUTHORIZATION, "Bearer " + desktopJwtA))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.ttsCharsUsed").value(len1));

        // 5. Atomic OCR quota rollback on simulated upstream ML failure, then successful OCR increments by 1
        byte[] pngBytes = createTinyPng();
        MockMultipartFile pngFile = new MockMultipartFile("file", "note.png", "image/png", pngBytes);

        faults.failNextOcr.set(true);
        mvc.perform(multipart("/api/v1/documents/extract")
                        .file(pngFile)
                        .param("language", "en-US")
                        .param("model", "trocr")
                        .param("imageType", "HANDWRITTEN_IMAGE")
                        .header(HttpHeaders.AUTHORIZATION, "Bearer " + desktopJwtA))
                .andExpect(status().isServiceUnavailable());
        faults.failNextOcr.set(false);

        mvc.perform(get("/api/v1/usage/summary").header(HttpHeaders.AUTHORIZATION, "Bearer " + desktopJwtA))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.ocrPagesUsed").value(0));

        mvc.perform(multipart("/api/v1/documents/extract")
                        .file(pngFile)
                        .param("language", "en-US")
                        .param("model", "trocr")
                        .param("imageType", "HANDWRITTEN_IMAGE")
                        .header(HttpHeaders.AUTHORIZATION, "Bearer " + desktopJwtA))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.reconstructedText").value("bird"));

        mvc.perform(get("/api/v1/usage/summary").header(HttpHeaders.AUTHORIZATION, "Bearer " + desktopJwtA))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.ocrPagesUsed").value(1));

        // 6. Exhaust Free tier (10,000 chars) -> 402 LOCAL_TTS -> simulate STUDENT_PRO -> succeeds
        for (int i = 0; i < 4; i++) {
            String chunk = ("Block" + i + " ").repeat(300); // ~2,100 chars each, total 8,400 + len1
            mvc.perform(post("/api/v1/speech/synthesize")
                            .header(HttpHeaders.AUTHORIZATION, "Bearer " + desktopJwtA)
                            .contentType(MediaType.APPLICATION_JSON)
                            .content("{\"text\":\"" + chunk + "\",\"voiceId\":\"en-US-Neural2-F\",\"speed\":1.0,\"language\":\"en-US\"}"))
                    .andExpect(status().isOk());
        }

        String overLimitChunk = "Overflow ".repeat(220); // ~1,980 chars -> exceeds 10,000 Free limit
        mvc.perform(post("/api/v1/speech/synthesize")
                        .header(HttpHeaders.AUTHORIZATION, "Bearer " + desktopJwtA)
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"text\":\"" + overLimitChunk + "\",\"voiceId\":\"en-US-Neural2-F\",\"speed\":1.0,\"language\":\"en-US\"}"))
                .andExpect(status().isPaymentRequired())
                .andExpect(jsonPath("$.error").value("QUOTA_EXCEEDED"))
                .andExpect(jsonPath("$.fallbackRecommendation").value("LOCAL_TTS"));

        // Upgrade via sandbox simulation -> succeeds
        mvc.perform(post("/api/v1/subscriptions/simulate-tier")
                        .header(HttpHeaders.AUTHORIZATION, "Bearer " + desktopJwtA)
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"tier\":\"STUDENT_PRO\"}"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.tier").value("STUDENT_PRO"))
                .andExpect(jsonPath("$.ttsCharsLimit").value(300000));

        mvc.perform(post("/api/v1/speech/synthesize")
                        .header(HttpHeaders.AUTHORIZATION, "Bearer " + desktopJwtA)
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"text\":\"" + overLimitChunk + "\",\"voiceId\":\"en-US-Neural2-F\",\"speed\":1.0,\"language\":\"en-US\"}"))
                .andExpect(status().isOk());

        // Verify Bob's usage is still untouched by Alice's exhaustion
        String bobUsage = mvc.perform(get("/api/v1/usage/summary").header(HttpHeaders.AUTHORIZATION, "Bearer " + tokenB))
                .andExpect(status().isOk())
                .andReturn().getResponse().getContentAsString();
        assertThat((Integer) JsonPath.read(bobUsage, "$.ttsCharsUsed")).isEqualTo("Bob private text.".length());
        assertThat((Integer) JsonPath.read(bobUsage, "$.ocrPagesUsed")).isZero();

        // 7. Short-lived 15m JWTs, refresh token rotation, reuse detection & instant device revocation
        assertThat((Integer) JsonPath.read(tokenRes, "$.expiresIn")).isEqualTo(900);
        String initialRefresh = JsonPath.read(tokenRes, "$.refreshToken");
        String aliceDeviceId = JsonPath.read(tokenRes, "$.deviceId");
        assertThat(initialRefresh).startsWith("rt_");

        // Rotate via /api/v1/oauth/token (grantType=refresh_token)
        String rotatedRes = mvc.perform(post("/api/v1/oauth/token")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"grantType\":\"refresh_token\",\"refreshToken\":\"" + initialRefresh + "\"}"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.expiresIn").value(900))
                .andExpect(jsonPath("$.accessToken").isNotEmpty())
                .andExpect(jsonPath("$.refreshToken").isNotEmpty())
                .andReturn().getResponse().getContentAsString();
        String rotatedJwt = JsonPath.read(rotatedRes, "$.accessToken");
        String rotatedRefresh = JsonPath.read(rotatedRes, "$.refreshToken");
        assertThat(rotatedRefresh).isNotEqualTo(initialRefresh);

        // Replaying the already-consumed initial refresh token triggers reuse detection & revokes the family + device
        mvc.perform(post("/api/v1/auth/refresh")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"refreshToken\":\"" + initialRefresh + "\"}"))
                .andExpect(status().isUnauthorized());

        // Both the rotated refresh token AND the still-unexpired 15m rotated access JWT must now be rejected
        mvc.perform(post("/api/v1/auth/refresh")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"refreshToken\":\"" + rotatedRefresh + "\"}"))
                .andExpect(status().isUnauthorized());
        mvc.perform(get("/api/v1/devices").header(HttpHeaders.AUTHORIZATION, "Bearer " + rotatedJwt))
                .andExpect(status().isUnauthorized());

        // Direct device disconnect immediately invalidates a freshly issued device JWT
        String bobDevAuth = mvc.perform(post("/api/v1/auth/login")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"email\":\"bob@example.com\",\"password\":\"AnotherPass123!\","
                                + "\"deviceName\":\"Bob Laptop\",\"platform\":\"Linux\"}"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.deviceId").isNotEmpty())
                .andReturn().getResponse().getContentAsString();
        String bobLaptopJwt = JsonPath.read(bobDevAuth, "$.accessToken");
        String bobLaptopId = JsonPath.read(bobDevAuth, "$.deviceId");
        assertThat(aliceDeviceId).isNotBlank();

        mvc.perform(delete("/api/v1/devices/" + bobLaptopId)
                        .header(HttpHeaders.AUTHORIZATION, "Bearer " + tokenB))
                .andExpect(status().isNoContent());
        mvc.perform(get("/api/v1/usage/summary").header(HttpHeaders.AUTHORIZATION, "Bearer " + bobLaptopJwt))
                .andExpect(status().isUnauthorized());
    }

    private static byte[] createTinyPng() throws IOException {
        BufferedImage img = new BufferedImage(4, 4, BufferedImage.TYPE_INT_RGB);
        try (ByteArrayOutputStream baos = new ByteArrayOutputStream()) {
            ImageIO.write(img, "png", baos);
            return baos.toByteArray();
        }
    }

    static class FaultControls {
        final AtomicBoolean failNextTts = new AtomicBoolean(false);
        final AtomicBoolean failNextOcr = new AtomicBoolean(false);
    }

    @TestConfiguration(proxyBeanMethods = false)
    static class FaultInjectionConfig {
        @Bean
        FaultControls faultControls() {
            return new FaultControls();
        }

        @Bean
        @Primary
        GoogleCloudTtsClient controllableTtsClient(FaultControls faults) {
            return new GoogleCloudTtsClient(
                    new ObjectMapper(),
                    "",
                    "https://texttospeech.googleapis.com/v1beta1/text:synthesize",
                    true) {
                @Override
                public SynthesisResult synthesize(SsmlMarkBuilder.SsmlPlan plan, String voiceId, String language, double speed) {
                    if (faults.failNextTts.get()) {
                        throw new CloudTtsUnavailableException("Simulated Google Cloud TTS outage");
                    }
                    return super.synthesize(plan, voiceId, language, speed);
                }
            };
        }

        @Bean
        @Primary
        HandwritingOcrClient controllableOcrClient(FaultControls faults) {
            return new HandwritingOcrClient() {
                @Override
                public boolean isAvailable() {
                    return true;
                }

                @Override
                public Optional<OcrResult> recognizePng(byte[] pngBytes, String model, String language, String sourceType)
                        throws IOException {
                    if (faults.failNextOcr.get()) {
                        throw new IOException("Simulated ML OCR outage");
                    }
                    return Optional.of(new OcrResult(
                            "dird",
                            "bird",
                            0.94,
                            "trocr-onnx",
                            List.of(new DocumentExtractionResponse.ReconstructedWordSpan(
                                    0, 4, "dird", "bird", 0.94, "MIRROR_REVERSAL"))
                    ));
                }
            };
        }
    }
}
