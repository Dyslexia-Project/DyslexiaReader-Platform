package com.example.dyslexiaapp.auth;

import java.time.Instant;
import java.util.UUID;

public final class DeviceResponses {
    private DeviceResponses() { }
    public record DeviceView(UUID id, String deviceName, String platform, Instant createdAt, Instant lastSeenAt) {
        static DeviceView from(Device d) {
            return new DeviceView(d.getId(), d.getDeviceName(), d.getPlatform(), d.getCreatedAt(), d.getLastSeenAt());
        }
    }
    public record RegisterDeviceRequest(String deviceName, String platform) { }
}
