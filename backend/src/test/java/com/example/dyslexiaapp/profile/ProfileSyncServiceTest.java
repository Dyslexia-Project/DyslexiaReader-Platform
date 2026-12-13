package com.example.dyslexiaapp.profile;

import com.example.dyslexiaapp.auth.AuthenticatedUserService;
import com.example.dyslexiaapp.auth.UserAccount;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.mockito.Mock;
import org.mockito.junit.jupiter.MockitoExtension;
import org.springframework.http.HttpStatus;
import org.springframework.web.server.ResponseStatusException;

import java.time.Instant;
import java.util.Map;
import java.util.Optional;
import java.util.UUID;

import static org.assertj.core.api.Assertions.assertThat;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

@ExtendWith(MockitoExtension.class)
class ProfileSyncServiceTest {
    private static final String SUBJECT = "subject-123";
    private static final UUID USER_ID = UUID.fromString("5cf4c836-27dd-49e1-9ae3-f0a1039c0540");

    @Mock private ReadingProfileRepository profiles;
    @Mock private ReadingProfileService validator;
    @Mock private AuthenticatedUserService users;

    private ProfileSyncService service;
    private UserAccount user;
    private ReadingProfile current;

    @BeforeEach
    void setUp() {
        service = new ProfileSyncService(profiles, validator, users);
        user = new UserAccount(USER_ID, SUBJECT, Instant.now());
        current = new ReadingProfile(UUID.randomUUID(), USER_ID, validProfile(), Instant.now());
        when(users.getOrCreate(SUBJECT)).thenReturn(user);
        when(profiles.findByOwnerUserId(USER_ID)).thenReturn(Optional.of(current));
    }

    @Test
    void rejectsStaleIfMatchRevisionWith412() {
        ResponseStatusException exception = assertThrows(ResponseStatusException.class,
                () -> service.put(SUBJECT, current.getRevision() + 1, validProfile()));

        assertThat(exception).isNotNull();
        assertThat(exception.getStatusCode()).isEqualTo(HttpStatus.PRECONDITION_FAILED);
        verify(validator).validateProfile(any());
        verify(profiles, never()).saveAndFlush(any());
    }

    private static Map<String, Object> validProfile() {
        return Map.of(
                "schemaVersion", 1,
                "fontFamily", "Lexend",
                "fontSizePt", 20,
                "letterSpacingEm", 0.02,
                "wordSpacingEm", 0.1,
                "lineHeight", 1.6,
                "lineWidthCh", 65,
                "theme", "warm-cream",
                "aids", Map.of("bionicReading", false, "readingRuler", false, "bimodalHighlighting", true));
    }
}
