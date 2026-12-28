package com.example.dyslexiaapp.auth;

import org.springframework.http.HttpStatus;
import org.springframework.lang.Nullable;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.server.ResponseStatusException;

import java.security.SecureRandom;
import java.time.Instant;
import java.util.Base64;
import java.util.UUID;

@Service
public class RefreshTokenService {
    public static final long REFRESH_TOKEN_TTL_SECONDS = 2_592_000L; // 30 days

    private final RefreshTokenRepository refreshTokens;
    private final RevokedDeviceRepository revokedDevices;
    private final DeviceRepository devices;
    private final UserAccountRepository users;
    private final LocalJwtService jwtService;
    private final RefreshTokenRevocationHelper revocationHelper;
    private final SecureRandom secureRandom = new SecureRandom();

    public RefreshTokenService(
            RefreshTokenRepository refreshTokens,
            RevokedDeviceRepository revokedDevices,
            DeviceRepository devices,
            UserAccountRepository users,
            LocalJwtService jwtService,
            RefreshTokenRevocationHelper revocationHelper) {
        this.refreshTokens = refreshTokens;
        this.revokedDevices = revokedDevices;
        this.devices = devices;
        this.users = users;
        this.jwtService = jwtService;
        this.revocationHelper = revocationHelper;
    }

    public record IssuedRefresh(String rawToken, UUID familyId, Instant expiresAt) { }

    public record RotatedSession(
            UserAccount user,
            @Nullable UUID deviceId,
            String accessToken,
            String refreshToken) { }

    @Transactional
    public IssuedRefresh issueInitial(UUID userId, @Nullable UUID deviceId) {
        return createToken(userId, deviceId, UUID.randomUUID());
    }

    @Transactional
    public RotatedSession rotate(String rawRefreshToken) {
        if (rawRefreshToken == null || rawRefreshToken.isBlank() || rawRefreshToken.length() > 256) {
            throw new ResponseStatusException(HttpStatus.UNAUTHORIZED, "Invalid refresh token");
        }
        String hash = PkceOAuthController.sha256Hex(rawRefreshToken.trim());
        RefreshToken stored = refreshTokens.findByTokenHash(hash)
                .orElseThrow(() -> new ResponseStatusException(HttpStatus.UNAUTHORIZED, "Invalid or expired refresh token"));

        Instant now = Instant.now();
        if (stored.getConsumedAt() != null) {
            // Token reuse detected: revoke the entire family + bound device in an independent tx
            revocationHelper.revokeCompromisedFamily(stored.getFamilyId(), stored.getDeviceId(), stored.getUserId());
            throw new ResponseStatusException(HttpStatus.UNAUTHORIZED, "Refresh token reuse detected; session revoked");
        }
        if (stored.getRevokedAt() != null || !stored.getExpiresAt().isAfter(now)) {
            throw new ResponseStatusException(HttpStatus.UNAUTHORIZED, "Refresh token has been revoked or expired");
        }
        if (stored.getDeviceId() != null && revokedDevices.existsById(stored.getDeviceId())) {
            throw new ResponseStatusException(HttpStatus.UNAUTHORIZED, "Device session has been revoked");
        }

        int updated = refreshTokens.markConsumedIfUnused(stored.getId(), now);
        if (updated != 1) {
            revocationHelper.revokeCompromisedFamily(stored.getFamilyId(), stored.getDeviceId(), stored.getUserId());
            throw new ResponseStatusException(HttpStatus.UNAUTHORIZED, "Refresh token reuse detected; session revoked");
        }

        if (stored.getDeviceId() != null) {
            devices.findById(stored.getDeviceId()).ifPresent(device -> {
                device.setLastSeenAt(now);
                devices.save(device);
            });
        }

        UserAccount user = users.findById(stored.getUserId())
                .orElseThrow(() -> new ResponseStatusException(HttpStatus.UNAUTHORIZED, "User account not found"));

        IssuedRefresh nextRefresh = createToken(user.getId(), stored.getDeviceId(), stored.getFamilyId());
        String nextAccessJwt = jwtService.issueAccessToken(user, stored.getDeviceId());
        return new RotatedSession(user, stored.getDeviceId(), nextAccessJwt, nextRefresh.rawToken());
    }

    @Transactional
    public void revokeByRawToken(@Nullable String rawRefreshToken) {
        if (rawRefreshToken == null || rawRefreshToken.isBlank() || rawRefreshToken.length() > 256) {
            return;
        }
        String hash = PkceOAuthController.sha256Hex(rawRefreshToken.trim());
        refreshTokens.findByTokenHash(hash).ifPresent(stored ->
                refreshTokens.revokeFamily(stored.getFamilyId(), Instant.now()));
    }

    private IssuedRefresh createToken(UUID userId, @Nullable UUID deviceId, UUID familyId) {
        byte[] bytes = new byte[32];
        secureRandom.nextBytes(bytes);
        String raw = "rt_" + Base64.getUrlEncoder().withoutPadding().encodeToString(bytes);
        Instant now = Instant.now();
        Instant expiresAt = now.plusSeconds(REFRESH_TOKEN_TTL_SECONDS);
        refreshTokens.save(new RefreshToken(
                UUID.randomUUID(),
                PkceOAuthController.sha256Hex(raw),
                familyId,
                userId,
                deviceId,
                expiresAt,
                now
        ));
        return new IssuedRefresh(raw, familyId, expiresAt);
    }
}
