-- Applicants have no users row, tenant membership, or access to SOC APIs.
CREATE TABLE IF NOT EXISTS auth_applicants (
 id BIGSERIAL PRIMARY KEY, issuer TEXT NOT NULL, subject TEXT NOT NULL,
 email TEXT NOT NULL, display_name TEXT NOT NULL DEFAULT '',
 UNIQUE(issuer,subject)
);
CREATE TABLE IF NOT EXISTS auth_registration_sessions (
 token_hash TEXT PRIMARY KEY, applicant_id BIGINT NOT NULL REFERENCES auth_applicants(id),
 csrf_token TEXT NOT NULL, expires_at TIMESTAMPTZ NOT NULL
);
CREATE TABLE IF NOT EXISTS auth_join_requests (
 id BIGSERIAL PRIMARY KEY, applicant_id BIGINT NOT NULL UNIQUE REFERENCES auth_applicants(id),
 tenant_id TEXT NOT NULL REFERENCES tenants(id),
 status TEXT NOT NULL DEFAULT 'pending' CHECK(status IN ('pending','approved','rejected')),
 note TEXT NOT NULL DEFAULT '', created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
 reviewed_by BIGINT REFERENCES users(id), reviewed_at TIMESTAMPTZ
);
CREATE INDEX IF NOT EXISTS auth_join_requests_tenant_status ON auth_join_requests(tenant_id,status);
