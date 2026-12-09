-- ══════════════════════════════════════════════════════════════════════
-- 014 — Bảng lưu lịch sử & snapshot Báo cáo Điều tra / Tổng quan SOC
-- ══════════════════════════════════════════════════════════════════════
-- Lưu payload_json bất biến tại thời điểm xuất cùng content_sha256 để
-- đảm bảo khả năng kiểm chứng, tải lại nhiều định dạng (PDF/MD/JSON)
-- mà không cần gọi lại LLM hay truy vấn lại dữ liệu lịch sử.

CREATE TABLE IF NOT EXISTS soc_reports (
    id                UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id         TEXT NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    created_by        BIGINT REFERENCES users(id) ON DELETE SET NULL,
    report_type       TEXT NOT NULL
                      CHECK (report_type IN ('investigation', 'dashboard_summary')),
    source_run_id     UUID REFERENCES runs(id) ON DELETE SET NULL,
    source_session_id UUID REFERENCES chat_sessions(id) ON DELETE SET NULL,
    title             TEXT NOT NULL,
    filters_json      JSONB NOT NULL DEFAULT '{}'::jsonb,
    payload_json      JSONB NOT NULL,
    content_sha256    TEXT NOT NULL,
    created_at        TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS soc_reports_tenant_time
    ON soc_reports (tenant_id, created_at DESC);
CREATE INDEX IF NOT EXISTS soc_reports_run
    ON soc_reports (source_run_id) WHERE source_run_id IS NOT NULL;
