package com.example.dyslexiaapp.quota;

import com.example.dyslexiaapp.auth.AuthenticatedUserService;
import com.example.dyslexiaapp.auth.UserAccount;
import com.example.dyslexiaapp.auth.UserAccountRepository;
import com.fasterxml.jackson.core.JsonProcessingException;
import com.fasterxml.jackson.databind.ObjectMapper;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.dao.DataIntegrityViolationException;
import org.springframework.http.HttpStatus;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Service;
import org.springframework.transaction.PlatformTransactionManager;
import org.springframework.transaction.TransactionDefinition;
import org.springframework.transaction.support.TransactionTemplate;
import org.springframework.web.server.ResponseStatusException;

import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.sql.Timestamp;
import java.time.Instant;
import java.time.LocalDate;
import java.time.YearMonth;
import java.time.ZoneOffset;
import java.time.temporal.ChronoUnit;
import java.util.List;
import java.util.Locale;
import java.util.Optional;
import java.util.UUID;
import java.util.concurrent.ConcurrentHashMap;

@Service
public class QuotaEnforcementService {
    private static final Logger logger = LoggerFactory.getLogger(QuotaEnforcementService.class);
    private static final double EUR_PER_CHAR_NEURAL2 = 0.000015; // ~€15 / 1M chars
    private static final int MAX_ANON_BUCKETS = 10_000;
    private static final long ANON_WINDOW_SECONDS = 3600L;
    private static final int MAX_IDEMPOTENCY_KEY_LENGTH = 128;

    private final JdbcTemplate jdbc;
    private final TransactionTemplate requiresNewTx;
    private final AuthenticatedUserService authenticatedUsers;
    private final UserAccountRepository userAccounts;
    private final ObjectMapper objectMapper = new ObjectMapper();
    private final ConcurrentHashMap<String, AnonWindow> anonBuckets = new ConcurrentHashMap<>();

    private final boolean simulationEnabled;
    private final int anonTtsCharsPerHour;
    private final int anonOcrPagesPerHour;

    public QuotaEnforcementService(
            JdbcTemplate jdbc,
            PlatformTransactionManager txManager,
            AuthenticatedUserService authenticatedUsers,
            UserAccountRepository userAccounts,
            @Value("${app.billing.simulation-enabled:false}") boolean simulationEnabled,
            @Value("${app.quota.anon-tts-chars-per-hour:5000}") int anonTtsCharsPerHour,
            @Value("${app.quota.anon-ocr-pages-per-hour:5}") int anonOcrPagesPerHour) {
        this.jdbc = jdbc;
        this.requiresNewTx = new TransactionTemplate(txManager);
        this.requiresNewTx.setPropagationBehavior(TransactionDefinition.PROPAGATION_REQUIRES_NEW);
        this.authenticatedUsers = authenticatedUsers;
        this.userAccounts = userAccounts;
        this.simulationEnabled = simulationEnabled;
        this.anonTtsCharsPerHour = anonTtsCharsPerHour;
        this.anonOcrPagesPerHour = anonOcrPagesPerHour;
    }

    public enum ResourceType {
        TTS_CHARS,
        OCR_PAGES
    }

    public record CallerScope(UUID userId, String scopeKey, boolean authenticated) { }

    public record Reservation(
            CallerScope caller,
            ResourceType resourceType,
            String periodMonth,
            int units,
            boolean active) {
        public static Reservation none(CallerScope caller, ResourceType resourceType) {
            return new Reservation(caller, resourceType, currentPeriodMonth(), 0, false);
        }
    }

    public CallerScope resolveCaller(String jwtSubject, String clientIp) {
        if (jwtSubject != null && !jwtSubject.isBlank()) {
            UserAccount user = authenticatedUsers.getOrCreate(jwtSubject);
            return new CallerScope(user.getId(), "user:" + user.getId(), true);
        }
        String safeIp = (clientIp == null || clientIp.isBlank()) ? "unknown" : clientIp.trim();
        return new CallerScope(null, "anon:" + sha256Hex(safeIp), false);
    }

