-- Set only while the operator CLI is provisioning a new, suspended tenant.
ALTER TABLE tenants ADD COLUMN IF NOT EXISTS provisioning JSONB;
