package com.example.dyslexiaapp.auth;

import io.swagger.v3.oas.annotations.Operation;
import io.swagger.v3.oas.annotations.security.SecurityRequirement;
import io.swagger.v3.oas.annotations.tags.Tag;
import jakarta.servlet.http.HttpServletRequest;
import org.springframework.http.HttpStatus;
import org.springframework.lang.Nullable;
import org.springframework.security.oauth2.server.resource.authentication.JwtAuthenticationToken;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;
import org.springframework.web.server.ResponseStatusException;

import java.net.URI;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.security.SecureRandom;
import java.time.Instant;
import java.util.Base64;
import java.util.Locale;
import java.util.UUID;
import java.util.regex.Pattern;

@RestController
@RequestMapping("/api/v1/oauth")
@Tag(name = "OAuth 2.0 PKCE", description = "Desktop loopback OAuth 2.0 Authorization Code + S256 PKCE and refresh token exchange")
public class PkceOAuthController {
    private static final long CODE_TTL_SECONDS = 120L;
    private static final Pattern PKCE_TOKEN_PATTERN = Pattern.compile("^[A-Za-z0-9._~-]{43,128}$");

    private final OAuthAuthorizationCodeRepository codes;
    private final AuthenticatedUserService authenticatedUsers;
    private final UserAccountRepository users;
    private final DeviceService deviceService;
    private final LocalJwtService jwtService;
    private final RefreshTokenService refreshTokens;
    private final AuthRateLimiter rateLimiter;
    private final SecureRandom secureRandom = new SecureRandom();

    public PkceOAuthController(
            OAuthAuthorizationCodeRepository codes,
            AuthenticatedUserService authenticatedUsers,
            UserAccountRepository users,
            DeviceService deviceService,
            LocalJwtService jwtService,
            RefreshTokenService refreshTokens,
            AuthRateLimiter rateLimiter) {
        this.codes = codes;
        this.authenticatedUsers = authenticatedUsers;
        this.users = users;
        this.deviceService = deviceService;
        this.jwtService = jwtService;
        this.refreshTokens = refreshTokens;
        this.rateLimiter = rateLimiter;
    }

    public record AuthorizeRequest(
            String clientId,
            String redirectUri,
            String codeChallenge,
            String codeChallengeMethod,
            String state,
            String deviceName,
            String platform) { }

    public record AuthorizeResponse(String code, String state, long expiresIn) { }

    public record TokenRequest(
            String code,
            String codeVerifier,
            String clientId,
            String redirectUri,
            String deviceName,
            String platform,
            @Nullable String grantType,
            @Nullable String refreshToken) { }

    public record TokenResponse(
            String accessToken,
            String tokenType,
            long expiresIn,
            String refreshToken,
            long refreshExpiresIn,
            AuthController.UserSummary user,
            @Nullable String deviceId) { }

