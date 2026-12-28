package com.example.dyslexiaapp.auth;

import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.Id;
import jakarta.persistence.Table;

import java.time.Instant;
import java.util.UUID;

@Entity
@Table(name = "app_users")
public class UserAccount {
    @Id
    private UUID id;

    @Column(nullable = false, unique = true, length = 255)
    private String subject;

    @Column(length = 255)
    private String email;

    @Column(name = "display_name", length = 120)
    private String displayName;

    @Column(name = "password_hash", length = 255)
    private String passwordHash;

    @Column(nullable = false, length = 32)
    private String tier = "FREE";

    @Column(name = "created_at", nullable = false, updatable = false)
    private Instant createdAt;

    protected UserAccount() { }

    public UserAccount(UUID id, String subject, Instant createdAt) {
        this.id = id;
        this.subject = subject;
        this.tier = "FREE";
        this.createdAt = createdAt;
    }

    public UserAccount(UUID id, String subject, String email, String displayName, String passwordHash, Instant createdAt) {
        this.id = id;
        this.subject = subject;
        this.email = email;
        this.displayName = displayName;
        this.passwordHash = passwordHash;
        this.tier = "FREE";
        this.createdAt = createdAt;
    }

    public UUID getId() { return id; }
    public String getSubject() { return subject; }
    public String getEmail() { return email; }
    public String getDisplayName() { return displayName; }
    public String getPasswordHash() { return passwordHash; }
    public String getTier() { return tier == null ? "FREE" : tier; }
    public Instant getCreatedAt() { return createdAt; }

    public void setTier(String tier) { this.tier = tier; }
}
