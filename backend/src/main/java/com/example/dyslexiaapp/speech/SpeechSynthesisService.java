package com.example.dyslexiaapp.speech;

import com.example.dyslexiaapp.quota.QuotaEnforcementService;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.http.HttpStatus;
import org.springframework.lang.Nullable;
import org.springframework.stereotype.Service;
import org.springframework.web.server.ResponseStatusException;

import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.time.Instant;
import java.time.temporal.ChronoUnit;
import java.util.List;
import java.util.Locale;
import java.util.Optional;
import java.util.concurrent.ConcurrentHashMap;

@Service
public class SpeechSynthesisService {

    private static final Logger logger = LoggerFactory.getLogger(SpeechSynthesisService.class);
    private static final String ROMANIAN_WAVENET_VOICE = "ro-RO-Wavenet-B";
    private static final String ROMANIAN_STANDARD_VOICE = "ro-RO-Standard-B";
    private static final String SYNTHESIZE_ENDPOINT = "POST /api/v1/speech/synthesize";

    public static final List<SpeechDtos.VoiceInfo> SUPPORTED_VOICES = List.of(
            new SpeechDtos.VoiceInfo(
                    "en-US-Neural2-F",
                    "Aria — English US Neural",
                    "en-US",
                    "English (US)",
                    "FEMALE",
                    "cloud",
                    "NEURAL2",
                    SpeechDtos.TimingGranularity.WORD_AND_SENTENCE,
                    true
            ),
            new SpeechDtos.VoiceInfo(
                    "en-US-Neural2-D",
                    "Roger — English US Neural",
                    "en-US",
                    "English (US)",
                    "MALE",
                    "cloud",
                    "NEURAL2",
                    SpeechDtos.TimingGranularity.WORD_AND_SENTENCE,
                    true
            ),
            new SpeechDtos.VoiceInfo(
                    "en-GB-Neural2-A",
                    "Mia — English UK Neural",
                    "en-GB",
                    "English (UK)",
                    "FEMALE",
                    "cloud",
                    "NEURAL2",
                    SpeechDtos.TimingGranularity.WORD_AND_SENTENCE,
                    true
            ),
            new SpeechDtos.VoiceInfo(
                    ROMANIAN_WAVENET_VOICE,
                    "Elena — Română WaveNet",
                    "ro-RO",
                    "Română",
                    "FEMALE",
                    "cloud",
                    "WAVENET",
                    SpeechDtos.TimingGranularity.WORD_AND_SENTENCE,
                    true
            ),
            new SpeechDtos.VoiceInfo(
                    ROMANIAN_STANDARD_VOICE,
                    "Ioana — Română Standard",
                    "ro-RO",
                    "Română",
                    "FEMALE",
                    "cloud",
                    "STANDARD",
                    SpeechDtos.TimingGranularity.WORD_AND_SENTENCE,
                    true
            )
    );

    private final GoogleCloudTtsClient client;
    private final SsmlMarkBuilder markBuilder;
    private final TtsCacheRepository repository;
    @Nullable
    private final QuotaEnforcementService quotaService;
    private final ConcurrentHashMap<String, TtsCacheEntry> l1Cache = new ConcurrentHashMap<>();

    @Value("${dyslexia.tts.cache-ttl-hours:48}")
    private int cacheTtlHours = 48;

    public SpeechSynthesisService(GoogleCloudTtsClient client,
                                  SsmlMarkBuilder markBuilder,
                                  TtsCacheRepository repository) {
        this(client, markBuilder, repository, null);
    }

    @Autowired
    public SpeechSynthesisService(GoogleCloudTtsClient client,
                                  SsmlMarkBuilder markBuilder,
                                  TtsCacheRepository repository,
                                  @Nullable QuotaEnforcementService quotaService) {
        this.client = client;
        this.markBuilder = markBuilder;
        this.repository = repository;
        this.quotaService = quotaService;
    }

    public SpeechDtos.VoiceCatalogResponse getCatalog() {
        return new SpeechDtos.VoiceCatalogResponse(
                1,
                "cloud",
                "google-cloud-tts",
                client.isAvailable(),
                SUPPORTED_VOICES
        );
    }

    public SpeechDtos.SynthesizeResponse synthesize(SpeechDtos.SynthesizeRequest request) {
        return synthesize(request, null, null, null);
    }

