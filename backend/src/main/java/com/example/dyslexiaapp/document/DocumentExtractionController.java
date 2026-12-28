package com.example.dyslexiaapp.document;

import com.example.dyslexiaapp.quota.IdempotencyConflictException;
import com.example.dyslexiaapp.quota.QuotaEnforcementService;
import com.example.dyslexiaapp.quota.QuotaExceededException;
import com.example.dyslexiaapp.speech.SpeechDtos;
import io.swagger.v3.oas.annotations.Operation;
import io.swagger.v3.oas.annotations.Parameter;
import io.swagger.v3.oas.annotations.security.SecurityRequirement;
import io.swagger.v3.oas.annotations.tags.Tag;
import jakarta.servlet.http.HttpServletRequest;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.http.HttpStatus;
import org.springframework.http.MediaType;
import org.springframework.http.ResponseEntity;
import org.springframework.lang.Nullable;
import org.springframework.security.core.Authentication;
import org.springframework.security.oauth2.server.resource.authentication.JwtAuthenticationToken;
import org.springframework.web.bind.annotation.ExceptionHandler;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestHeader;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RequestPart;
import org.springframework.web.bind.annotation.ResponseStatus;
import org.springframework.web.bind.annotation.RestController;
import org.springframework.web.multipart.MultipartFile;
import org.springframework.web.server.ResponseStatusException;

import java.io.IOException;
import java.util.Locale;
import java.util.Map;
import java.util.Optional;

@RestController
@RequestMapping("/api/v1/documents")
@Tag(name = "Documents", description = "Transient document parsing and OCR routing")
@SecurityRequirement(name = "bearerAuth")
public class DocumentExtractionController {
    private static final long MAX_BYTES = 15L * 1024 * 1024;
    private static final String EXTRACT_ENDPOINT = "POST /api/v1/documents/extract";
    private static final Map<String, AcceptedType> ACCEPTED = Map.of(
            "pdf", new AcceptedType(DocumentExtractionResponse.Format.PDF, "application/pdf"),
            "docx", new AcceptedType(DocumentExtractionResponse.Format.DOCX,
                    "application/vnd.openxmlformats-officedocument.wordprocessingml.document"),
            "txt", new AcceptedType(DocumentExtractionResponse.Format.TXT, "text/plain"),
            "png", new AcceptedType(DocumentExtractionResponse.Format.IMAGE, "image/png"),
            "jpg", new AcceptedType(DocumentExtractionResponse.Format.IMAGE, "image/jpeg"),
            "jpeg", new AcceptedType(DocumentExtractionResponse.Format.IMAGE, "image/jpeg"),
            "webp", new AcceptedType(DocumentExtractionResponse.Format.IMAGE, "image/webp"));

    private final DocumentExtractionService service;
    @Nullable
    private final QuotaEnforcementService quotaService;

    public DocumentExtractionController(DocumentExtractionService service) {
        this(service, null);
    }

    @Autowired
    public DocumentExtractionController(
            DocumentExtractionService service,
            @Nullable QuotaEnforcementService quotaService) {
        this.service = service;
        this.quotaService = quotaService;
    }

