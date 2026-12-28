package com.example.dyslexiaapp.quota;

public final class QuotaDtos {
    private QuotaDtos() { }

    public record UsageSummaryResponse(
            String tier,
            String tierDisplayName,
            String periodMonth,
            String billingCycleReset,
            int ttsCharsUsed,
            int ttsCharsLimit,
            int ttsCacheHitCharsSaved,
            double estimatedCostSavedEur,
            int ocrPagesUsed,
            int ocrPagesLimit,
            boolean simulationEnabled
    ) { }

    public record SimulateTierRequest(String tier) { }
}