    public SpeechDtos.SynthesizeResponse synthesize(
            SpeechDtos.SynthesizeRequest request,
            @Nullable String jwtSubject,
            @Nullable String clientIp,
            @Nullable String idempotencyKey) {
        if (request == null || request.text() == null || request.text().trim().isEmpty()) {
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "Text must not be blank");
        }
        if (request.text().length() > 2500) {
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "Text length exceeds maximum limit of 2500 characters");
        }

        double resolvedSpeed = (request.speed() != null) ? request.speed() : 1.0;
        if (!Double.isFinite(resolvedSpeed) || resolvedSpeed < 0.25 || resolvedSpeed > 4.0) {
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "Speed must be between 0.25 and 4.0");
        }

        String resolvedVoiceId = request.voiceId();
        if (resolvedVoiceId == null || resolvedVoiceId.trim().isEmpty()) {
            resolvedVoiceId = resolveDefaultVoice(request.language());
        } else {
            resolvedVoiceId = resolvedVoiceId.trim();
            if (resolvedVoiceId.equalsIgnoreCase("ro-RO-Wavenet-A")) {
                resolvedVoiceId = ROMANIAN_WAVENET_VOICE;
            } else if (resolvedVoiceId.equalsIgnoreCase("ro-RO-Standard-A")) {
                resolvedVoiceId = ROMANIAN_STANDARD_VOICE;
            }
        }

        final String voiceIdToLookup = resolvedVoiceId;
        SpeechDtos.VoiceInfo voiceInfo = SUPPORTED_VOICES.stream()
                .filter(v -> v.voiceId().equalsIgnoreCase(voiceIdToLookup))
                .findFirst()
                .orElseThrow(() -> new ResponseStatusException(HttpStatus.BAD_REQUEST, "Unsupported voiceId: " + voiceIdToLookup));

        resolvedVoiceId = voiceInfo.voiceId();
        String resolvedLanguage = voiceInfo.language();

        String cacheHash = computeCacheHash(request.text(), resolvedVoiceId, resolvedSpeed);
        QuotaEnforcementService.CallerScope caller = quotaService != null
                ? quotaService.resolveCaller(jwtSubject, clientIp)
                : null;

        // 0. Check Idempotency-Key deduplication first (zero extra charge on retry)
        if (quotaService != null && caller != null && idempotencyKey != null && !idempotencyKey.isBlank()) {
            Optional<SpeechDtos.SynthesizeResponse> cachedIdempotent = quotaService.findIdempotentResponse(
                    caller, SYNTHESIZE_ENDPOINT, idempotencyKey, cacheHash, SpeechDtos.SynthesizeResponse.class);
            if (cachedIdempotent.isPresent()) {
                return cachedIdempotent.get();
            }
        }

        Instant now = Instant.now();

        // 1. Check L1 in-memory cache (zero billed quota deduction)
        TtsCacheEntry l1Entry = l1Cache.get(cacheHash);
        if (l1Entry != null && l1Entry.getExpiresAt().isAfter(now)) {
            logCacheEvent(cacheHash, resolvedVoiceId, request.text().length(), true);
            SpeechDtos.SynthesizeResponse response = toSynthesizeResponse(l1Entry, true);
            if (quotaService != null && caller != null) {
                quotaService.recordTtsCacheHit(caller, request.text().length());
                quotaService.saveIdempotentResponse(caller, SYNTHESIZE_ENDPOINT, idempotencyKey, cacheHash, 200, response);
            }
            return response;
        }

        // 2. Check L2 PostgreSQL cache (zero billed quota deduction)
        if (repository != null) {
            try {
                Optional<TtsCacheEntry> dbEntry = repository.findById(cacheHash);
                if (dbEntry.isPresent()) {
                    TtsCacheEntry entry = dbEntry.get();
                    if (entry.getExpiresAt().isAfter(now)) {
                        l1Cache.put(cacheHash, entry);
                        logCacheEvent(cacheHash, resolvedVoiceId, request.text().length(), true);
                        SpeechDtos.SynthesizeResponse response = toSynthesizeResponse(entry, true);
                        if (quotaService != null && caller != null) {
                            quotaService.recordTtsCacheHit(caller, request.text().length());
                            quotaService.saveIdempotentResponse(caller, SYNTHESIZE_ENDPOINT, idempotencyKey, cacheHash, 200, response);
                        }
                        return response;
                    }
                }
            } catch (Exception ex) {
                logger.warn("L2 cache read failed (fallback to live synthesis): {}", ex.getMessage());
            }
        }

        // 3. Cache Miss: atomically reserve quota BEFORE invoking external cloud TTS
        QuotaEnforcementService.Reservation reservation = null;
        if (quotaService != null && caller != null) {
            reservation = quotaService.reserveOrThrow(
                    caller, QuotaEnforcementService.ResourceType.TTS_CHARS, request.text().length());
        }

        final GoogleCloudTtsClient.SynthesisResult synthesisResult;
        final SsmlMarkBuilder.SsmlPlan plan;
        try {
            logCacheEvent(cacheHash, resolvedVoiceId, request.text().length(), false);
            plan = markBuilder.buildPlan(request.text(), resolvedLanguage);
            synthesisResult = client.synthesize(plan, resolvedVoiceId, resolvedLanguage, resolvedSpeed);
        } catch (RuntimeException ex) {
            if (quotaService != null && reservation != null) {
                quotaService.rollbackReservation(reservation);
            }
            throw ex;
        }

        List<SpeechDtos.SpeechMark> speechMarks =
                markBuilder.buildSpeechMarks(plan, synthesisResult.timepoints(), synthesisResult.estimatedDurationMs());
        SpeechDtos.TimingGranularity timingGranularity = markBuilder.resolveGranularity(speechMarks);

        Instant expiresAt = now.plus(cacheTtlHours, ChronoUnit.HOURS);
        TtsCacheEntry newEntry = new TtsCacheEntry(
                cacheHash,
                resolvedVoiceId,
                resolvedLanguage,
                resolvedSpeed,
                request.text().length(),
                synthesisResult.audioMimeType(),
                synthesisResult.audioContent(),
                timingGranularity.name(),
                speechMarks,
                now,
                expiresAt
        );

        l1Cache.put(cacheHash, newEntry);
        if (repository != null) {
            try {
                repository.save(newEntry);
            } catch (Exception ex) {
                logger.warn("L2 cache write failed: {}", ex.getMessage());
            }
        }

        SpeechDtos.SynthesizeResponse response = new SpeechDtos.SynthesizeResponse(
                1,
                "cloud",
                resolvedVoiceId,
                resolvedLanguage,
                resolvedSpeed,
                false,
                cacheHash,
                request.text().length(),
                synthesisResult.audioMimeType(),
                synthesisResult.audioContent(),
                timingGranularity,
                speechMarks
        );

        if (quotaService != null && caller != null) {
            quotaService.commitUsageEvent(reservation);
            quotaService.saveIdempotentResponse(caller, SYNTHESIZE_ENDPOINT, idempotencyKey, cacheHash, 200, response);
        }
        return response;
    }

    public static String computeCacheHash(String text, String voiceId, double speed) {
        String formattedSpeed = String.format(Locale.ROOT, "%.2f", speed);
        String rawKey = "2|" + voiceId + "|" + formattedSpeed + "|" + text;
        try {
            MessageDigest digest = MessageDigest.getInstance("SHA-256");
            byte[] hashBytes = digest.digest(rawKey.getBytes(StandardCharsets.UTF_8));
            StringBuilder hexString = new StringBuilder(hashBytes.length * 2);
            for (byte b : hashBytes) {
                hexString.append(String.format(Locale.ROOT, "%02x", b));
            }
            return hexString.toString();
        } catch (NoSuchAlgorithmException e) {
            throw new IllegalStateException("SHA-256 digest algorithm not available", e);
        }
    }

    public void clearL1Cache() {
        l1Cache.clear();
    }

    private String resolveDefaultVoice(String language) {
        if (language == null) return "en-US-Neural2-F";
        String lower = language.trim().toLowerCase(Locale.ROOT);
        if (lower.startsWith("en-gb")) {
            return "en-GB-Neural2-A";
        }
        if (lower.startsWith("ro")) {
            return ROMANIAN_WAVENET_VOICE;
        }
        return "en-US-Neural2-F";
    }

    private SpeechDtos.SynthesizeResponse toSynthesizeResponse(TtsCacheEntry entry, boolean cacheHit) {
        SpeechDtos.TimingGranularity granularity = safeParseGranularity(entry.getTimingGranularity());
        return new SpeechDtos.SynthesizeResponse(
                1,
                "cloud",
                entry.getVoiceId(),
                entry.getLanguage(),
                entry.getSpeed(),
                cacheHit,
                entry.getCacheHash(),
                entry.getCharacterCount(),
                entry.getAudioMimeType(),
                entry.getAudioBase64(),
                granularity,
                entry.getSpeechMarks()
        );
    }

    private SpeechDtos.TimingGranularity safeParseGranularity(String value) {
        if (value == null) return SpeechDtos.TimingGranularity.NONE;
        try {
            return SpeechDtos.TimingGranularity.valueOf(value);
        } catch (IllegalArgumentException e) {
            return SpeechDtos.TimingGranularity.NONE;
        }
    }

    private void logCacheEvent(String cacheHash, String voiceId, int characterCount, boolean cacheHit) {
        logger.info("Speech synthesis [cacheHash={}, voiceId={}, characterCount={}, cacheHit={}]",
                cacheHash, voiceId, characterCount, cacheHit);
    }
}
