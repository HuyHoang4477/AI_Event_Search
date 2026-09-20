-- Kho vận hành (mục 2B + 2C của kế hoạch).
--
-- Vì sao KHÔNG để chung ClickHouse — bốn lý do kỹ thuật, không phải sở thích:
--   1. ClickHouse không có UPDATE đúng nghĩa. ALTER ... UPDATE ghi lại cả khối
--      dữ liệu. Một lượt điều tra đi qua 8 bước = 8 lần ghi lại khối.
--   2. Không có giao dịch. Duyệt một truy vấn cần ghi đồng thời 4 thứ, hoặc
--      cùng thành công hoặc cùng hỏng.
--   3. Không có ràng buộc khoá. ReplacingMergeTree chỉ gộp trùng khi chạy gộp
--      ngầm, nên SELECT có thể trả về CẢ trạng thái cũ lẫn mới. Với một máy
--      trạng thái thì đó là lỗi đúng nghĩa.
--   4. Khác bản chất: ghi nhỏ liên tục, đọc theo khoá.
--
-- Chạy: python -m app.db.migrate

-- ══════════════════════════════════════════════════════════════════════
-- 1. KHÁCH HÀNG VÀ NGƯỜI DÙNG
-- ══════════════════════════════════════════════════════════════════════
CREATE TABLE IF NOT EXISTS tenants (
    id           TEXT PRIMARY KEY,
    name         TEXT NOT NULL,
    status       TEXT NOT NULL DEFAULT 'active'
                 CHECK (status IN ('active', 'suspended')),
    created_at   TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS users (
    id           BIGSERIAL PRIMARY KEY,
    tenant_id    TEXT NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    email        TEXT NOT NULL,
    display_name TEXT NOT NULL DEFAULT '',
    role         TEXT NOT NULL DEFAULT 'analyst'
                 CHECK (role IN ('analyst', 'senior_analyst', 'admin')),
    created_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (tenant_id, email)
);

-- ══════════════════════════════════════════════════════════════════════
-- 2. NGUỒN DỮ LIỆU VÀ QUY TẮC ÁNH XẠ  (mục 3B)
-- ══════════════════════════════════════════════════════════════════════
CREATE TABLE IF NOT EXISTS data_sources (
    id            BIGSERIAL PRIMARY KEY,
    tenant_id     TEXT NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    source_key    TEXT NOT NULL,            -- khớp cột source_system ở ClickHouse
    display_name  TEXT NOT NULL,
    format        TEXT NOT NULL
                  CHECK (format IN ('text', 'jsonl', 'csv', 'tsv', 'evtx')),
    status        TEXT NOT NULL DEFAULT 'draft'
                  CHECK (status IN ('draft', 'testing', 'active', 'disabled')),
    created_by    BIGINT REFERENCES users(id),
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (tenant_id, source_key)
);

CREATE TABLE IF NOT EXISTS mapping_rules (
    id            BIGSERIAL PRIMARY KEY,
    source_id     BIGINT NOT NULL REFERENCES data_sources(id) ON DELETE CASCADE,
    version       INT    NOT NULL,
    yaml_content  TEXT   NOT NULL,
    yaml_hash     TEXT   NOT NULL,          -- sha256, để phát hiện đổi nội dung
    status        TEXT   NOT NULL DEFAULT 'proposed'
                  CHECK (status IN ('proposed', 'approved', 'superseded', 'rejected')),
    -- Phân biệt 'ai:gpt-4o-mini' với 'user:12' để đo được "AI đề xuất ánh xạ
    -- đúng bao nhiêu phần trăm" (mục 10 của kế hoạch).
    proposed_by   TEXT,
    approved_by   BIGINT REFERENCES users(id),
    approved_at   TIMESTAMPTZ,
    note          TEXT NOT NULL DEFAULT '',
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (source_id, version)
);

-- Mỗi nguồn chỉ có TỐI ĐA MỘT quy tắc đang hiệu lực.
-- Đây chính là loại ràng buộc ClickHouse không làm được — ví dụ cụ thể cho
-- câu hỏi "vì sao phải tách hai cơ sở dữ liệu".
CREATE UNIQUE INDEX IF NOT EXISTS one_approved_rule_per_source
    ON mapping_rules (source_id) WHERE status = 'approved';

-- ══════════════════════════════════════════════════════════════════════
-- 3. NƠI GỬI LOG  (mục 2H.3) — một quy tắc ánh xạ, N nơi gửi
-- ══════════════════════════════════════════════════════════════════════
-- 50 máy chủ Linux cùng sinh auth.log thì dùng CHUNG một file YAML; thêm máy
-- thứ 51 là thêm một dòng ở đây. Chi phí thêm một máy là O(1).
CREATE TABLE IF NOT EXISTS collectors (
    id             BIGSERIAL PRIMARY KEY,
    tenant_id      TEXT   NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    source_id      BIGINT NOT NULL REFERENCES data_sources(id) ON DELETE CASCADE,
    collector_key  TEXT   NOT NULL,          -- 'mail-01:/var/log/auth.log'
    host_name      TEXT   NOT NULL DEFAULT '',
    observer_host  TEXT   NOT NULL DEFAULT '',
    agent_id       TEXT   NOT NULL DEFAULT '',
    ingest_method  TEXT   NOT NULL
                   CHECK (ingest_method IN ('file', 'agent', 'api', 'upload')),
    status         TEXT   NOT NULL DEFAULT 'active'
                   CHECK (status IN ('active', 'paused', 'silent', 'disabled')),
    -- Theo dõi sức khoẻ: một máy chủ đột ngột ngừng gửi log LÀ một cảnh báo
    -- an ninh (T1562.001 Impair Defenses), không phải sự cố vận hành.
    last_event_at  TIMESTAMPTZ,
    last_seen_at   TIMESTAMPTZ,
    events_total   BIGINT NOT NULL DEFAULT 0,
    expected_interval_sec INT,
    created_at     TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (tenant_id, source_id, collector_key)
);
CREATE INDEX IF NOT EXISTS collectors_tenant_status ON collectors (tenant_id, status);

-- ══════════════════════════════════════════════════════════════════════
-- 4. LỊCH SỬ NẠP DỮ LIỆU VÀ CHẤT LƯỢNG
-- ══════════════════════════════════════════════════════════════════════
CREATE TABLE IF NOT EXISTS ingest_jobs (
    id              BIGSERIAL PRIMARY KEY,
    tenant_id       TEXT   NOT NULL REFERENCES tenants(id),
    source_id       BIGINT NOT NULL REFERENCES data_sources(id),
    mapping_rule_id BIGINT REFERENCES mapping_rules(id),
    collector_id    BIGINT REFERENCES collectors(id),
    input_path      TEXT   NOT NULL,
    layer           TEXT   NOT NULL
                    CHECK (layer IN ('bronze', 'silver', 'clickhouse')),
    rows_in         BIGINT NOT NULL DEFAULT 0,
    rows_out        BIGINT NOT NULL DEFAULT 0,
    rows_unparsed   BIGINT NOT NULL DEFAULT 0,
    parse_rate      NUMERIC(5, 4),
    status          TEXT   NOT NULL DEFAULT 'running'
                    CHECK (status IN ('running', 'success', 'failed')),
    error           TEXT   NOT NULL DEFAULT '',
    started_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    finished_at     TIMESTAMPTZ
);
CREATE INDEX IF NOT EXISTS ingest_jobs_tenant_time
    ON ingest_jobs (tenant_id, started_at DESC);

CREATE TABLE IF NOT EXISTS dq_results (
    id           BIGSERIAL PRIMARY KEY,
    job_id       BIGINT NOT NULL REFERENCES ingest_jobs(id) ON DELETE CASCADE,
    check_name   TEXT   NOT NULL,
    column_name  TEXT   NOT NULL DEFAULT '',
    severity     TEXT   NOT NULL CHECK (severity IN ('info', 'warn', 'error')),
    passed       BOOLEAN NOT NULL,
    observed     DOUBLE PRECISION,
    threshold    DOUBLE PRECISION,
    detail       TEXT   NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS dq_results_job ON dq_results (job_id, passed);

-- ══════════════════════════════════════════════════════════════════════
-- 5. HỘI THOẠI ĐA LƯỢT VÀ MÁY TRẠNG THÁI CHỜ DUYỆT  (mục 8B)
-- ══════════════════════════════════════════════════════════════════════
CREATE TABLE IF NOT EXISTS chat_sessions (
    id          UUID PRIMARY KEY,
    tenant_id   TEXT   NOT NULL REFERENCES tenants(id),
    user_id     BIGINT NOT NULL REFERENCES users(id),
    title       TEXT   NOT NULL DEFAULT '',
    -- Ngữ cảnh mang theo giữa các lượt: 5 lượt gần nhất, tối đa 3 dòng kết quả
    -- mỗi lượt, danh sách thực thể đã nhắc tới. CHỈ được dựng từ số liệu đã
    -- tổng hợp — có test khẳng định kích thước dưới 8KB và không chứa cột
    -- message hay raw_source. Không có trần thì đa lượt thành đường rò rỉ chậm.
    context_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    turn_count   INT   NOT NULL DEFAULT 0,
    created_at   TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS chat_sessions_tenant_user
    ON chat_sessions (tenant_id, user_id, created_at DESC);

CREATE TABLE IF NOT EXISTS runs (
    id               UUID PRIMARY KEY,
    session_id       UUID   NOT NULL REFERENCES chat_sessions(id) ON DELETE CASCADE,
    tenant_id        TEXT   NOT NULL REFERENCES tenants(id),
    -- Lượt hỏi lại cho rõ: lượt sau trỏ về lượt trước để ghép hai câu thành
    -- một phiếu hoàn chỉnh (mục 8B.5).
    parent_run_id    UUID   REFERENCES runs(id),
    turn_index       INT    NOT NULL DEFAULT 1,

    prompt           TEXT   NOT NULL,
    language         TEXT   NOT NULL DEFAULT 'vi',
    status           TEXT   NOT NULL DEFAULT 'planning'
                     CHECK (status IN ('planning', 'awaiting_approval', 'executing',
                                       'analyzing', 'done', 'failed', 'rejected',
                                       'needs_clarification')),

    ir_json          JSONB,
    sql_generated    TEXT,
    guardrail_json   JSONB,
    plan_attempts    INT    NOT NULL DEFAULT 0,
    clarification_q  TEXT,

    approved_by      BIGINT REFERENCES users(id),
    approved_at      TIMESTAMPTZ,
    edited_sql       TEXT,
    reject_reason    TEXT,

    -- CHỈ được chứa số liệu đã tổng hợp. Đây là nơi dễ vô tình lưu dòng log
    -- thô nhất, nên có test riêng canh việc này.
    result_json      JSONB,
    chart_json       JSONB,
    assessment_json  JSONB,

    llm_provider     TEXT   NOT NULL DEFAULT '',
    llm_model        TEXT   NOT NULL DEFAULT '',
    total_tokens     INT    NOT NULL DEFAULT 0,
    error            TEXT   NOT NULL DEFAULT '',
    created_at       TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at       TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS runs_session ON runs (session_id, turn_index);
CREATE INDEX IF NOT EXISTS runs_tenant_status ON runs (tenant_id, status);

CREATE TABLE IF NOT EXISTS run_steps (
    id          BIGSERIAL PRIMARY KEY,
    run_id      UUID NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
    seq         INT  NOT NULL,
    node_name   TEXT NOT NULL,
    ok          BOOLEAN NOT NULL,
    duration_ms INT  NOT NULL DEFAULT 0,
    detail      TEXT NOT NULL DEFAULT '',
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (run_id, seq)
);

CREATE TABLE IF NOT EXISTS tool_calls (
    id          BIGSERIAL PRIMARY KEY,
    run_id      UUID NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
    seq         INT  NOT NULL,
    agent       TEXT NOT NULL CHECK (agent IN ('data', 'security')),
    tool_name   TEXT NOT NULL,
    args_json   JSONB NOT NULL,
    ok          BOOLEAN NOT NULL,
    error_code  TEXT NOT NULL DEFAULT '',
    duration_ms INT  NOT NULL DEFAULT 0,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (run_id, seq)
);

-- ══════════════════════════════════════════════════════════════════════
-- 6. NHẬT KÝ KIỂM TOÁN  (hạng mục giao nộp của đề tài)
-- ══════════════════════════════════════════════════════════════════════
CREATE TABLE IF NOT EXISTS audit_log (
    id                BIGSERIAL PRIMARY KEY,
    tenant_id         TEXT   NOT NULL,
    user_id           BIGINT,
    run_id            UUID,
    action            TEXT   NOT NULL,
    prompt            TEXT   NOT NULL DEFAULT '',
    -- Lưu câu SQL SAU chuẩn hoá, tức đúng chuỗi đã gửi cho ClickHouse, không
    -- phải chuỗi AI sinh ra trước kiểm duyệt. Lưu chuỗi trước kiểm duyệt thì
    -- nhật ký sai lệch ngay tại chỗ nó cần chính xác nhất.
    sql_executed      TEXT   NOT NULL DEFAULT '',
    guardrail_verdict TEXT   NOT NULL DEFAULT '',
    row_count         INT,
    latency_ms        INT,
    client_ip         INET,
    created_at        TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS audit_log_tenant_time
    ON audit_log (tenant_id, created_at DESC);
CREATE INDEX IF NOT EXISTS audit_log_run ON audit_log (run_id);

-- ══════════════════════════════════════════════════════════════════════
-- 7. KHU KHÁM PHÁ  (mục 2E)
-- ══════════════════════════════════════════════════════════════════════
CREATE TABLE IF NOT EXISTS uploads (
    id              UUID PRIMARY KEY,
    tenant_id       TEXT   NOT NULL REFERENCES tenants(id),
    user_id         BIGINT NOT NULL REFERENCES users(id),
    file_name       TEXT   NOT NULL,
    size_bytes      BIGINT NOT NULL,
    detected_format TEXT   NOT NULL DEFAULT '',
    line_count      BIGINT NOT NULL DEFAULT 0,
    inferred_schema JSONB,
    status          TEXT   NOT NULL DEFAULT 'staged'
                    CHECK (status IN ('staged', 'promoted', 'expired')),
    expires_at      TIMESTAMPTZ NOT NULL,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- ══════════════════════════════════════════════════════════════════════
-- 8. DỮ LIỆU KHỞI TẠO — hai khách hàng demo, khớp với dữ liệu ClickHouse
-- ══════════════════════════════════════════════════════════════════════
INSERT INTO tenants (id, name) VALUES
    ('acme',   'Công ty ACME'),
    ('globex', 'Tập đoàn Globex')
ON CONFLICT (id) DO NOTHING;

INSERT INTO users (tenant_id, email, display_name, role) VALUES
    ('acme',   'analyst@acme.vn',    'Chuyên viên SOC ACME',   'analyst'),
    ('acme',   'lead@acme.vn',       'Trưởng ca ACME',         'senior_analyst'),
    ('globex', 'analyst@globex.com', 'Chuyên viên SOC Globex', 'analyst')
ON CONFLICT (tenant_id, email) DO NOTHING;