    @PostMapping(value = "/extract", consumes = MediaType.MULTIPART_FORM_DATA_VALUE,
            produces = MediaType.APPLICATION_JSON_VALUE)
    @ResponseStatus(HttpStatus.OK)
    @Operation(summary = "Extract text from PDF, DOCX, TXT, PNG, JPEG, or WEBP uploads",
            description = "Uploads are processed transiently in memory. Scanned PDF pages and direct image uploads are routed to the configured OCR adapter with quota enforcement and Idempotency-Key deduplication.")
    public DocumentExtractionResponse extract(
            @Parameter(description = "PDF, DOCX, UTF-8 TXT, PNG, JPEG, or WEBP file", required = true)
            @RequestPart("file") MultipartFile file,
            @Parameter(description = "Output language", example = "en-US")
            @RequestParam(defaultValue = "en-US") String language,
            @Parameter(description = "OCR model: trocr, crnn, or ppocrv6", example = "trocr")
            @RequestParam(defaultValue = "trocr") String model,
            @Parameter(description = "Classification for direct image uploads", example = "HANDWRITTEN_IMAGE")
            @RequestParam(defaultValue = "HANDWRITTEN_IMAGE") String imageType,
            @RequestHeader(value = "Idempotency-Key", required = false) String idempotencyKey,
            @Nullable Authentication authentication,
            @Nullable HttpServletRequest httpRequest) throws IOException {
        if (file.isEmpty()) throw new ResponseStatusException(
                HttpStatus.BAD_REQUEST, "Uploaded file is empty");
        if (file.getSize() > MAX_BYTES) throw new ResponseStatusException(
                HttpStatus.PAYLOAD_TOO_LARGE, "Maximum upload size is 15 MiB");

        String originalName = file.getOriginalFilename();
        if (originalName == null || originalName.isBlank()) throw new ResponseStatusException(
                HttpStatus.BAD_REQUEST, "A filename is required");
        String leafName = originalName.replace('\\', '/');
        int slash = leafName.lastIndexOf('/');
        if (slash >= 0) {
            leafName = leafName.substring(slash + 1);
        }
        int dot = leafName.lastIndexOf('.');
        String extension = dot < 0 ? "" : leafName.substring(dot + 1).toLowerCase(Locale.ROOT);
        AcceptedType accepted = ACCEPTED.get(extension);
        if (accepted == null) throw new ResponseStatusException(
                HttpStatus.UNSUPPORTED_MEDIA_TYPE, "Supported file types are PDF, DOCX, TXT, PNG, JPEG, and WEBP");
        String contentType = file.getContentType();
        if (contentType == null || !contentType.equalsIgnoreCase(accepted.mimeType()))
            throw new ResponseStatusException(HttpStatus.UNSUPPORTED_MEDIA_TYPE,
                    "File extension and MIME type do not match; expected " + accepted.mimeType());

        byte[] bytes = file.getBytes();
        validateMagicBytes(extension, bytes);

        String subject = (authentication instanceof JwtAuthenticationToken jwtAuth)
                ? jwtAuth.getToken().getSubject()
                : null;
        String clientIp = httpRequest != null ? httpRequest.getRemoteAddr() : null;
        QuotaEnforcementService.CallerScope caller = quotaService != null
                ? quotaService.resolveCaller(subject, clientIp)
                : null;

        String requestHash = null;
        if (quotaService != null && caller != null && idempotencyKey != null && !idempotencyKey.isBlank()) {
            requestHash = QuotaEnforcementService.sha256Hex(
                    extension + "|" + language + "|" + model + "|" + imageType + "|" + QuotaEnforcementService.sha256Hex(bytes));
            Optional<DocumentExtractionResponse> cached = quotaService.findIdempotentResponse(
                    caller, EXTRACT_ENDPOINT, idempotencyKey, requestHash, DocumentExtractionResponse.class);
            if (cached.isPresent()) {
                return cached.get();
            }
        }

        DocumentExtractionResponse response = service.extract(
                bytes, accepted.format(), language, model, imageType, quotaService, caller);

        if (quotaService != null && caller != null && requestHash != null) {
            quotaService.saveIdempotentResponse(caller, EXTRACT_ENDPOINT, idempotencyKey, requestHash, 200, response);
        }
        return response;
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

    static void validateMagicBytes(String extension, byte[] bytes) {
        boolean valid = switch (extension) {
            case "pdf" -> bytes.length >= 5
                    && bytes[0] == '%' && bytes[1] == 'P' && bytes[2] == 'D' && bytes[3] == 'F' && bytes[4] == '-';
            case "docx" -> bytes.length >= 4
                    && bytes[0] == 'P' && bytes[1] == 'K' && bytes[2] == 0x03 && bytes[3] == 0x04;
            case "png" -> bytes.length >= 8
                    && (bytes[0] & 0xFF) == 0x89 && bytes[1] == 'P' && bytes[2] == 'N' && bytes[3] == 'G'
                    && bytes[4] == 0x0D && bytes[5] == 0x0A && bytes[6] == 0x1A && bytes[7] == 0x0A;
            case "jpg", "jpeg" -> bytes.length >= 3
                    && (bytes[0] & 0xFF) == 0xFF && (bytes[1] & 0xFF) == 0xD8 && (bytes[2] & 0xFF) == 0xFF;
            case "webp" -> bytes.length >= 12
                    && bytes[0] == 'R' && bytes[1] == 'I' && bytes[2] == 'F' && bytes[3] == 'F'
                    && bytes[8] == 'W' && bytes[9] == 'E' && bytes[10] == 'B' && bytes[11] == 'P';
            case "txt" -> true;
            default -> false;
        };
        if (!valid) {
            throw new ResponseStatusException(
                    HttpStatus.UNSUPPORTED_MEDIA_TYPE,
                    "File content signature does not match declared extension ." + extension);
        }
    }

    private record AcceptedType(DocumentExtractionResponse.Format format, String mimeType) { }
}
