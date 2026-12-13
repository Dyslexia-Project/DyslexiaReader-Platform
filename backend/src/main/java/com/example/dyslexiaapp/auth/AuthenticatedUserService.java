package com.example.dyslexiaapp.auth;

import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import java.time.Instant;
import java.util.UUID;

@Service
public class AuthenticatedUserService {
    private final UserAccountRepository users;

    public AuthenticatedUserService(UserAccountRepository users) { this.users = users; }

    @Transactional
    public UserAccount getOrCreate(String subject) {
        return users.findBySubject(subject).orElseGet(() ->
                users.save(new UserAccount(UUID.randomUUID(), subject, Instant.now())));
    }
}
