package com.example.dyslexiaapp;

import org.junit.jupiter.api.Tag;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.test.context.TestConfiguration;
import org.springframework.boot.webmvc.test.autoconfigure.AutoConfigureMockMvc;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Import;
import org.springframework.core.annotation.Order;
import org.springframework.http.HttpHeaders;
import org.springframework.http.MediaType;
import org.springframework.security.config.annotation.web.builders.HttpSecurity;
import org.springframework.security.config.annotation.web.configurers.AbstractHttpConfigurer;
import org.springframework.security.oauth2.jwt.BadJwtException;
import org.springframework.security.web.SecurityFilterChain;
import org.springframework.test.context.DynamicPropertyRegistry;
import org.springframework.test.context.DynamicPropertySource;
import org.springframework.test.web.servlet.MockMvc;
import org.testcontainers.containers.PostgreSQLContainer;
import org.testcontainers.junit.jupiter.Container;
import org.testcontainers.junit.jupiter.Testcontainers;

import static org.assertj.core.api.Assertions.assertThat;
import static org.springframework.security.test.web.servlet.request.SecurityMockMvcRequestPostProcessors.jwt;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.delete;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.put;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

@Tag("postgres-integration")
@Testcontainers
@SpringBootTest(properties = "app.security.demo-mode=true")
@AutoConfigureMockMvc
@Import(ProfileIsolationIntegrationTest.TestSecurity.class)
class ProfileIsolationIntegrationTest {
    private static final String PROFILE_A = """
            {"schemaVersion":1,"fontFamily":"Lexend","fontSizePt":24,"letterSpacingEm":0.02,
             "wordSpacingEm":0.1,"lineHeight":1.6,"lineWidthCh":65,"theme":"warm-cream",
             "aids":{"bionicReading":false,"readingRuler":false,"bimodalHighlighting":true}}
            """;
    private static final String PROFILE_B = PROFILE_A.replace("\"fontSizePt\":24", "\"fontSizePt\":32");

    @Container
    static final PostgreSQLContainer<?> postgres = new PostgreSQLContainer<>("postgres:16-alpine");

    @DynamicPropertySource
    static void database(DynamicPropertyRegistry registry) {
        registry.add("spring.datasource.url", postgres::getJdbcUrl);
        registry.add("spring.datasource.username", postgres::getUsername);
        registry.add("spring.datasource.password", postgres::getPassword);
    }

    @Autowired MockMvc mvc;

    @Test
    void usersCannotReadOrDeleteEachOthersDataAndStaleEtagReturns412() throws Exception {
        mvc.perform(get("/api/v1/profiles/me"))
                .andExpect(status().isUnauthorized());

        String initialA = mvc.perform(get("/api/v1/profiles/me").with(jwt().jwt(j -> j.subject("user-a"))))
                .andExpect(status().isOk()).andReturn().getResponse().getHeader(HttpHeaders.ETAG);
        assertThat(initialA).isNotBlank();
        String createdA = mvc.perform(put("/api/v1/profiles/me").with(jwt().jwt(j -> j.subject("user-a")))
                        .header(HttpHeaders.IF_MATCH, initialA).contentType(MediaType.APPLICATION_JSON).content(PROFILE_A))
                .andExpect(status().isOk()).andExpect(jsonPath("$.fontSizePt").value(24))
                .andReturn().getResponse().getHeader(HttpHeaders.ETAG);
        assertThat(createdA).isNotBlank();

        String initialB = mvc.perform(get("/api/v1/profiles/me").with(jwt().jwt(j -> j.subject("user-b"))))
                .andExpect(status().isOk()).andExpect(jsonPath("$.fontSizePt").value(20))
                .andReturn().getResponse().getHeader(HttpHeaders.ETAG);
        mvc.perform(put("/api/v1/profiles/me").with(jwt().jwt(j -> j.subject("user-b")))
                        .header(HttpHeaders.IF_MATCH, initialB).contentType(MediaType.APPLICATION_JSON).content(PROFILE_B))
                .andExpect(status().isOk()).andExpect(jsonPath("$.fontSizePt").value(32));
        mvc.perform(get("/api/v1/profiles/me").with(jwt().jwt(j -> j.subject("user-a"))))
                .andExpect(status().isOk()).andExpect(jsonPath("$.fontSizePt").value(24));

        String currentA = mvc.perform(put("/api/v1/profiles/me").with(jwt().jwt(j -> j.subject("user-a")))
                        .header(HttpHeaders.IF_MATCH, createdA).contentType(MediaType.APPLICATION_JSON).content(PROFILE_B))
                .andExpect(status().isOk()).andReturn().getResponse().getHeader(HttpHeaders.ETAG);
        assertThat(currentA).isNotEqualTo(createdA);
        mvc.perform(put("/api/v1/profiles/me").with(jwt().jwt(j -> j.subject("user-a")))
                        .header(HttpHeaders.IF_MATCH, createdA).contentType(MediaType.APPLICATION_JSON).content(PROFILE_A))
                .andExpect(status().isPreconditionFailed());
        mvc.perform(get("/api/v1/profiles/me").with(jwt().jwt(j -> j.subject("user-a"))))
                .andExpect(status().isOk()).andExpect(jsonPath("$.fontSizePt").value(32));

        String deviceJson = mvc.perform(post("/api/v1/devices").with(jwt().jwt(j -> j.subject("user-a")))
                        .contentType(MediaType.APPLICATION_JSON).content("{\"deviceName\":\"A laptop\",\"platform\":\"Windows\"}"))
                .andExpect(status().isCreated()).andReturn().getResponse().getContentAsString();
        String id = com.jayway.jsonpath.JsonPath.read(deviceJson, "$.id");
        mvc.perform(get("/api/v1/devices").with(jwt().jwt(j -> j.subject("user-b"))))
                .andExpect(status().isOk()).andExpect(jsonPath("$.length()").value(0));
        mvc.perform(delete("/api/v1/devices/{id}", id).with(jwt().jwt(j -> j.subject("user-b"))))
                .andExpect(status().isNotFound());
        mvc.perform(get("/api/v1/devices").with(jwt().jwt(j -> j.subject("user-a"))))
                .andExpect(status().isOk()).andExpect(jsonPath("$.length()").value(1));
    }

    // Test JWT identities exercise the HTTP/controller/database boundary without
    // depending on a live identity provider. Production token validation is separate.
    @TestConfiguration(proxyBeanMethods = false)
    static class TestSecurity {
        @Bean
        @Order(0)
        SecurityFilterChain testApiSecurity(HttpSecurity http) throws Exception {
            return http.securityMatcher("/api/v1/profiles/me", "/api/v1/devices", "/api/v1/devices/**")
                    .csrf(AbstractHttpConfigurer::disable)
                    .authorizeHttpRequests(auth -> auth.anyRequest().authenticated())
                    .oauth2ResourceServer(oauth -> oauth.jwt(jwt -> jwt.decoder(token -> {
                        throw new BadJwtException("Test requests must provide an authenticated JWT");
                    })))
                    .build();
        }
    }
}
