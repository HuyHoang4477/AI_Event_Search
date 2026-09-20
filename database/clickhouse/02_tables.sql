-- Cac bang phu cua ClickHouse (muc 2D cua ke hoach).
-- Bang chinh soc_unified_events nam o 01_schema.sql (sinh tu schema.py).

-- ══════════════════════════════════════════════════════════════════════
-- 1. BAN GHI GOC — tach rieng de cach ly (muc 2B.4)
-- ══════════════════════════════════════════════════════════════════════
-- Tach ra duoc hai thu:
--   a) bang chinh nhe di 60-80% nen quet nhanh hon han
--   b) ranh gioi bao mat thanh ranh gioi VAT LY: tai khoan soc_ai_* khong duoc
--      cap quyen doc bang nay, nen "AI khong doc duoc log tho" la phat bieu
--      chung minh duoc bang mot lenh, khong phai bang niem tin vao code.
CREATE TABLE IF NOT EXISTS soc.event_raw
(
    event_id      String,
    tenant_id     LowCardinality(String),
    source_system LowCardinality(String),
    timestamp     DateTime64(3, 'UTC'),
    raw_source    String CODEC(ZSTD(3))
)
ENGINE = MergeTree
PARTITION BY (tenant_id, source_system, toYYYYMM(timestamp))
ORDER BY event_id
SETTINGS index_granularity = 8192;

-- ══════════════════════════════════════════════════════════════════════
-- 2. KHU KHAM PHA — file vua tai len, chua chuan hoa (muc 2E)
-- ══════════════════════════════════════════════════════════════════════
-- Chi con nguoi truy van (tai khoan soc_explorer_*). AI KHONG duoc cap quyen:
-- du lieu o day chua co danh muc cot, chua co kieu, nen khong cuong che duoc
-- luat "chi tra ve so tong hop".
CREATE TABLE IF NOT EXISTS soc.raw_staging
(
    upload_id    String,
    tenant_id    LowCardinality(String),
    file_name    String,
    line_number  UInt64,
    raw_line     String CODEC(ZSTD(3)),
    -- JSONL/CSV duoc tach san key-value ngay luc tai len, nho vay truy van duoc
    -- bang parsed['TargetUserName'] ma khong can viet quy tac anh xa truoc.
    parsed       Map(LowCardinality(String), String) CODEC(ZSTD(1)),
    uploaded_at  DateTime DEFAULT now()
)
ENGINE = MergeTree
PARTITION BY (tenant_id, upload_id)
ORDER BY (upload_id, line_number)
TTL uploaded_at + INTERVAL 7 DAY DELETE   -- khu tam, tu don
SETTINGS index_granularity = 8192;

-- ══════════════════════════════════════════════════════════════════════
-- 3. DAP AN CHAM DIEM — bang rieng, KHONG cap quyen cho bat ky ai ngoai admin
-- ══════════════════════════════════════════════════════════════════════
-- De bang rieng thay vi gan co "restricted" trong danh muc, vi gan co roi dan
-- AI dung dung la khong phai mot bien phap bao ve. Bang rieng cho 4 lop chan
-- doc lap: vang mat khoi danh muc, vang mat khoi enum bang cua phieu truy van,
-- bi bo kiem duyet chan, va khong duoc GRANT.
CREATE TABLE IF NOT EXISTS soc.eval_ground_truth
(
    event_id           String,
    tenant_id          LowCardinality(String),
    gt_is_attack       UInt8,
    gt_attack_category LowCardinality(String),
    gt_mitre_technique LowCardinality(String),
    gt_source          LowCardinality(String)
)
ENGINE = MergeTree
ORDER BY event_id
SETTINGS index_granularity = 8192;

-- ══════════════════════════════════════════════════════════════════════
-- 4. TU DIEN TRA CUU
-- ══════════════════════════════════════════════════════════════════════
CREATE TABLE IF NOT EXISTS soc.port_service
(
    port UInt16,
    name String
)
ENGINE = MergeTree ORDER BY port;
