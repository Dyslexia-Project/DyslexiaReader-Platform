package com.example.dyslexiaapp.quota;

import io.swagger.v3.oas.annotations.Operation;
import io.swagger.v3.oas.annotations.security.SecurityRequirement;
import io.swagger.v3.oas.annotations.tags.Tag;
import org.springframework.security.oauth2.server.resource.authentication.JwtAuthenticationToken;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

@RestController
@RequestMapping("/api/v1")
@Tag(name = "Usage & Subscriptions", description = "Monthly Cloud TTS/OCR usage analytics and sandbox tier simulation")
@SecurityRequirement(name = "bearerAuth")
public class UsageAndSubscriptionController {
    private final QuotaEnforcementService quotaService;

    public UsageAndSubscriptionController(QuotaEnforcementService quotaService) {
        this.quotaService = quotaService;
    }

    @GetMapping("/usage/summary")
    @Operation(summary = "Get monthly TTS/OCR usage, limits, cache-hit character savings, and estimated cost saved")
    public QuotaDtos.UsageSummaryResponse usageSummary(JwtAuthenticationToken authentication) {
        return quotaService.getUsageSummary(authentication.getToken().getSubject());
    }

    @GetMapping("/quotas/me")
    @Operation(summary = "Alias for monthly quota summary consumed by the Account UI")
    public QuotaDtos.UsageSummaryResponse myQuotas(JwtAuthenticationToken authentication) {
        return quotaService.getUsageSummary(authentication.getToken().getSubject());
    }

    @PostMapping("/subscriptions/simulate-tier")
    @Operation(summary = "Sandbox toggle between FREE and STUDENT_PRO tiers (only enabled in demo/dev environments)")
    public QuotaDtos.UsageSummaryResponse simulateTier(
            @RequestBody QuotaDtos.SimulateTierRequest request,
            JwtAuthenticationToken authentication) {
        String tier = request == null ? null : request.tier();
        return quotaService.simulateTier(authentication.getToken().getSubject(), tier);
    }
}
