ALTER TABLE app_users
    ADD COLUMN email VARCHAR(255),
    ADD COLUMN display_name VARCHAR(120),
    ADD COLUMN password_hash VARCHAR(255),
    ADD COLUMN tier VARCHAR(32) NOT NULL DEFAULT 'FREE';

CREATE UNIQUE INDEX ux_app_users_email ON app_users (LOWER(email))
    WHERE email IS NOT NULL;

CREATE TABLE oauth_authorization_codes (
    id UUID PRIMARY KEY,
    code_hash VARCHAR(64) NOT NULL UNIQUE,
    user_id UUID NOT NULL REFERENCES app_users(id) ON DELETE CASCADE,
    client_id VARCHAR(120) NOT NULL,
    redirect_uri VARCHAR(512) NOT NULL,
    code_challenge VARCHAR(128) NOT NULL,
    code_challenge_method VARCHAR(16) NOT NULL,
    device_name VARCHAR(100),
    platform VARCHAR(40),
    expires_at TIMESTAMPTZ NOT NULL,
    consumed_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX idx_oauth_codes_expires ON oauth_authorization_codes(expires_at);

CREATE TABLE subscription_tiers (
    tier_code VARCHAR(32) PRIMARY KEY,
    display_name VARCHAR(64) NOT NULL,
    monthly_tts_chars INTEGER NOT NULL,
    monthly_ocr_pages INTEGER NOT NULL
);

INSERT INTO subscription_tiers (tier_code, display_name, monthly_tts_chars, monthly_ocr_pages)
VALUES
    ('FREE', 'Free', 10000, 10),
    ('STUDENT_PRO', 'Student Pro', 300000, 250);

CREATE TABLE user_monthly_allowances (
    user_id UUID NOT NULL REFERENCES app_users(id) ON DELETE CASCADE,
    period_month VARCHAR(7) NOT NULL,
    tts_chars_used INTEGER NOT NULL DEFAULT 0,
    tts_cache_hit_chars_saved INTEGER NOT NULL DEFAULT 0,
    ocr_pages_used INTEGER NOT NULL DEFAULT 0,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (user_id, period_month),
    CONSTRAINT ck_user_monthly_allowances_non_negative CHECK (
        tts_chars_used >= 0 AND tts_cache_hit_chars_saved >= 0 AND ocr_pages_used >= 0
    )
);

CREATE TABLE usage_events (
    id UUID PRIMARY KEY,
    user_id UUID REFERENCES app_users(id) ON DELETE SET NULL,
    scope_key VARCHAR(128) NOT NULL,
    resource_type VARCHAR(32) NOT NULL,
    units INTEGER NOT NULL,
    cache_hit BOOLEAN NOT NULL DEFAULT FALSE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX idx_usage_events_user_created ON usage_events(user_id, created_at DESC);

CREATE TABLE idempotency_keys (
    id UUID PRIMARY KEY,
    scope_key VARCHAR(128) NOT NULL,
    endpoint VARCHAR(128) NOT NULL,
    idempotency_key VARCHAR(128) NOT NULL,
    request_hash VARCHAR(64) NOT NULL,
    response_status INTEGER NOT NULL,
    response_body TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    expires_at TIMESTAMPTZ NOT NULL,
    CONSTRAINT ux_idempotency_scope_endpoint_key UNIQUE (scope_key, endpoint, idempotency_key)
);

CREATE INDEX idx_idempotency_expires ON idempotency_keys(expires_at);
