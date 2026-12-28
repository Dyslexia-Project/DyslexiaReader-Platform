package com.example.dyslexiaapp.auth;

import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.Id;
import jakarta.persistence.Table;

import java.time.Instant;
import java.util.UUID;

@Entity
@Table(name = "oauth_authorization_codes")
public class OAuthAuthorizationCode {
    @Id
    private UUID id;

    @Column(name = "code_hash", nullable = false, unique = true, length = 64)
    private String codeHash;

    @Column(name = "user_id", nullable = false)
    private UUID userId;

    @Column(name = "client_id", nullable = false, length = 120)
    private String clientId;

    @Column(name = "redirect_uri", nullable = false, length = 512)
    private String redirectUri;

    @Column(name = "code_challenge", nullable = false, length = 128)
    private String codeChallenge;

    @Column(name = "code_challenge_method", nullable = false, length = 16)
    private String codeChallengeMethod;

    @Column(name = "device_name", length = 100)
    private String deviceName;

    @Column(name = "platform", length = 40)
    private String platform;

    @Column(name = "expires_at", nullable = false)
    private Instant expiresAt;

    @Column(name = "consumed_at")
    private Instant consumedAt;

    @Column(name = "created_at", nullable = false, updatable = false)
    private Instant createdAt;

    protected OAuthAuthorizationCode() { }

    public OAuthAuthorizationCode(
            UUID id,
            String codeHash,
            UUID userId,
            String clientId,
            String redirectUri,
            String codeChallenge,
            String codeChallengeMethod,
            String deviceName,
            String platform,
            Instant expiresAt,
            Instant createdAt) {
        this.id = id;
        this.codeHash = codeHash;
        this.userId = userId;
        this.clientId = clientId;
        this.redirectUri = redirectUri;
        this.codeChallenge = codeChallenge;
        this.codeChallengeMethod = codeChallengeMethod;
        this.deviceName = deviceName;
        this.platform = platform;
        this.expiresAt = expiresAt;
        this.createdAt = createdAt;
    }

    public UUID getId() { return id; }
    public String getCodeHash() { return codeHash; }
    public UUID getUserId() { return userId; }
    public String getClientId() { return clientId; }
    public String getRedirectUri() { return redirectUri; }
    public String getCodeChallenge() { return codeChallenge; }
    public String getCodeChallengeMethod() { return codeChallengeMethod; }
    public String getDeviceName() { return deviceName; }
    public String getPlatform() { return platform; }
    public Instant getExpiresAt() { return expiresAt; }
    public Instant getConsumedAt() { return consumedAt; }
}
