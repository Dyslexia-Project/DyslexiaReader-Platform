package com.example.dyslexiaapp.auth;

import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.server.ResponseStatusException;

import java.time.Instant;
import java.util.List;
import java.util.UUID;

@Service
public class DeviceService {
    private final DeviceRepository devices;
    private final AuthenticatedUserService users;
    private final RevokedDeviceRepository revokedDevices;
    private final RefreshTokenRepository refreshTokens;

    public DeviceService(
            DeviceRepository devices,
            AuthenticatedUserService users,
            RevokedDeviceRepository revokedDevices,
            RefreshTokenRepository refreshTokens) {
        this.devices = devices;
        this.users = users;
        this.revokedDevices = revokedDevices;
        this.refreshTokens = refreshTokens;
    }

    @Transactional
    public List<DeviceResponses.DeviceView> list(String subject) {
        UserAccount user = users.getOrCreate(subject);
        return devices.findAllByUserIdOrderByCreatedAtDesc(user.getId()).stream()
                .map(DeviceResponses.DeviceView::from).toList();
    }

    @Transactional
    public DeviceResponses.DeviceView register(String subject, DeviceResponses.RegisterDeviceRequest request) {
        if (request == null || request.deviceName() == null || request.deviceName().isBlank()
                || request.deviceName().length() > 100 || request.platform() == null
                || request.platform().isBlank() || request.platform().length() > 40)
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST,
                    "deviceName (max 100 characters) and platform (max 40 characters) are required");
        UserAccount user = users.getOrCreate(subject);
        Instant now = Instant.now();
        Device saved = devices.save(new Device(UUID.randomUUID(), user.getId(), request.deviceName().strip(),
                request.platform().strip(), now));
        return DeviceResponses.DeviceView.from(saved);
    }

    @Transactional
    public void remove(String subject, UUID deviceId) {
        UserAccount user = users.getOrCreate(subject);
        if (!devices.existsByIdAndUserId(deviceId, user.getId()))
            throw new ResponseStatusException(HttpStatus.NOT_FOUND, "Device not found");
        Instant now = Instant.now();
        if (!revokedDevices.existsById(deviceId)) {
            revokedDevices.save(new RevokedDevice(deviceId, user.getId(), now));
        }
        refreshTokens.revokeByDeviceId(deviceId, now);
        devices.deleteByIdAndUserId(deviceId, user.getId());
    }
}