    public <T> Optional<T> findIdempotentResponse(
            CallerScope caller,
            String endpoint,
            String rawKey,
            String requestHash,
            Class<T> responseType) {
        String key = normalizeIdempotencyKey(rawKey);
        if (key == null) {
            return Optional.empty();
        }
        List<StoredIdempotency> rows = jdbc.query(
                """
                SELECT request_hash, response_body, expires_at
                FROM idempotency_keys
                WHERE scope_key = ? AND endpoint = ? AND idempotency_key = ?
                """,
                (rs, rowNum) -> new StoredIdempotency(
                        rs.getString("request_hash"),
                        rs.getString("response_body"),
                        rs.getTimestamp("expires_at").toInstant()),
                caller.scopeKey(), endpoint, key
        );
        if (rows.isEmpty()) {
            return Optional.empty();
        }
        StoredIdempotency existing = rows.getFirst();
        if (!existing.expiresAt().isAfter(Instant.now())) {
            requiresNewTx.executeWithoutResult(status -> jdbc.update(
                    "DELETE FROM idempotency_keys WHERE scope_key = ? AND endpoint = ? AND idempotency_key = ?",
                    caller.scopeKey(), endpoint, key));
            return Optional.empty();
        }
        if (!existing.requestHash().equals(requestHash)) {
            throw new IdempotencyConflictException(
                    "Idempotency-Key was already used with a different request payload");
        }
        try {
            return Optional.of(objectMapper.readValue(existing.responseBody(), responseType));
        } catch (JsonProcessingException ex) {
            logger.warn("Failed to deserialize cached idempotent response: {}", ex.getMessage());
            return Optional.empty();
        }
    }

    public void saveIdempotentResponse(
            CallerScope caller,
            String endpoint,
            String rawKey,
            String requestHash,
            int statusCode,
            Object responseBody) {
        String key = normalizeIdempotencyKey(rawKey);
        if (key == null || responseBody == null) {
            return;
        }
        final String serialized;
        try {
            serialized = objectMapper.writeValueAsString(responseBody);
        } catch (JsonProcessingException ex) {
            logger.warn("Failed to serialize idempotent response: {}", ex.getMessage());
            return;
        }
        Instant now = Instant.now();
        Instant expiresAt = now.plus(24, ChronoUnit.HOURS);
        try {
            requiresNewTx.executeWithoutResult(status -> jdbc.update(
                    """
                    INSERT INTO idempotency_keys
                        (id, scope_key, endpoint, idempotency_key, request_hash, response_status, response_body, created_at, expires_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT (scope_key, endpoint, idempotency_key) DO NOTHING
                    """,
                    UUID.randomUUID(),
                    caller.scopeKey(),
                    endpoint,
                    key,
                    requestHash,
                    statusCode,
                    serialized,
                    Timestamp.from(now),
                    Timestamp.from(expiresAt)
            ));
        } catch (DataIntegrityViolationException ex) {
            logger.debug("Concurrent idempotency key write ignored for scope {}", caller.scopeKey());
        }
    }

