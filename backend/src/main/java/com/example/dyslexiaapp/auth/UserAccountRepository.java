package com.example.dyslexiaapp.auth;

import org.springframework.data.jpa.repository.JpaRepository;

import java.util.Optional;
import java.util.UUID;

public interface UserAccountRepository extends JpaRepository<UserAccount, UUID> {
    Optional<UserAccount> findBySubject(String subject);
    Optional<UserAccount> findByEmailIgnoreCase(String email);
}
