package com.example.dyslexiaapp.auth;

import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Component;
import org.springframework.web.server.ResponseStatusException;

import java.time.Instant;
import java.util.Map;
import java.util.concurrent.ConcurrentHashMap;

@Component
public class AuthRateLimiter {
    private static final int MAX_ENTRIES = 10_000;
    private static final long WINDOW_SECONDS = 60L;

    private final ConcurrentHashMap<String, CounterWindow> buckets = new ConcurrentHashMap<>();

    public void checkOrThrow(String bucketPrefix, String clientIp, int maxRequestsPerMinute) {
        String safeIp = (clientIp == null || clientIp.isBlank()) ? "unknown" : clientIp.trim();
        long now = Instant.now().getEpochSecond();
        if (buckets.size() >= MAX_ENTRIES) {
            buckets.entrySet().removeIf(entry -> now - entry.getValue().windowStartEpochSec >= WINDOW_SECONDS);
            if (buckets.size() >= MAX_ENTRIES) {
                buckets.clear();
            }
        }
        String key = bucketPrefix + ":" + safeIp;
        CounterWindow updated = buckets.compute(key, (k, existing) -> {
            if (existing == null || now - existing.windowStartEpochSec >= WINDOW_SECONDS) {
                return new CounterWindow(now, 1);
            }
            return new CounterWindow(existing.windowStartEpochSec, existing.count + 1);
        });
        if (updated.count > maxRequestsPerMinute) {
            throw new ResponseStatusException(
                    HttpStatus.TOO_MANY_REQUESTS,
                    "Too many authentication requests; please try again shortly"
            );
        }
    }

    public void clear() {
        buckets.clear();
    }

    private record CounterWindow(long windowStartEpochSec, int count) { }
}
