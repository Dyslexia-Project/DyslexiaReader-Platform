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
    @Column(name = "created_at", nullable = false, updatable = false)
    private Instant createdAt;

    protected UserAccount() { }

    public UserAccount(UUID id, String subject, Instant createdAt) {
        this.id = id;
        this.subject = subject;
        this.createdAt = createdAt;
    }

    public UUID getId() { return id; }
    public String getSubject() { return subject; }
}
