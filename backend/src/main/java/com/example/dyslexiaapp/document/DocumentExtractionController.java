package com.example.dyslexiaapp.document;

import io.swagger.v3.oas.annotations.Operation;
import io.swagger.v3.oas.annotations.Parameter;
import io.swagger.v3.oas.annotations.tags.Tag;
import io.swagger.v3.oas.annotations.security.SecurityRequirement;
import org.springframework.http.HttpStatus;
import org.springframework.http.MediaType;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestPart;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.ResponseStatus;
import org.springframework.web.bind.annotation.RestController;
import org.springframework.web.multipart.MultipartFile;

import java.io.IOException;
import java.util.Locale;
import java.util.Map;

@RestController
@RequestMapping("/api/v1/documents")
@Tag(name = "Documents", description = "Transient document parsing and OCR routing")
@SecurityRequirement(name = "bearerAuth")
public class DocumentExtractionController {
    private static final long MAX_BYTES = 15L * 1024 * 1024;
    private static final Map<String, AcceptedType> ACCEPTED = Map.of(
            "pdf", new AcceptedType(DocumentExtractionResponse.Format.PDF, "application/pdf"),
            "docx", new AcceptedType(DocumentExtractionResponse.Format.DOCX,
                    "application/vnd.openxmlformats-officedocument.wordprocessingml.document"),
            "txt", new AcceptedType(DocumentExtractionResponse.Format.TXT, "text/plain"),
            "png", new AcceptedType(DocumentExtractionResponse.Format.IMAGE, "image/png"),
            "jpg", new AcceptedType(DocumentExtractionResponse.Format.IMAGE, "image/jpeg"),
            "jpeg", new AcceptedType(DocumentExtractionResponse.Format.IMAGE, "image/jpeg"));

    private final DocumentExtractionService service;

    public DocumentExtractionController(DocumentExtractionService service) { this.service = service; }

    @PostMapping(value = "/extract", consumes = MediaType.MULTIPART_FORM_DATA_VALUE,
            produces = MediaType.APPLICATION_JSON_VALUE)
    @ResponseStatus(HttpStatus.OK)
    @Operation(summary = "Extract text from PDF, DOCX, TXT, PNG, or JPEG uploads",
            description = "Uploads are processed transiently. Scanned PDF pages and direct image uploads are rasterized and sent to the configured OCR adapter when available. Image uploads accept imageType HANDWRITTEN_IMAGE or PRINTED_IMAGE; use model ppocrv6 for printed images.")
    public DocumentExtractionResponse extract(
            @Parameter(description = "PDF, DOCX, UTF-8 TXT, PNG, or JPEG file", required = true)
            @RequestPart("file") MultipartFile file,
            @Parameter(description = "Output language", example = "en-US")
            @RequestParam(defaultValue = "en-US") String language,
            @Parameter(description = "OCR model: trocr, crnn, or ppocrv6", example = "trocr")
            @RequestParam(defaultValue = "trocr") String model,
            @Parameter(description = "Classification for direct image uploads", example = "HANDWRITTEN_IMAGE")
            @RequestParam(defaultValue = "HANDWRITTEN_IMAGE") String imageType) throws IOException {
        if (file.isEmpty()) throw new org.springframework.web.server.ResponseStatusException(
                HttpStatus.BAD_REQUEST, "Uploaded file is empty");
        if (file.getSize() > MAX_BYTES) throw new org.springframework.web.server.ResponseStatusException(
                HttpStatus.PAYLOAD_TOO_LARGE, "Maximum upload size is 15 MiB");

        String originalName = file.getOriginalFilename();
        if (originalName == null || originalName.isBlank()) throw new org.springframework.web.server.ResponseStatusException(
                HttpStatus.BAD_REQUEST, "A filename is required");
        int dot = originalName.lastIndexOf('.');
        String extension = dot < 0 ? "" : originalName.substring(dot + 1).toLowerCase(Locale.ROOT);
        AcceptedType accepted = ACCEPTED.get(extension);
        if (accepted == null) throw new org.springframework.web.server.ResponseStatusException(
                HttpStatus.UNSUPPORTED_MEDIA_TYPE, "Supported file types are PDF, DOCX, TXT, PNG, and JPEG");
        String contentType = file.getContentType();
        if (contentType == null || !contentType.equalsIgnoreCase(accepted.mimeType()))
            throw new org.springframework.web.server.ResponseStatusException(HttpStatus.UNSUPPORTED_MEDIA_TYPE,
                    "File extension and MIME type do not match; expected " + accepted.mimeType());

        return service.extract(file.getBytes(), accepted.format(), language, model, imageType);
    }

    private record AcceptedType(DocumentExtractionResponse.Format format, String mimeType) { }
}
