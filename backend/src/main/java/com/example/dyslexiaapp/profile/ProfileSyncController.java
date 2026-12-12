package com.example.dyslexiaapp.profile;

import io.swagger.v3.oas.annotations.Operation;
import io.swagger.v3.oas.annotations.security.SecurityRequirement;
import io.swagger.v3.oas.annotations.tags.Tag;
import org.springframework.http.HttpHeaders;
import org.springframework.http.HttpStatus;
import org.springframework.http.ResponseEntity;
import org.springframework.security.oauth2.server.resource.authentication.JwtAuthenticationToken;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PutMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestHeader;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;
import org.springframework.web.server.ResponseStatusException;

import java.util.Map;

@RestController
@RequestMapping("/api/v1/profiles/me")
@Tag(name = "Reading Profile Sync", description = "Authenticated, ETag-protected profile synchronization")
@SecurityRequirement(name = "bearerAuth")
public class ProfileSyncController {
    private final ProfileSyncService service;

    public ProfileSyncController(ProfileSyncService service) { this.service = service; }

    @GetMapping
    @Operation(summary = "Get the signed-in user's reading profile and ETag")
    public ResponseEntity<Map<String, Object>> get(JwtAuthenticationToken authentication) {
        ProfileSyncService.VersionedProfile result = service.get(authentication.getToken().getSubject());
        return ResponseEntity.ok().eTag(Long.toString(result.revision())).body(result.profile());
    }

    @PutMapping
    @Operation(summary = "Update the signed-in user's profile if its ETag still matches")
    public ResponseEntity<Map<String, Object>> put(
            @RequestHeader(value = HttpHeaders.IF_MATCH, required = false) String ifMatch,
            @RequestBody Map<String, Object> profile,
            JwtAuthenticationToken authentication) {
        long revision = parseIfMatch(ifMatch);
        ProfileSyncService.VersionedProfile result = service.put(
                authentication.getToken().getSubject(), revision, profile);
        return ResponseEntity.ok().eTag(Long.toString(result.revision())).body(result.profile());
    }

    private long parseIfMatch(String value) {
        if (value == null || value.isBlank()) throw new ResponseStatusException(
                HttpStatus.PRECONDITION_REQUIRED, "If-Match is required; first GET this resource");
        if (value.length() < 3 || value.charAt(0) != '"' || value.charAt(value.length() - 1) != '"')
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "If-Match must contain the quoted ETag");
        try {
            return Long.parseLong(value.substring(1, value.length() - 1));
        } catch (NumberFormatException exception) {
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "If-Match contains an invalid revision");
        }
    }
}
