-- Extend soc.soc_ml_shadow_scores for multi-technique MITRE ATT&CK models
-- imported from notebooks/split/ (T1046, T1110, T1078).
-- Idempotent: safe to re-run via app.data.auto_migrate on every startup.

ALTER TABLE soc.soc_ml_shadow_scores
    ADD COLUMN IF NOT EXISTS technique_id LowCardinality(String) DEFAULT '' AFTER detection_domain;

ALTER TABLE soc.soc_ml_shadow_scores
    ADD COLUMN IF NOT EXISTS guardrail_passed UInt8 DEFAULT 1 AFTER would_alert;

ALTER TABLE soc.soc_ml_shadow_scores
    ADD COLUMN IF NOT EXISTS scoring_mode LowCardinality(String) DEFAULT 'shadow' AFTER guardrail_passed;

ALTER TABLE soc.soc_ml_shadow_scores
    ADD COLUMN IF NOT EXISTS severity LowCardinality(String) DEFAULT '' AFTER threshold;