    public Reservation reserveOrThrow(CallerScope caller, ResourceType resourceType, int units) {
        if (units <= 0) {
            return Reservation.none(caller, resourceType);
        }
        if (!caller.authenticated()) {
            reserveAnonymousOrThrow(caller.scopeKey(), resourceType, units);
            return new Reservation(caller, resourceType, currentPeriodMonth(), units, true);
        }

        String periodMonth = currentPeriodMonth();
        requiresNewTx.executeWithoutResult(status -> {
            jdbc.update(
                    """
                    INSERT INTO user_monthly_allowances (user_id, period_month, tts_chars_used, tts_cache_hit_chars_saved, ocr_pages_used, updated_at)
                    VALUES (?, ?, 0, 0, 0, CURRENT_TIMESTAMP)
                    ON CONFLICT (user_id, period_month) DO NOTHING
                    """,
                    caller.userId(), periodMonth
            );

            TierLimits limits = loadUserTierLimits(caller.userId());
            AllowanceRow locked = jdbc.queryForObject(
                    """
                    SELECT tts_chars_used, tts_cache_hit_chars_saved, ocr_pages_used
                    FROM user_monthly_allowances
                    WHERE user_id = ? AND period_month = ?
                    FOR UPDATE
                    """,
                    (rs, rowNum) -> new AllowanceRow(
                            rs.getInt("tts_chars_used"),
                            rs.getInt("tts_cache_hit_chars_saved"),
                            rs.getInt("ocr_pages_used")),
                    caller.userId(), periodMonth
            );
            if (locked == null) {
                throw new IllegalStateException("Allowance row missing after upsert");
            }

            if (resourceType == ResourceType.TTS_CHARS) {
                if (locked.ttsCharsUsed() + units > limits.monthlyTtsChars()) {
                    throw new QuotaExceededException(
                            HttpStatus.PAYMENT_REQUIRED,
                            "QUOTA_EXCEEDED",
                            "LOCAL_TTS",
                            "Monthly Cloud TTS allowance (" + limits.monthlyTtsChars()
                                    + " chars on " + limits.displayName() + ") reached. Falling back to local TTS."
                    );
                }
                jdbc.update(
                        """
                        UPDATE user_monthly_allowances
                        SET tts_chars_used = tts_chars_used + ?, updated_at = CURRENT_TIMESTAMP
                        WHERE user_id = ? AND period_month = ?
                        """,
                        units, caller.userId(), periodMonth
                );
            } else {
                if (locked.ocrPagesUsed() + units > limits.monthlyOcrPages()) {
                    throw new QuotaExceededException(
                            HttpStatus.PAYMENT_REQUIRED,
                            "QUOTA_EXCEEDED",
                            "LOCAL_OCR",
                            "Monthly ML OCR page allowance (" + limits.monthlyOcrPages()
                                    + " pages on " + limits.displayName() + ") reached."
                    );
                }
                jdbc.update(
                        """
                        UPDATE user_monthly_allowances
                        SET ocr_pages_used = ocr_pages_used + ?, updated_at = CURRENT_TIMESTAMP
                        WHERE user_id = ? AND period_month = ?
                        """,
                        units, caller.userId(), periodMonth
                );
            }
        });
        return new Reservation(caller, resourceType, periodMonth, units, true);
    }

    public void commitUsageEvent(Reservation reservation) {
        if (reservation == null || !reservation.active() || reservation.units() <= 0) {
            return;
        }
        requiresNewTx.executeWithoutResult(status -> jdbc.update(
                """
                INSERT INTO usage_events (id, user_id, scope_key, resource_type, units, cache_hit, created_at)
                VALUES (?, ?, ?, ?, ?, FALSE, CURRENT_TIMESTAMP)
                """,
                UUID.randomUUID(),
                reservation.caller().userId(),
                reservation.caller().scopeKey(),
                reservation.resourceType().name(),
                reservation.units()
        ));
    }

    public void rollbackReservation(Reservation reservation) {
        if (reservation == null || !reservation.active() || reservation.units() <= 0) {
            return;
        }
        if (!reservation.caller().authenticated()) {
            rollbackAnonymous(reservation.caller().scopeKey(), reservation.resourceType(), reservation.units());
            return;
        }
        requiresNewTx.executeWithoutResult(status -> {
            if (reservation.resourceType() == ResourceType.TTS_CHARS) {
                jdbc.update(
                        """
                        UPDATE user_monthly_allowances
                        SET tts_chars_used = GREATEST(0, tts_chars_used - ?), updated_at = CURRENT_TIMESTAMP
                        WHERE user_id = ? AND period_month = ?
                        """,
                        reservation.units(), reservation.caller().userId(), reservation.periodMonth()
                );
            } else {
                jdbc.update(
                        """
                        UPDATE user_monthly_allowances
                        SET ocr_pages_used = GREATEST(0, ocr_pages_used - ?), updated_at = CURRENT_TIMESTAMP
                        WHERE user_id = ? AND period_month = ?
                        """,
                        reservation.units(), reservation.caller().userId(), reservation.periodMonth()
                );
            }
        });
    }

