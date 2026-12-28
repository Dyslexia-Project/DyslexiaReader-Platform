package com.example.dyslexiaapp.auth;

import org.springframework.lang.Nullable;
import org.springframework.stereotype.Component;
import org.springframework.transaction.annotation.Propagation;
import org.springframework.transaction.annotation.Transactional;

import java.time.Instant;
import java.util.UUID;

@Component
public class RefreshTokenRevocationHelper {
    private final RefreshTokenRepository refreshTokens;
    private final RevokedDeviceRepository revokedDevices;
    private final DeviceRepository devices;

    public RefreshTokenRevocationHelper(
            RefreshTokenRepository refreshTokens,
            RevokedDeviceRepository revokedDevices,
            DeviceRepository devices) {
        this.refreshTokens = refreshTokens;
        this.revokedDevices = revokedDevices;
        this.devices = devices;
    }

    @Transactional(propagation = Propagation.REQUIRES_NEW)
    public void revokeCompromisedFamily(UUID familyId, @Nullable UUID deviceId, UUID userId) {
        Instant now = Instant.now();
        refreshTokens.revokeFamily(familyId, now);
        if (deviceId != null) {
            if (!revokedDevices.existsById(deviceId)) {
                revokedDevices.save(new RevokedDevice(deviceId, userId, now));
            }
            refreshTokens.revokeByDeviceId(deviceId, now);
            devices.deleteByIdAndUserId(deviceId, userId);
        }
    }
}
