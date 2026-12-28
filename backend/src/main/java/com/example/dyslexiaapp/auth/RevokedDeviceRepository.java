package com.example.dyslexiaapp.auth;

import org.springframework.data.jpa.repository.JpaRepository;

import java.util.UUID;

public interface RevokedDeviceRepository extends JpaRepository<RevokedDevice, UUID> {
}
