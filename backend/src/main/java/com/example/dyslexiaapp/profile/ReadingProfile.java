package com.example.dyslexiaapp.profile;

import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.Id;
import jakarta.persistence.Table;
import jakarta.persistence.Version;
import org.hibernate.annotations.JdbcTypeCode;
import org.hibernate.type.SqlTypes;

import java.time.Instant;
import java.util.Map;
import java.util.UUID;

@Entity
@Table(name = "reading_profiles")
public class ReadingProfile {
    @Id
    @Column(nullable = false, updatable = false)
    private UUID id;
    @Column(name = "display_name", nullable = false, length = 100)
    private String displayName;
    @Column(name = "share_code", unique = true, length = 8)
    private String shareCode;
    @Column(name = "is_preset", nullable = false)
    private boolean preset;
    @JdbcTypeCode(SqlTypes.JSON)
    @Column(name = "profile_json", nullable = false, columnDefinition = "jsonb")
    private Map<String, Object> profile;
    @Column(name = "created_at", nullable = false, updatable = false)
    private Instant createdAt;
    @Column(name = "owner_user_id")
    private UUID ownerUserId;
    @Version
    @Column(name = "revision", nullable = false)
    private long revision;
    @Column(name = "updated_at", nullable = false)
    private Instant updatedAt;

    protected ReadingProfile() {}

    public ReadingProfile(UUID id, String displayName, String shareCode, boolean preset,
                          Map<String, Object> profile, Instant createdAt) {
        this.id = id;
        this.displayName = displayName;
        this.shareCode = shareCode;
        this.preset = preset;
        this.profile = profile;
        this.createdAt = createdAt;
        this.updatedAt = createdAt;
    }

    public ReadingProfile(UUID id, UUID ownerUserId, Map<String, Object> profile, Instant now) {
        this.id = id;
        this.displayName = "My reading profile";
        this.shareCode = null;
        this.preset = false;
        this.profile = profile;
        this.createdAt = now;
        this.ownerUserId = ownerUserId;
        this.updatedAt = now;
    }

    public UUID getId() { return id; }
    public String getDisplayName() { return displayName; }
    public String getShareCode() { return shareCode; }
    public boolean isPreset() { return preset; }
    public Map<String, Object> getProfile() { return profile; }
    public Instant getCreatedAt() { return createdAt; }
    public UUID getOwnerUserId() { return ownerUserId; }
    public long getRevision() { return revision; }
    public Instant getUpdatedAt() { return updatedAt; }
    public void updateProfile(Map<String, Object> profile, Instant updatedAt) {
        this.profile = profile;
        this.updatedAt = updatedAt;
    }
}
