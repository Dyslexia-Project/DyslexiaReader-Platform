package com.example.dyslexiaapp.auth;

import io.swagger.v3.oas.annotations.enums.SecuritySchemeType;
import io.swagger.v3.oas.annotations.security.SecurityScheme;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.security.config.annotation.web.builders.HttpSecurity;
import org.springframework.security.config.annotation.web.configurers.AbstractHttpConfigurer;
import org.springframework.security.oauth2.core.DelegatingOAuth2TokenValidator;
import org.springframework.security.oauth2.core.OAuth2Error;
import org.springframework.security.oauth2.core.OAuth2TokenValidatorResult;
import org.springframework.security.oauth2.jwt.Jwt;
import org.springframework.security.oauth2.jwt.JwtDecoders;
import org.springframework.security.oauth2.jwt.JwtValidators;
import org.springframework.security.oauth2.jwt.NimbusJwtDecoder;
import org.springframework.security.web.SecurityFilterChain;
import org.springframework.util.StringUtils;

@Configuration
@SecurityScheme(name = "bearerAuth", type = SecuritySchemeType.HTTP, scheme = "bearer", bearerFormat = "JWT")
public class ApiSecurityConfiguration {
    @Bean
    SecurityFilterChain apiSecurity(HttpSecurity http,
            @Value("${JWT_ISSUER_URI:}") String issuer,
            @Value("${JWT_AUDIENCE:}") String audience,
            @Value("${app.security.demo-mode:false}") boolean demoMode) throws Exception {
        http.csrf(AbstractHttpConfigurer::disable);
        if (StringUtils.hasText(issuer)) {
            if (!StringUtils.hasText(audience))
                throw new IllegalStateException("Set JWT_AUDIENCE when JWT_ISSUER_URI is configured");
            NimbusJwtDecoder decoder = (NimbusJwtDecoder) JwtDecoders.fromIssuerLocation(issuer);
            decoder.setJwtValidator(new DelegatingOAuth2TokenValidator<>(
                    JwtValidators.createDefaultWithIssuer(issuer),
                    (Jwt token) -> token.getAudience().contains(audience)
                            ? OAuth2TokenValidatorResult.success()
                            : OAuth2TokenValidatorResult.failure(new OAuth2Error("invalid_token",
                                    "Token audience is not accepted", null))));
            http.authorizeHttpRequests(auth -> auth
                    .requestMatchers("/api/v1/profiles/presets", "/api/v1/profiles/share/**",
                            "/swagger-ui.html", "/swagger-ui/**", "/v3/api-docs/**").permitAll()
                    .anyRequest().authenticated())
                    .oauth2ResourceServer(oauth -> oauth.jwt(jwt -> jwt.decoder(decoder)));
        } else if (demoMode) {
            http.authorizeHttpRequests(auth -> auth
                    .requestMatchers("/api/v1/profiles/me/**", "/api/v1/devices/**").denyAll()
                    .anyRequest().permitAll());
        } else {
            throw new IllegalStateException("Set JWT_ISSUER_URI or explicitly enable DEMO_MODE=true");
        }
        return http.build();
    }
}
