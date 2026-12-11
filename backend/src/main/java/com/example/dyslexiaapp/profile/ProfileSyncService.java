package com.example.dyslexiaapp.profile;

import com.example.dyslexiaapp.auth.AuthenticatedUserService;
import com.example.dyslexiaapp.auth.UserAccount;
import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.dao.OptimisticLockingFailureException;
import org.springframework.web.server.ResponseStatusException;

import java.time.Instant;
import java.util.Map;
import java.util.UUID;

@Service
public class ProfileSyncService {
    private static final long DEFAULT_REVISION = 0;
    private final ReadingProfileRepository profiles;
    private final ReadingProfileService validator;
    private final AuthenticatedUserService users;

    public ProfileSyncService(ReadingProfileRepository profiles, ReadingProfileService validator,
                              AuthenticatedUserService users) {
        this.profiles = profiles;
        this.validator = validator;
        this.users = users;
    }

    @Transactional(readOnly = true)
    public VersionedProfile get(String subject) {
        UserAccount user = users.getOrCreate(subject);
        return profiles.findByOwnerUserId(user.getId())
                .map(row -> new VersionedProfile(row.getProfile(), row.getRevision()))
                .orElseGet(() -> new VersionedProfile(defaultProfile(), DEFAULT_REVISION));
    }

    @Transactional
    public VersionedProfile put(String subject, long expectedRevision, Map<String, Object> profile) {
        validator.validateProfile(profile);
        UserAccount user = users.getOrCreate(subject);
        ReadingProfile row = profiles.findByOwnerUserId(user.getId()).orElse(null);
        if (row == null) {
            if (expectedRevision != DEFAULT_REVISION) throw stale();
            row = new ReadingProfile(UUID.randomUUID(), user.getId(), profile, Instant.now());
        } else {
            if (row.getRevision() != expectedRevision) throw stale();
            row.updateProfile(profile, Instant.now());
        }
        try {
            ReadingProfile saved = profiles.saveAndFlush(row);
            return new VersionedProfile(saved.getProfile(), saved.getRevision());
        } catch (OptimisticLockingFailureException exception) {
            throw stale();
        }
    }

    private Map<String, Object> defaultProfile() {
        return profiles.findAllByPresetTrueOrderByDisplayNameAsc().stream()
                .filter(preset -> "Bionic Focus".equals(preset.getDisplayName()))
                .findFirst()
                .orElseThrow(() -> new ResponseStatusException(HttpStatus.INTERNAL_SERVER_ERROR,
                        "Default reading preset is unavailable"))
                .getProfile();
    }

    private static ResponseStatusException stale() {
        return new ResponseStatusException(HttpStatus.PRECONDITION_FAILED,
                "The profile changed since the supplied ETag; fetch the latest profile and retry");
    }

    public record VersionedProfile(Map<String, Object> profile, long revision) { }
}
