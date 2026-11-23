-- B12 (docs/plan_ingestion_v2.md mục 13): thêm 6 cột và đổi IP sang IPv6.
--
-- Chạy nhiều lần vô hại; trên CSDL mới (01_schema.sql đã có sẵn mọi thứ) thì
-- không làm gì. CSDL đang chạy: dùng scripts/migrate_b12.py — nó chạy file này,
-- rồi DỰNG LẠI ba bảng gold (khoá sắp xếp có source_ip nên không ALTER được
-- kiểu, phải tạo lại và nạp bù từ bảng chính) và view ECS.
--
-- Thứ tự quan trọng: phải gỡ các MATERIALIZED VIEW mv_* TRƯỚC khi đổi kiểu
-- (chúng đọc source_ip để ghi vào bảng gold kiểu IPv4) — migrate_b12.py làm việc đó.

ALTER TABLE soc.soc_unified_events
    ADD COLUMN IF NOT EXISTS dns_question_name String DEFAULT '' CODEC(ZSTD(1))
        AFTER network_duration;
ALTER TABLE soc.soc_unified_events
    ADD COLUMN IF NOT EXISTS tls_server_name String DEFAULT '' CODEC(ZSTD(1))
        AFTER dns_question_name;
ALTER TABLE soc.soc_unified_events
    ADD COLUMN IF NOT EXISTS user_target_name LowCardinality(String) DEFAULT ''
        AFTER user_domain;
ALTER TABLE soc.soc_unified_events
    ADD COLUMN IF NOT EXISTS registry_path String DEFAULT '' CODEC(ZSTD(1))
        AFTER file_hash_sha256;
ALTER TABLE soc.soc_unified_events
    ADD COLUMN IF NOT EXISTS cloud_account_id LowCardinality(String) DEFAULT ''
        AFTER enrich_geo_country_iso;
ALTER TABLE soc.soc_unified_events
    ADD COLUMN IF NOT EXISTS cloud_region LowCardinality(String) DEFAULT ''
        AFTER cloud_account_id;

-- IPv4 -> IPv6: ClickHouse tự đổi 10.0.0.5 thành ::ffff:10.0.0.5. Chỉ mục
-- bloom_filter idx_src_ip được giữ (đã kiểm trên ClickHouse 26.7).
-- Đã là IPv6 thì lệnh là no-op.
ALTER TABLE soc.soc_unified_events
    MODIFY COLUMN source_ip Nullable(IPv6) CODEC(ZSTD(1));
ALTER TABLE soc.soc_unified_events
    MODIFY COLUMN destination_ip Nullable(IPv6) CODEC(ZSTD(1));

-- Dữ liệu nạp trước B12: IPv6 thật đã bị NULL ở cột IP nhưng còn nguyên ở
-- source_address/destination_address (B1) — lấp lại.
ALTER TABLE soc.soc_unified_events
    UPDATE source_ip = toIPv6OrNull(source_address)
    WHERE source_ip IS NULL AND source_address != '';
ALTER TABLE soc.soc_unified_events
    UPDATE destination_ip = toIPv6OrNull(destination_address)
    WHERE destination_ip IS NULL AND destination_address != '';
