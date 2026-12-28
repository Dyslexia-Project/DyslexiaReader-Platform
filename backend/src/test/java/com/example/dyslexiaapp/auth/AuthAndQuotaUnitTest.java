package com.example.dyslexiaapp.auth;

import com.example.dyslexiaapp.quota.QuotaEnforcementService;
import com.example.dyslexiaapp.quota.QuotaExceededException;
import org.junit.jupiter.api.Test;
import org.springframework.http.HttpStatus;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.security.oauth2.jwt.Jwt;
import org.springframework.transaction.PlatformTransactionManager;
import org.springframework.web.server.ResponseStatusException;

import java.time.Instant;
import java.util.UUID;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.when;

class AuthAndQuotaUnitTest {

    @Test
    void localJwtServiceRejectsShortOrMissingSecretWhenNotInDemoMode() {
        assertThatThrownBy(() -> new LocalJwtService("", "", false))
                .isInstanceOf(IllegalStateException.class)
                .hasMessageContaining("APP_JWT_SECRET");

        assertThatThrownBy(() -> new LocalJwtService("too-short-secret", "", false))
                .isInstanceOf(IllegalStateException.class)
                .hasMessageContaining("at least 32");
    }

    @Test
    void localJwtServiceIssuesAndDecodesValidTokenInDemoMode() {
        LocalJwtService jwtService = new LocalJwtService("", "", true);
        UserAccount user = new UserAccount(
                UUID.randomUUID(),
                "local:user-123",
                "student@example.com",
                "Student",
                "hash",
                Instant.now()
        );
        String token = jwtService.issueAccessToken(user);
        Jwt decoded = jwtService.jwtDecoder().decode(token);

        assertThat(decoded.getSubject()).isEqualTo("local:user-123");
        assertThat(decoded.getAudience()).contains(LocalJwtService.LOCAL_AUDIENCE);
        assertThat(decoded.getClaimAsString("email")).isEqualTo("student@example.com");
        assertThat(LocalJwtService.ACCESS_TOKEN_TTL_SECONDS).isEqualTo(900L);
    }

    @Test
    void localJwtServiceRejectsTokenWhenBoundDeviceIsRevoked() {
        RevokedDeviceRepository revokedRepo = mock(RevokedDeviceRepository.class);
        UUID deviceId = UUID.randomUUID();
        when(revokedRepo.existsById(deviceId)).thenReturn(false, true);

        LocalJwtService jwtService = new LocalJwtService("", "", true, revokedRepo);
        UserAccount user = new UserAccount(
                UUID.randomUUID(),
                "local:user-456",
                "revoked@example.com",
                "Student",
                "hash",
                Instant.now()
        );
        String token = jwtService.issueAccessToken(user, deviceId);

        Jwt valid = jwtService.jwtDecoder().decode(token);
        assertThat(valid.getClaimAsString("did")).isEqualTo(deviceId.toString());

        assertThatThrownBy(() -> jwtService.jwtDecoder().decode(token))
                .hasMessageContaining("revoked");
    }

    @Test
    void pkceRedirectUriValidationAllowsOnlyLoopbackOrCustomScheme() {
        PkceOAuthController.validateRedirectUri("");
        PkceOAuthController.validateRedirectUri("http://127.0.0.1:49152/callback");
        PkceOAuthController.validateRedirectUri("http://localhost:5173/callback");
        PkceOAuthController.validateRedirectUri("http://[::1]:49152/callback");
        PkceOAuthController.validateRedirectUri("dyslexiareader://auth/callback");

        assertThatThrownBy(() -> PkceOAuthController.validateRedirectUri("https://evil.example.com/steal"))
                .isInstanceOf(ResponseStatusException.class);
        assertThatThrownBy(() -> PkceOAuthController.validateRedirectUri("javascript:alert(1)"))
                .isInstanceOf(ResponseStatusException.class);
        assertThatThrownBy(() -> PkceOAuthController.validateRedirectUri("http://127.0.0.1:8080/cb#frag"))
                .isInstanceOf(ResponseStatusException.class);
    }

    @Test
    void anonymousRateLimitEnforcesBudgetAndSupportsRollback() {
        QuotaEnforcementService service = new QuotaEnforcementService(
                mock(JdbcTemplate.class),
                mock(PlatformTransactionManager.class),
                mock(AuthenticatedUserService.class),
                mock(UserAccountRepository.class),
                true,
                100,
                2
        );
        QuotaEnforcementService.CallerScope anon = service.resolveCaller(null, "203.0.113.10");

        QuotaEnforcementService.Reservation r1 =
                service.reserveOrThrow(anon, QuotaEnforcementService.ResourceType.TTS_CHARS, 70);
        assertThatThrownBy(() -> service.reserveOrThrow(anon, QuotaEnforcementService.ResourceType.TTS_CHARS, 50))
                .isInstanceOf(QuotaExceededException.class)
                .satisfies(ex -> {
                    QuotaExceededException qe = (QuotaExceededException) ex;
                    assertThat(qe.getStatus()).isEqualTo(HttpStatus.TOO_MANY_REQUESTS);
                    assertThat(qe.getFallbackRecommendation()).isEqualTo("LOCAL_TTS");
                });

        service.rollbackReservation(r1);
        QuotaEnforcementService.Reservation r2 =
                service.reserveOrThrow(anon, QuotaEnforcementService.ResourceType.TTS_CHARS, 90);
        assertThat(r2.active()).isTrue();
    }
}
