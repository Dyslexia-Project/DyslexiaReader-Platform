package com.example.dyslexiaapp.auth;

import com.nimbusds.jose.jwk.source.ImmutableSecret;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.lang.Nullable;
import org.springframework.security.oauth2.core.DelegatingOAuth2TokenValidator;
import org.springframework.security.oauth2.core.OAuth2Error;
import org.springframework.security.oauth2.core.OAuth2TokenValidatorResult;
import org.springframework.security.oauth2.jose.jws.MacAlgorithm;
import org.springframework.security.oauth2.jwt.JwsHeader;
import org.springframework.security.oauth2.jwt.Jwt;
import org.springframework.security.oauth2.jwt.JwtClaimsSet;
import org.springframework.security.oauth2.jwt.JwtDecoder;
import org.springframework.security.oauth2.jwt.JwtEncoder;
import org.springframework.security.oauth2.jwt.JwtEncoderParameters;
import org.springframework.security.oauth2.jwt.JwtValidators;
import org.springframework.security.oauth2.jwt.NimbusJwtDecoder;
import org.springframework.security.oauth2.jwt.NimbusJwtEncoder;
import org.springframework.stereotype.Service;
import org.springframework.util.StringUtils;

import javax.crypto.SecretKey;
import javax.crypto.spec.SecretKeySpec;
import java.nio.charset.StandardCharsets;
import java.security.SecureRandom;
import java.time.Instant;
import java.util.List;
import java.util.UUID;

@Service
public class LocalJwtService {
    public static final String LOCAL_ISSUER = "dyslexia-platform-local";
    public static final String LOCAL_AUDIENCE = "dyslexia-reader";
    public static final long ACCESS_TOKEN_TTL_SECONDS = 900L; // 15 minutes

    private final SecretKey secretKey;
    private final JwtEncoder jwtEncoder;
    private final JwtDecoder jwtDecoder;

    public LocalJwtService(String configuredSecret, String externalIssuerUri, boolean demoMode) {
        this(configuredSecret, externalIssuerUri, demoMode, null);
    }

    @Autowired
    public LocalJwtService(
            @Value("${app.security.jwt-secret:}") String configuredSecret,
            @Value("${JWT_ISSUER_URI:}") String externalIssuerUri,
            @Value("${app.security.demo-mode:false}") boolean demoMode,
            @Nullable RevokedDeviceRepository revokedDevices) {
        byte[] keyBytes;
        if (StringUtils.hasText(configuredSecret)) {
            keyBytes = configuredSecret.getBytes(StandardCharsets.UTF_8);
            if (keyBytes.length < 32) {
                throw new IllegalStateException("APP_JWT_SECRET must be at least 32 UTF-8 bytes long");
            }
        } else if (StringUtils.hasText(externalIssuerUri) || demoMode) {
            // Ephemeral in-memory 256-bit key for demo/test or unused local issuer — never a static secret.
            keyBytes = new byte[32];
            new SecureRandom().nextBytes(keyBytes);
        } else {
            throw new IllegalStateException(
                    "Set JWT_ISSUER_URI, configure APP_JWT_SECRET (>= 32 bytes), or explicitly enable DEMO_MODE=true");
        }

        this.secretKey = new SecretKeySpec(keyBytes, "HmacSHA256");
        this.jwtEncoder = new NimbusJwtEncoder(new ImmutableSecret<>(this.secretKey));
        NimbusJwtDecoder decoder = NimbusJwtDecoder.withSecretKey(this.secretKey)
                .macAlgorithm(MacAlgorithm.HS256)
                .build();
        decoder.setJwtValidator(new DelegatingOAuth2TokenValidator<>(
                JwtValidators.createDefaultWithIssuer(LOCAL_ISSUER),
                (Jwt token) -> token.getAudience() != null && token.getAudience().contains(LOCAL_AUDIENCE)
                        ? OAuth2TokenValidatorResult.success()
                        : OAuth2TokenValidatorResult.failure(
                                new OAuth2Error("invalid_token", "Token audience is not accepted", null)),
                (Jwt token) -> validateDeviceNotRevoked(token, revokedDevices)));
        this.jwtDecoder = decoder;
    }

    private static OAuth2TokenValidatorResult validateDeviceNotRevoked(
            Jwt token, @Nullable RevokedDeviceRepository revokedDevices) {
        if (revokedDevices == null) {
            return OAuth2TokenValidatorResult.success();
        }
        String did = token.getClaimAsString("did");
        if (!StringUtils.hasText(did)) {
            return OAuth2TokenValidatorResult.success();
        }
        try {
            UUID deviceId = UUID.fromString(did);
            if (revokedDevices.existsById(deviceId)) {
                return OAuth2TokenValidatorResult.failure(
                        new OAuth2Error("invalid_token", "Device session has been revoked", null));
            }
            return OAuth2TokenValidatorResult.success();
        } catch (IllegalArgumentException ex) {
            return OAuth2TokenValidatorResult.failure(
                    new OAuth2Error("invalid_token", "Malformed device claim", null));
        }
    }

    public JwtDecoder jwtDecoder() {
        return jwtDecoder;
    }

    public String issueAccessToken(UserAccount user) {
        return issueAccessToken(user, null);
    }

    public String issueAccessToken(UserAccount user, @Nullable UUID deviceId) {
        Instant now = Instant.now();
        JwtClaimsSet.Builder claims = JwtClaimsSet.builder()
                .issuer(LOCAL_ISSUER)
                .subject(user.getSubject())
                .audience(List.of(LOCAL_AUDIENCE))
                .issuedAt(now)
                .expiresAt(now.plusSeconds(ACCESS_TOKEN_TTL_SECONDS))
                .claim("tier", user.getTier());
        if (user.getEmail() != null) {
            claims.claim("email", user.getEmail());
        }
        if (user.getDisplayName() != null) {
            claims.claim("name", user.getDisplayName());
        }
        if (deviceId != null) {
            claims.claim("did", deviceId.toString());
        }
        JwsHeader header = JwsHeader.with(MacAlgorithm.HS256).build();
        return jwtEncoder.encode(JwtEncoderParameters.from(header, claims.build())).getTokenValue();
    }
}
