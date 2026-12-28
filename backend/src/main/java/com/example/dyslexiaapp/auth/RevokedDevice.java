package com.example.dyslexiaapp.auth;

import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.Id;
import jakarta.persistence.Table;

import java.time.Instant;
import java.util.UUID;

@Entity
@Table(name = "revoked_devices")
public class RevokedDevice {
    @Id
    @Column(name = "device_id")
    private UUID deviceId;

    @Column(name = "user_id", nullable = false)
    private UUID userId;

    @Column(name = "revoked_at", nullable = false, updatable = false)
    private Instant revokedAt;

    protected RevokedDevice() { }

    public RevokedDevice(UUID deviceId, UUID userId, Instant revokedAt) {
        this.deviceId = deviceId;
        this.userId = userId;
        this.revokedAt = revokedAt;
    }

    public UUID getDeviceId() { return deviceId; }
    public UUID getUserId() { return userId; }
    public Instant getRevokedAt() { return revokedAt; }
}
