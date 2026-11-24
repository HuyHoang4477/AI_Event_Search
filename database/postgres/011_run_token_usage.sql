-- NULL identifies historical runs without provider usage data.
ALTER TABLE runs ADD COLUMN IF NOT EXISTS token_usage JSONB;