    @PostMapping("/authorize")
    @Transactional
    @SecurityRequirement(name = "bearerAuth")
    @Operation(summary = "Issue a single-use S256 PKCE authorization code for the signed-in user")
    public AuthorizeResponse authorize(
            @RequestBody AuthorizeRequest request,
            JwtAuthenticationToken authentication) {
        if (request == null || request.clientId() == null || request.clientId().isBlank()
                || request.clientId().length() > 120) {
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "clientId is required");
        }
        if (!"S256".equals(request.codeChallengeMethod())) {
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "Only S256 PKCE codeChallengeMethod is allowed");
        }
        if (request.codeChallenge() == null || !PKCE_TOKEN_PATTERN.matcher(request.codeChallenge()).matches()) {
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "Invalid S256 codeChallenge");
        }

        String redirectUri = request.redirectUri() == null ? "" : request.redirectUri().trim();
        validateRedirectUri(redirectUri);

        UserAccount user = authenticatedUsers.getOrCreate(authentication.getToken().getSubject());
        byte[] rawBytes = new byte[32];
        secureRandom.nextBytes(rawBytes);
        String rawCode = Base64.getUrlEncoder().withoutPadding().encodeToString(rawBytes);
        Instant now = Instant.now();

        OAuthAuthorizationCode entity = new OAuthAuthorizationCode(
                UUID.randomUUID(),
                sha256Hex(rawCode),
                user.getId(),
                request.clientId().trim(),
                redirectUri,
                request.codeChallenge(),
                "S256",
                sanitizeOptional(request.deviceName(), 100),
                sanitizeOptional(request.platform(), 40),
                now.plusSeconds(CODE_TTL_SECONDS),
                now
        );
        codes.save(entity);

        return new AuthorizeResponse(rawCode, request.state() == null ? "" : request.state(), CODE_TTL_SECONDS);
    }

    @PostMapping("/token")
    @Transactional
    @Operation(summary = "Exchange a single-use PKCE authorization code or rotating refresh token for a 15m Bearer JWT")
    public TokenResponse exchangeToken(
            @RequestBody TokenRequest request,
            HttpServletRequest httpRequest) {
        rateLimiter.checkOrThrow("oauth-token", AuthController.resolveClientIp(httpRequest), 30);
        if (request == null) {
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "Invalid PKCE token request");
        }

        boolean isRefreshGrant = "refresh_token".equals(request.grantType())
                || ((request.code() == null || request.code().isBlank())
                    && request.refreshToken() != null && !request.refreshToken().isBlank());
        if (isRefreshGrant) {
            RefreshTokenService.RotatedSession rotated = refreshTokens.rotate(request.refreshToken());
            UserAccount user = rotated.user();
            String name = user.getDisplayName() != null ? user.getDisplayName() : user.getSubject();
            return new TokenResponse(
                    rotated.accessToken(),
                    "Bearer",
                    LocalJwtService.ACCESS_TOKEN_TTL_SECONDS,
                    rotated.refreshToken(),
                    RefreshTokenService.REFRESH_TOKEN_TTL_SECONDS,
                    new AuthController.UserSummary(user.getId().toString(), user.getEmail(), name, user.getTier()),
                    rotated.deviceId() != null ? rotated.deviceId().toString() : null
            );
        }

        if (request.code() == null || request.code().isBlank()
                || request.codeVerifier() == null || !PKCE_TOKEN_PATTERN.matcher(request.codeVerifier()).matches()
                || request.clientId() == null || request.clientId().isBlank()) {
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "Invalid PKCE token request");
        }

        String codeHash = sha256Hex(request.code().trim());
        OAuthAuthorizationCode stored = codes.findByCodeHash(codeHash)
                .orElseThrow(() -> new ResponseStatusException(HttpStatus.UNAUTHORIZED, "Invalid or expired authorization code"));

        Instant now = Instant.now();
        if (stored.getConsumedAt() != null || !stored.getExpiresAt().isAfter(now)) {
            throw new ResponseStatusException(HttpStatus.UNAUTHORIZED, "Authorization code has expired or already been used");
        }
        if (!stored.getClientId().equals(request.clientId().trim())) {
            throw new ResponseStatusException(HttpStatus.UNAUTHORIZED, "Client mismatch");
        }
        String providedRedirect = request.redirectUri() == null ? "" : request.redirectUri().trim();
        if (!stored.getRedirectUri().equals(providedRedirect)) {
            throw new ResponseStatusException(HttpStatus.UNAUTHORIZED, "Redirect URI mismatch");
        }

        String computedChallenge = computeS256Challenge(request.codeVerifier());
        if (!MessageDigest.isEqual(
                computedChallenge.getBytes(StandardCharsets.US_ASCII),
                stored.getCodeChallenge().getBytes(StandardCharsets.US_ASCII))) {
            throw new ResponseStatusException(HttpStatus.UNAUTHORIZED, "PKCE code_verifier verification failed");
        }

        int updated = codes.markConsumedIfUnused(stored.getId(), now);
        if (updated != 1) {
            throw new ResponseStatusException(HttpStatus.UNAUTHORIZED, "Authorization code has already been used");
        }

        UserAccount user = users.findById(stored.getUserId())
                .orElseThrow(() -> new ResponseStatusException(HttpStatus.UNAUTHORIZED, "User account not found"));

        String deviceName = sanitizeOptional(request.deviceName(), 100);
        if (deviceName == null) {
            deviceName = stored.getDeviceName() != null ? stored.getDeviceName() : "DyslexiaReader Desktop";
        }
        String platform = sanitizeOptional(request.platform(), 40);
        if (platform == null) {
            platform = stored.getPlatform() != null ? stored.getPlatform() : "Desktop PKCE";
        }
        DeviceResponses.DeviceView device = deviceService.register(
                user.getSubject(),
                new DeviceResponses.RegisterDeviceRequest(deviceName, platform)
        );

        String jwt = jwtService.issueAccessToken(user, device.id());
        RefreshTokenService.IssuedRefresh refresh = refreshTokens.issueInitial(user.getId(), device.id());
        String name = user.getDisplayName() != null ? user.getDisplayName() : user.getSubject();
        return new TokenResponse(
                jwt,
                "Bearer",
                LocalJwtService.ACCESS_TOKEN_TTL_SECONDS,
                refresh.rawToken(),
                RefreshTokenService.REFRESH_TOKEN_TTL_SECONDS,
                new AuthController.UserSummary(user.getId().toString(), user.getEmail(), name, user.getTier()),
                device.id().toString()
        );
    }

    static void validateRedirectUri(String redirectUri) {
        if (redirectUri.isEmpty()) {
            return;
        }
        if (redirectUri.length() > 512) {
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "redirectUri is too long");
        }
        final URI parsed;
        try {
            parsed = URI.create(redirectUri);
        } catch (IllegalArgumentException ex) {
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "Malformed redirectUri");
        }
        if (parsed.getUserInfo() != null || parsed.getFragment() != null) {
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "redirectUri must not include userinfo or fragment");
        }
        String scheme = parsed.getScheme() == null ? "" : parsed.getScheme().toLowerCase(Locale.ROOT);
        if ("dyslexiareader".equals(scheme)) {
            return;
        }
        if ("http".equals(scheme)) {
            String host = parsed.getHost() == null ? "" : parsed.getHost().toLowerCase(Locale.ROOT);
            if ("127.0.0.1".equals(host) || "localhost".equals(host) || "[::1]".equals(host) || "::1".equals(host)) {
                return;
            }
        }
        throw new ResponseStatusException(
                HttpStatus.BAD_REQUEST,
                "redirectUri must be a loopback http://127.0.0.1|localhost|[::1] URL or dyslexiareader:// scheme"
        );
    }

    static String computeS256Challenge(String verifier) {
        try {
            MessageDigest digest = MessageDigest.getInstance("SHA-256");
            byte[] hashed = digest.digest(verifier.getBytes(StandardCharsets.US_ASCII));
            return Base64.getUrlEncoder().withoutPadding().encodeToString(hashed);
        } catch (NoSuchAlgorithmException ex) {
            throw new IllegalStateException("SHA-256 unavailable", ex);
        }
    }

    static String sha256Hex(String value) {
        try {
            MessageDigest digest = MessageDigest.getInstance("SHA-256");
            byte[] bytes = digest.digest(value.getBytes(StandardCharsets.UTF_8));
            StringBuilder sb = new StringBuilder(bytes.length * 2);
            for (byte b : bytes) {
                sb.append(String.format(Locale.ROOT, "%02x", b));
            }
            return sb.toString();
        } catch (NoSuchAlgorithmException ex) {
            throw new IllegalStateException("SHA-256 unavailable", ex);
        }
    }

    private static String sanitizeOptional(String value, int maxLen) {
        if (value == null || value.isBlank()) {
            return null;
        }
        String trimmed = value.trim();
        return trimmed.length() <= maxLen ? trimmed : trimmed.substring(0, maxLen);
    }
}
