-- A platform operator can sign in before any company exists.
ALTER TABLE users ALTER COLUMN tenant_id DROP NOT NULL;
ALTER TABLE auth_sessions ADD COLUMN IF NOT EXISTS platform_email TEXT;
