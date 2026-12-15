-- Chế độ vận hành ML (shadow | advisory | hybrid) theo từng tenant và kỹ thuật MITRE.
-- Được điều khiển trực tiếp từ Dashboard (PUT /api/ml/settings, admin-only) và đọc bởi Security Agent.

CREATE TABLE IF NOT EXISTS ml_technique_settings (
    tenant_id    TEXT NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    technique_id TEXT NOT NULL CHECK (technique_id IN ('T1046', 'T1110', 'T1078')),
    mode         TEXT NOT NULL DEFAULT 'shadow'
                 CHECK (mode IN ('shadow', 'advisory', 'hybrid')),
    updated_by   BIGINT REFERENCES users(id) ON DELETE SET NULL,
    updated_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (tenant_id, technique_id)
);

CREATE INDEX IF NOT EXISTS ml_technique_settings_tenant
    ON ml_technique_settings (tenant_id);
