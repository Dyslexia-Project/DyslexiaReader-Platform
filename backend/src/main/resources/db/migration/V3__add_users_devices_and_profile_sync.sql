CREATE TABLE app_users (
    id UUID PRIMARY KEY,
    subject VARCHAR(255) NOT NULL UNIQUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE devices (
    id UUID PRIMARY KEY,
    user_id UUID NOT NULL REFERENCES app_users(id) ON DELETE CASCADE,
    device_name VARCHAR(100) NOT NULL,
    platform VARCHAR(40) NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    last_seen_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX idx_devices_user_created ON devices(user_id, created_at DESC);

ALTER TABLE reading_profiles
    ADD COLUMN owner_user_id UUID REFERENCES app_users(id) ON DELETE CASCADE,
    ADD COLUMN revision BIGINT NOT NULL DEFAULT 0,
    ADD COLUMN updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP;

ALTER TABLE reading_profiles
    DROP CONSTRAINT ck_reading_profiles_preset_share_code;

ALTER TABLE reading_profiles
    ADD CONSTRAINT ck_reading_profiles_scope CHECK (
        (is_preset = TRUE AND share_code IS NULL AND owner_user_id IS NULL)
        OR
        (is_preset = FALSE AND owner_user_id IS NULL AND share_code IS NOT NULL)
        OR
        (is_preset = FALSE AND owner_user_id IS NOT NULL AND share_code IS NULL)
    );

CREATE UNIQUE INDEX ux_reading_profiles_owner ON reading_profiles(owner_user_id)
    WHERE owner_user_id IS NOT NULL;