    public void recordTtsCacheHit(CallerScope caller, int characters) {
        if (characters <= 0) {
            return;
        }
        String periodMonth = currentPeriodMonth();
        requiresNewTx.executeWithoutResult(status -> {
            if (caller.authenticated() && caller.userId() != null) {
                jdbc.update(
                        """
                        INSERT INTO user_monthly_allowances (user_id, period_month, tts_chars_used, tts_cache_hit_chars_saved, ocr_pages_used, updated_at)
                        VALUES (?, ?, 0, ?, 0, CURRENT_TIMESTAMP)
                        ON CONFLICT (user_id, period_month)
                        DO UPDATE SET tts_cache_hit_chars_saved = user_monthly_allowances.tts_cache_hit_chars_saved + EXCLUDED.tts_cache_hit_chars_saved,
                                      updated_at = CURRENT_TIMESTAMP
                        """,
                        caller.userId(), periodMonth, characters
                );
            }
            jdbc.update(
                    """
                    INSERT INTO usage_events (id, user_id, scope_key, resource_type, units, cache_hit, created_at)
                    VALUES (?, ?, ?, 'TTS_CHARS', ?, TRUE, CURRENT_TIMESTAMP)
                    """,
                    UUID.randomUUID(),
                    caller.userId(),
                    caller.scopeKey(),
                    characters
            );
        });
    }

    public QuotaDtos.UsageSummaryResponse getUsageSummary(String jwtSubject) {
        UserAccount user = authenticatedUsers.getOrCreate(jwtSubject);
        String periodMonth = currentPeriodMonth();
        TierLimits limits = loadUserTierLimits(user.getId());
        List<AllowanceRow> rows = jdbc.query(
                """
                SELECT tts_chars_used, tts_cache_hit_chars_saved, ocr_pages_used
                FROM user_monthly_allowances
                WHERE user_id = ? AND period_month = ?
                """,
                (rs, rowNum) -> new AllowanceRow(
                        rs.getInt("tts_chars_used"),
                        rs.getInt("tts_cache_hit_chars_saved"),
                        rs.getInt("ocr_pages_used")),
                user.getId(), periodMonth
        );
        AllowanceRow allowance = rows.isEmpty() ? new AllowanceRow(0, 0, 0) : rows.getFirst();
        double savedEur = Math.round(allowance.ttsCacheHitCharsSaved() * EUR_PER_CHAR_NEURAL2 * 10000.0) / 10000.0;
        return new QuotaDtos.UsageSummaryResponse(
                limits.tierCode(),
                limits.displayName(),
                periodMonth,
                nextBillingResetDate(),
                allowance.ttsCharsUsed(),
                limits.monthlyTtsChars(),
                allowance.ttsCacheHitCharsSaved(),
                savedEur,
                allowance.ocrPagesUsed(),
                limits.monthlyOcrPages(),
                simulationEnabled
        );
    }

