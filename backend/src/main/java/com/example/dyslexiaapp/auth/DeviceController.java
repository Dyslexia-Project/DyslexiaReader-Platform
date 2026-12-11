package com.example.dyslexiaapp.auth;

import io.swagger.v3.oas.annotations.Operation;
import io.swagger.v3.oas.annotations.security.SecurityRequirement;
import io.swagger.v3.oas.annotations.tags.Tag;
import org.springframework.http.HttpStatus;
import org.springframework.security.oauth2.server.resource.authentication.JwtAuthenticationToken;
import org.springframework.web.bind.annotation.DeleteMapping;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.ResponseStatus;
import org.springframework.web.bind.annotation.RestController;
import java.util.List;
import java.util.UUID;

@RestController
@RequestMapping("/api/v1/devices")
@Tag(name = "Devices", description = "Manage devices linked to the signed-in user")
@SecurityRequirement(name = "bearerAuth")
public class DeviceController {
    private final DeviceService service;
    public DeviceController(DeviceService service) { this.service = service; }

    @GetMapping
    @Operation(summary = "List the signed-in user's devices")
    public List<DeviceResponses.DeviceView> list(JwtAuthenticationToken auth) {
        return service.list(auth.getToken().getSubject());
    }

    @PostMapping
    @ResponseStatus(HttpStatus.CREATED)
    @Operation(summary = "Register a device for the signed-in user")
    public DeviceResponses.DeviceView register(@RequestBody DeviceResponses.RegisterDeviceRequest request,
                                                JwtAuthenticationToken auth) {
        return service.register(auth.getToken().getSubject(), request);
    }

    @DeleteMapping("/{deviceId}")
    @ResponseStatus(HttpStatus.NO_CONTENT)
    @Operation(summary = "Remove one of the signed-in user's devices")
    public void remove(@PathVariable UUID deviceId, JwtAuthenticationToken auth) {
        service.remove(auth.getToken().getSubject(), deviceId);
    }
}
