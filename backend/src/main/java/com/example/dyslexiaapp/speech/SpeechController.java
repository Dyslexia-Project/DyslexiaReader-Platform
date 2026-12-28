package com.example.dyslexiaapp.speech;

import com.example.dyslexiaapp.quota.IdempotencyConflictException;
import com.example.dyslexiaapp.quota.QuotaEnforcementService;
import com.example.dyslexiaapp.quota.QuotaExceededException;
import io.swagger.v3.oas.annotations.Operation;
import io.swagger.v3.oas.annotations.tags.Tag;
import jakarta.servlet.http.HttpServletRequest;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.http.HttpStatus;
import org.springframework.http.ResponseEntity;
import org.springframework.lang.Nullable;
import org.springframework.security.core.Authentication;
import org.springframework.security.oauth2.server.resource.authentication.JwtAuthenticationToken;
import org.springframework.web.bind.annotation.ExceptionHandler;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestHeader;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;
import org.springframework.web.server.ResponseStatusException;

@RestController
@RequestMapping("/api/v1/speech")
@Tag(name = "Speech Synthesis", description = "Cloud TTS and timing synchronization API")
public class SpeechController {

    private final SpeechSynthesisService service;
    private final boolean quotaAware;

    public SpeechController(SpeechSynthesisService service) {
        this.service = service;
        this.quotaAware = false;
    }

    @Autowired
    public SpeechController(
            SpeechSynthesisService service,
            @Nullable QuotaEnforcementService quotaService) {
        this.service = service;
        this.quotaAware = (quotaService != null);
    }

    @GetMapping("/voices")
    @Operation(summary = "List supported Cloud TTS voices and timing capabilities")
    public SpeechDtos.VoiceCatalogResponse voices() {
        return service.getCatalog();
    }

    @PostMapping("/synthesize")
    @Operation(summary = "Synthesize speech with word and sentence timestamps, quota enforcement, and server caching")
    public SpeechDtos.SynthesizeResponse synthesize(
            @RequestBody SpeechDtos.SynthesizeRequest request,
            @RequestHeader(value = "Idempotency-Key", required = false) String idempotencyKey,
            @Nullable Authentication authentication,
            @Nullable HttpServletRequest httpRequest
    ) {
        if (!quotaAware) {
            return service.synthesize(request);
        }
        String subject = (authentication instanceof JwtAuthenticationToken jwtAuth)
                ? jwtAuth.getToken().getSubject()
                : null;
        String clientIp = httpRequest != null ? httpRequest.getRemoteAddr() : null;
        return service.synthesize(request, subject, clientIp, idempotencyKey);
    }

    @ExceptionHandler(CloudTtsUnavailableException.class)
    public ResponseEntity<SpeechDtos.SpeechErrorResponse> handleCloudTtsUnavailable(CloudTtsUnavailableException ex) {
        return ResponseEntity.status(HttpStatus.SERVICE_UNAVAILABLE).body(
                new SpeechDtos.SpeechErrorResponse("CLOUD_TTS_UNAVAILABLE", "LOCAL_TTS", ex.getMessage())
        );
    }

    @ExceptionHandler(QuotaExceededException.class)
    public ResponseEntity<SpeechDtos.SpeechErrorResponse> handleQuotaExceeded(QuotaExceededException ex) {
        return ResponseEntity.status(ex.getStatus()).body(
                new SpeechDtos.SpeechErrorResponse(ex.getErrorCode(), ex.getFallbackRecommendation(), ex.getMessage())
        );
    }

    @ExceptionHandler(IdempotencyConflictException.class)
    public ResponseEntity<SpeechDtos.SpeechErrorResponse> handleIdempotencyConflict(IdempotencyConflictException ex) {
        return ResponseEntity.status(HttpStatus.CONFLICT).body(
                new SpeechDtos.SpeechErrorResponse("IDEMPOTENCY_CONFLICT", "USE_NEW_IDEMPOTENCY_KEY", ex.getMessage())
        );
    }

    @ExceptionHandler(ResponseStatusException.class)
    public ResponseEntity<SpeechDtos.SpeechErrorResponse> handleResponseStatus(ResponseStatusException ex) {
        String reason = ex.getReason() != null ? ex.getReason() : ex.getMessage();
        return ResponseEntity.status(ex.getStatusCode()).body(
                new SpeechDtos.SpeechErrorResponse("INVALID_REQUEST", "CHECK_PARAMETERS", reason)
        );
    }
}
