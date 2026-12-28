package com.example.dyslexiaapp.auth;

import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Modifying;
import org.springframework.data.jpa.repository.Query;
import org.springframework.data.repository.query.Param;

import java.time.Instant;
import java.util.Optional;
import java.util.UUID;

public interface OAuthAuthorizationCodeRepository extends JpaRepository<OAuthAuthorizationCode, UUID> {
    Optional<OAuthAuthorizationCode> findByCodeHash(String codeHash);

    @Modifying
    @Query("UPDATE OAuthAuthorizationCode c SET c.consumedAt = :now WHERE c.id = :id AND c.consumedAt IS NULL")
    int markConsumedIfUnused(@Param("id") UUID id, @Param("now") Instant now);
}
