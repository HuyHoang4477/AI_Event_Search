-- Identity is bound explicitly through an invitation, never by matching email alone.
CREATE TABLE IF NOT EXISTS auth_identities (
 user_id BIGINT PRIMARY KEY REFERENCES users(id),
 issuer TEXT NOT NULL, subject TEXT NOT NULL,
 UNIQUE (issuer, subject)
);
CREATE TABLE IF NOT EXISTS auth_invitations (
 token_hash TEXT PRIMARY KEY, tenant_id TEXT NOT NULL REFERENCES tenants(id),
 email TEXT NOT NULL, role TEXT NOT NULL CHECK (role IN ('analyst','senior_analyst','admin')),
 expires_at TIMESTAMPTZ NOT NULL, consumed_at TIMESTAMPTZ
);
CREATE TABLE IF NOT EXISTS auth_oidc_transactions (
 state_hash TEXT PRIMARY KEY, browser_hash TEXT NOT NULL, nonce TEXT NOT NULL,
 verifier TEXT NOT NULL, invitation_hash TEXT, expires_at TIMESTAMPTZ NOT NULL
);
CREATE TABLE IF NOT EXISTS auth_sessions (
 token_hash TEXT PRIMARY KEY, user_id BIGINT NOT NULL REFERENCES users(id),
 csrf_token TEXT NOT NULL, mfa BOOLEAN NOT NULL DEFAULT false,
 expires_at TIMESTAMPTZ NOT NULL
);
CREATE INDEX IF NOT EXISTS auth_sessions_user ON auth_sessions(user_id);
CREATE TABLE IF NOT EXISTS auth_totp (
 user_id BIGINT PRIMARY KEY REFERENCES users(id), secret TEXT NOT NULL,
 enabled BOOLEAN NOT NULL DEFAULT false, last_counter BIGINT NOT NULL DEFAULT -1,
 setup_expires_at TIMESTAMPTZ NOT NULL
);
CREATE TABLE IF NOT EXISTS auth_recovery_codes (
 user_id BIGINT NOT NULL REFERENCES users(id), code_hash TEXT NOT NULL,
 PRIMARY KEY(user_id, code_hash)
);
CREATE TABLE IF NOT EXISTS auth_throttle (
 bucket TEXT PRIMARY KEY, attempts INT NOT NULL, expires_at TIMESTAMPTZ NOT NULL
);