    public QuotaDtos.UsageSummaryResponse simulateTier(String jwtSubject, String targetTier) {
        if (!simulationEnabled) {
            throw new ResponseStatusException(
                    HttpStatus.FORBIDDEN,
                    "Subscription tier simulation is disabled in this environment"
            );
        }
        if (targetTier == null || targetTier.isBlank()) {
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "tier must be FREE or STUDENT_PRO");
        }
        String normalized = targetTier.trim().toUpperCase(Locale.ROOT);
        if (!normalized.equals("FREE") && !normalized.equals("STUDENT_PRO")) {
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "Unsupported tier; expected FREE or STUDENT_PRO");
        }
        UserAccount user = authenticatedUsers.getOrCreate(jwtSubject);
        user.setTier(normalized);
        userAccounts.save(user);
        return getUsageSummary(jwtSubject);
    }

    public void clearAnonymousBuckets() {
        anonBuckets.clear();
    }

    public static String sha256Hex(String raw) {
        try {
            MessageDigest digest = MessageDigest.getInstance("SHA-256");
            byte[] bytes = digest.digest(raw.getBytes(StandardCharsets.UTF_8));
            StringBuilder sb = new StringBuilder(bytes.length * 2);
            for (byte b : bytes) {
                sb.append(String.format(Locale.ROOT, "%02x", b));
            }
            return sb.toString();
        } catch (NoSuchAlgorithmException ex) {
            throw new IllegalStateException("SHA-256 unavailable", ex);
        }
    }

    public static String sha256Hex(byte[] raw) {
        try {
            MessageDigest digest = MessageDigest.getInstance("SHA-256");
            byte[] bytes = digest.digest(raw);
            StringBuilder sb = new StringBuilder(bytes.length * 2);
            for (byte b : bytes) {
                sb.append(String.format(Locale.ROOT, "%02x", b));
            }
            return sb.toString();
        } catch (NoSuchAlgorithmException ex) {
            throw new IllegalStateException("SHA-256 unavailable", ex);
        }
    }

    private void reserveAnonymousOrThrow(String scopeKey, ResourceType resourceType, int units) {
        long now = Instant.now().getEpochSecond();
        if (anonBuckets.size() >= MAX_ANON_BUCKETS) {
            anonBuckets.entrySet().removeIf(e -> now - e.getValue().windowStartEpochSec >= ANON_WINDOW_SECONDS);
            if (anonBuckets.size() >= MAX_ANON_BUCKETS) {
                anonBuckets.clear();
            }
        }
        int limit = (resourceType == ResourceType.TTS_CHARS) ? anonTtsCharsPerHour : anonOcrPagesPerHour;
        String bucketKey = resourceType.name() + ":" + scopeKey;
        final boolean[] exceeded = { false };
        anonBuckets.compute(bucketKey, (k, existing) -> {
            int current = (existing == null || now - existing.windowStartEpochSec >= ANON_WINDOW_SECONDS)
                    ? 0
                    : existing.used;
            long start = (existing == null || now - existing.windowStartEpochSec >= ANON_WINDOW_SECONDS)
                    ? now
                    : existing.windowStartEpochSec;
            if (current + units > limit) {
                exceeded[0] = true;
                return new AnonWindow(start, current);
            }
            return new AnonWindow(start, current + units);
        });
        if (exceeded[0]) {
            String fallback = (resourceType == ResourceType.TTS_CHARS) ? "LOCAL_TTS" : "LOCAL_OCR";
            throw new QuotaExceededException(
                    HttpStatus.TOO_MANY_REQUESTS,
                    "RATE_LIMIT_EXCEEDED",
                    fallback,
                    "Anonymous hourly limit exceeded (" + limit + "). Sign in or continue with local offline mode."
            );
        }
    }

    private void rollbackAnonymous(String scopeKey, ResourceType resourceType, int units) {
        String bucketKey = resourceType.name() + ":" + scopeKey;
        anonBuckets.computeIfPresent(bucketKey, (k, existing) ->
                new AnonWindow(existing.windowStartEpochSec, Math.max(0, existing.used - units)));
    }

    private TierLimits loadUserTierLimits(UUID userId) {
        List<TierLimits> rows = jdbc.query(
                """
                SELECT st.tier_code, st.display_name, st.monthly_tts_chars, st.monthly_ocr_pages
                FROM app_users u
                JOIN subscription_tiers st ON st.tier_code = u.tier
                WHERE u.id = ?
                """,
                (rs, rowNum) -> new TierLimits(
                        rs.getString("tier_code"),
                        rs.getString("display_name"),
                        rs.getInt("monthly_tts_chars"),
                        rs.getInt("monthly_ocr_pages")),
                userId
        );
        if (!rows.isEmpty()) {
            return rows.getFirst();
        }
        return new TierLimits("FREE", "Free", 10_000, 10);
    }

    private static String normalizeIdempotencyKey(String rawKey) {
        if (rawKey == null || rawKey.isBlank()) {
            return null;
        }
        String trimmed = rawKey.trim();
        if (trimmed.length() > MAX_IDEMPOTENCY_KEY_LENGTH) {
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "Idempotency-Key exceeds 128 characters");
        }
        return trimmed;
    }

    private static String currentPeriodMonth() {
        return YearMonth.now(ZoneOffset.UTC).toString();
    }

    private static String nextBillingResetDate() {
        YearMonth next = YearMonth.now(ZoneOffset.UTC).plusMonths(1);
        return LocalDate.of(next.getYear(), next.getMonth(), 1).toString();
    }

    private record TierLimits(String tierCode, String displayName, int monthlyTtsChars, int monthlyOcrPages) { }
    private record AllowanceRow(int ttsCharsUsed, int ttsCacheHitCharsSaved, int ocrPagesUsed) { }
    private record StoredIdempotency(String requestHash, String responseBody, Instant expiresAt) { }
    private record AnonWindow(long windowStartEpochSec, int used) { }
}
