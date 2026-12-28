package com.example.dyslexiaapp.auth;

import io.swagger.v3.oas.annotations.Operation;
import io.swagger.v3.oas.annotations.tags.Tag;
import jakarta.servlet.http.HttpServletRequest;
import org.springframework.http.HttpStatus;
import org.springframework.lang.Nullable;
import org.springframework.security.crypto.bcrypt.BCryptPasswordEncoder;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.ResponseStatus;
import org.springframework.web.bind.annotation.RestController;
import org.springframework.web.server.ResponseStatusException;

import java.time.Instant;
import java.util.Locale;
import java.util.UUID;
import java.util.regex.Pattern;

@RestController
@RequestMapping("/api/v1/auth")
@Tag(name = "Authentication", description = "Local account registration, sign-in, and rotating refresh tokens")
public class AuthController {
    private static final Pattern EMAIL_PATTERN = Pattern.compile("^[^\\s@]+@[^\\s@]+\\.[^\\s@]+$");
    private static final int MIN_PASSWORD_LEN = 8;
    private static final int MAX_PASSWORD_LEN = 128;

    private final UserAccountRepository users;
    private final LocalJwtService jwtService;
    private final RefreshTokenService refreshTokens;
    private final DeviceService deviceService;
    private final AuthRateLimiter rateLimiter;
    private final BCryptPasswordEncoder passwordEncoder = new BCryptPasswordEncoder(12);

    public AuthController(
            UserAccountRepository users,
            LocalJwtService jwtService,
            RefreshTokenService refreshTokens,
            DeviceService deviceService,
            AuthRateLimiter rateLimiter) {
        this.users = users;
        this.jwtService = jwtService;
        this.refreshTokens = refreshTokens;
        this.deviceService = deviceService;
        this.rateLimiter = rateLimiter;
    }

    public record RegisterRequest(
            String name,
            String email,
            String password,
            @Nullable String deviceName,
            @Nullable String platform) { }

    public record LoginRequest(
            String email,
            String password,
            @Nullable String deviceName,
            @Nullable String platform) { }

    public record RefreshRequest(String refreshToken) { }

    public record UserSummary(String id, String email, String name, String tier) { }

    public record AuthResponse(
            String id,
            String accessToken,
            String token,
            String tokenType,
            long expiresIn,
            String refreshToken,
            long refreshExpiresIn,
            @Nullable String deviceId,
            UserSummary user) { }

    @PostMapping("/register")
    @ResponseStatus(HttpStatus.CREATED)
    @Transactional
    @Operation(summary = "Register a new account and return a short-lived 15m Bearer JWT + rotating refresh token")
    public AuthResponse register(@RequestBody RegisterRequest request, HttpServletRequest httpRequest) {
        rateLimiter.checkOrThrow("auth-register", resolveClientIp(httpRequest), 20);
        if (request == null || request.email() == null || request.password() == null) {
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "Name, email, and password are required");
        }

