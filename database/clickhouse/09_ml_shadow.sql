-- Network ML shadow output. This table is observational only: no probe,
-- Security Agent or alerting workflow reads it.
-- Apply after 01..08 and before running scripts/run_ml_shadow.py.

CREATE TABLE IF NOT EXISTS soc.soc_ml_shadow_scores
(
    score_id String,
    tenant_id LowCardinality(String),
    source_system LowCardinality(String),
    detection_domain LowCardinality(String),
    detection_scope LowCardinality(String),
    entity_type LowCardinality(String),
    entity_key String,
    destination_ip String DEFAULT '',
    window_start DateTime64(3, 'UTC'),
    window_end DateTime64(3, 'UTC'),
    scored_at DateTime64(3, 'UTC'),
    model_name LowCardinality(String),
    model_version LowCardinality(String),
    feature_version LowCardinality(String),
    would_alert UInt8,
    score Float32,
    threshold Float32,
    feature_snapshot String,
    event_ids Array(String),
    run_id String
)
ENGINE = ReplacingMergeTree(scored_at)
PARTITION BY (tenant_id, toYYYYMM(window_start))
ORDER BY (tenant_id, score_id)
TTL scored_at + INTERVAL 30 DAY DELETE
SETTINGS index_granularity = 8192;

GRANT SELECT ON soc.soc_ml_shadow_scores TO tenant_ai_role;
GRANT SELECT ON soc.soc_ml_shadow_scores TO tenant_explorer_role;

-- Fail closed until a tenant-specific policy is provisioned.
CREATE ROW POLICY IF NOT EXISTS deny_default_ml_shadow
  ON soc.soc_ml_shadow_scores AS PERMISSIVE USING 0
  TO tenant_ai_role, tenant_explorer_role;

-- Existing tenants. New tenants receive a policy from app/tenants.py.
CREATE ROW POLICY IF NOT EXISTS acme_ml_shadow
  ON soc.soc_ml_shadow_scores USING tenant_id = 'acme'
  TO soc_ai_acme, soc_explorer_acme;
CREATE ROW POLICY IF NOT EXISTS globex_ml_shadow
  ON soc.soc_ml_shadow_scores USING tenant_id = 'globex'
  TO soc_ai_globex, soc_explorer_globex;