        String normalizedEmail = request.email().trim().toLowerCase(Locale.ROOT);
        if (normalizedEmail.length() > 255 || !EMAIL_PATTERN.matcher(normalizedEmail).matches()) {
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "A valid email address is required");
        }
        String password = request.password();
        if (password.length() < MIN_PASSWORD_LEN || password.length() > MAX_PASSWORD_LEN) {
            throw new ResponseStatusException(
                    HttpStatus.BAD_REQUEST,
                    "Password must be between 8 and 128 characters"
            );
        }
        String displayName = request.name() == null || request.name().isBlank()
                ? normalizedEmail.substring(0, normalizedEmail.indexOf('@'))
                : request.name().trim();
        if (displayName.length() > 120) {
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "Name must not exceed 120 characters");
        }

        if (users.findByEmailIgnoreCase(normalizedEmail).isPresent()) {
            throw new ResponseStatusException(HttpStatus.CONFLICT, "An account with this email already exists");
        }

        UUID userId = UUID.randomUUID();
        String subject = "local:" + userId;
        String hash = passwordEncoder.encode(password);
        UserAccount saved = users.save(new UserAccount(
                userId,
                subject,
                normalizedEmail,
                displayName,
                hash,
                Instant.now()
        ));

        UUID deviceId = registerOptionalDevice(saved, request.deviceName(), request.platform());
        return issueSessionResponse(saved, deviceId);
    }

    @PostMapping("/login")
    @Transactional
    @Operation(summary = "Sign in with email and password to receive a 15m Bearer JWT + rotating refresh token")
    public AuthResponse login(@RequestBody LoginRequest request, HttpServletRequest httpRequest) {
        rateLimiter.checkOrThrow("auth-login", resolveClientIp(httpRequest), 20);
        if (request == null || request.email() == null || request.password() == null
                || request.password().length() > MAX_PASSWORD_LEN) {
            throw new ResponseStatusException(HttpStatus.UNAUTHORIZED, "Invalid email or password");
        }

        String normalizedEmail = request.email().trim().toLowerCase(Locale.ROOT);
        UserAccount user = users.findByEmailIgnoreCase(normalizedEmail)
                .orElseThrow(() -> new ResponseStatusException(HttpStatus.UNAUTHORIZED, "Invalid email or password"));
        if (user.getPasswordHash() == null || !passwordEncoder.matches(request.password(), user.getPasswordHash())) {
            throw new ResponseStatusException(HttpStatus.UNAUTHORIZED, "Invalid email or password");
        }

        UUID deviceId = registerOptionalDevice(user, request.deviceName(), request.platform());
        return issueSessionResponse(user, deviceId);
    }

    @PostMapping("/refresh")
    @Operation(summary = "Rotate a refresh token and issue a fresh 15m Bearer JWT")
    public AuthResponse refresh(@RequestBody RefreshRequest request, HttpServletRequest httpRequest) {
        rateLimiter.checkOrThrow("auth-refresh", resolveClientIp(httpRequest), 30);
        if (request == null || request.refreshToken() == null || request.refreshToken().isBlank()) {
            throw new ResponseStatusException(HttpStatus.UNAUTHORIZED, "refreshToken is required");
        }
        RefreshTokenService.RotatedSession rotated = refreshTokens.rotate(request.refreshToken());
        return toAuthResponse(rotated.user(), rotated.accessToken(), rotated.refreshToken(), rotated.deviceId());
    }

    @PostMapping("/logout")
    @ResponseStatus(HttpStatus.NO_CONTENT)
    @Operation(summary = "Revoke the active refresh token family on sign-out")
    public void logout(@RequestBody(required = false) RefreshRequest request) {
        if (request != null && request.refreshToken() != null) {
            refreshTokens.revokeByRawToken(request.refreshToken());
        }
    }

    private @Nullable UUID registerOptionalDevice(
            UserAccount user, @Nullable String deviceName, @Nullable String platform) {
        if (deviceName == null || deviceName.isBlank()) {
            return null;
        }
        String safeName = deviceName.trim();
        if (safeName.length() > 100) {
            safeName = safeName.substring(0, 100);
        }
        String safePlatform = (platform == null || platform.isBlank()) ? "Web Browser" : platform.trim();
        if (safePlatform.length() > 40) {
            safePlatform = safePlatform.substring(0, 40);
        }
        return deviceService.register(
                user.getSubject(),
                new DeviceResponses.RegisterDeviceRequest(safeName, safePlatform)
        ).id();
    }

    private AuthResponse issueSessionResponse(UserAccount user, @Nullable UUID deviceId) {
        String jwt = jwtService.issueAccessToken(user, deviceId);
        RefreshTokenService.IssuedRefresh refresh = refreshTokens.issueInitial(user.getId(), deviceId);
        return toAuthResponse(user, jwt, refresh.rawToken(), deviceId);
    }

    private AuthResponse toAuthResponse(
            UserAccount user, String jwt, String refreshToken, @Nullable UUID deviceId) {
        String name = user.getDisplayName() != null ? user.getDisplayName() : user.getSubject();
        UserSummary summary = new UserSummary(user.getId().toString(), user.getEmail(), name, user.getTier());
        return new AuthResponse(
                user.getId().toString(),
                jwt,
                jwt,
                "Bearer",
                LocalJwtService.ACCESS_TOKEN_TTL_SECONDS,
                refreshToken,
                RefreshTokenService.REFRESH_TOKEN_TTL_SECONDS,
                deviceId != null ? deviceId.toString() : null,
                summary
        );
    }

    static String resolveClientIp(HttpServletRequest request) {
        if (request == null) {
            return "unknown";
        }
        String remote = request.getRemoteAddr();
        return (remote == null || remote.isBlank()) ? "unknown" : remote;
    }
}
