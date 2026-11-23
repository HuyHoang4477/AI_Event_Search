-- SINH TỰ ĐỘNG từ src/app/data/schema.py (phiên bản 1.0.0).
-- Đừng sửa tay file này — sửa schema.py rồi chạy:
--   python -m app.data.schema --ddl --out database/clickhouse/01_schema.sql

CREATE DATABASE IF NOT EXISTS soc;

CREATE TABLE IF NOT EXISTS soc.soc_unified_events
(

    -- Thời gian và định danh (10 cột)
    timestamp DateTime64(3, 'UTC') CODEC(DoubleDelta, ZSTD(1)),
    event_end Nullable(DateTime64(3, 'UTC')) CODEC(DoubleDelta, ZSTD(1)),
    event_id String CODEC(ZSTD(1)),
    tenant_id LowCardinality(String) DEFAULT '',
    source_system LowCardinality(String) DEFAULT '',
    event_kind LowCardinality(String) DEFAULT '',
    event_category LowCardinality(String) DEFAULT '',
    event_action LowCardinality(String) DEFAULT '',
    event_outcome LowCardinality(String) DEFAULT '',
    event_code LowCardinality(String) DEFAULT '',

    -- Nguồn quan sát (6 cột)
    observer_vendor LowCardinality(String) DEFAULT '',
    observer_product LowCardinality(String) DEFAULT '',
    observer_type LowCardinality(String) DEFAULT '',
    observer_host LowCardinality(String) DEFAULT '',
    agent_id LowCardinality(String) DEFAULT '',
    collector_id LowCardinality(String) DEFAULT '',

    -- Mạng (13 cột)
    source_ip Nullable(IPv6) CODEC(ZSTD(1)),
    destination_ip Nullable(IPv6) CODEC(ZSTD(1)),
    source_address String DEFAULT '' CODEC(ZSTD(1)),
    destination_address String DEFAULT '' CODEC(ZSTD(1)),
    source_port Nullable(UInt16) CODEC(T64, ZSTD(1)),
    destination_port Nullable(UInt16) CODEC(T64, ZSTD(1)),
    network_transport LowCardinality(String) DEFAULT '',
    network_protocol LowCardinality(String) DEFAULT '',
    network_direction LowCardinality(String) DEFAULT '',
    network_connection_state LowCardinality(String) DEFAULT '',
    network_duration Nullable(Float32) CODEC(Gorilla, ZSTD(1)),
    dns_question_name String DEFAULT '' CODEC(ZSTD(1)),
    tls_server_name String DEFAULT '' CODEC(ZSTD(1)),

    -- Lưu lượng (4 cột)
    source_bytes Nullable(UInt64) CODEC(T64, ZSTD(1)),
    destination_bytes Nullable(UInt64) CODEC(T64, ZSTD(1)),
    source_packets Nullable(UInt32) CODEC(T64, ZSTD(1)),
    destination_packets Nullable(UInt32) CODEC(T64, ZSTD(1)),

    -- Danh tính và xác thực (7 cột)
    host_name LowCardinality(String) DEFAULT '',
    user_name LowCardinality(String) DEFAULT '',
    user_domain LowCardinality(String) DEFAULT '',
    user_target_name LowCardinality(String) DEFAULT '',
    logon_type LowCardinality(String) DEFAULT '',
    auth_failure_reason LowCardinality(String) DEFAULT '',
    auth_package LowCardinality(String) DEFAULT '',

    -- Tiến trình và file (8 cột)
    process_name String DEFAULT '' CODEC(ZSTD(1)),
    process_command_line String DEFAULT '' CODEC(ZSTD(1)),
    process_pid Nullable(UInt32) CODEC(T64, ZSTD(1)),
    process_parent_name String DEFAULT '' CODEC(ZSTD(1)),
    process_parent_pid Nullable(UInt32) CODEC(T64, ZSTD(1)),
    file_path String DEFAULT '' CODEC(ZSTD(1)),
    file_hash_sha256 String DEFAULT '' CODEC(ZSTD(1)),
    registry_path String DEFAULT '' CODEC(ZSTD(1)),

    -- Web (6 cột)
    http_method LowCardinality(String) DEFAULT '',
    http_response_status_code Nullable(UInt16) CODEC(T64, ZSTD(1)),
    url_path String DEFAULT '' CODEC(ZSTD(1)),
    url_domain String DEFAULT '' CODEC(ZSTD(1)),
    url_query String DEFAULT '' CODEC(ZSTD(1)),
    user_agent String DEFAULT '' CODEC(ZSTD(1)),

    -- Phát hiện và làm giàu (3 cột)
    rule_name LowCardinality(String) DEFAULT '',
    rule_severity LowCardinality(String) DEFAULT '',
    enrich_geo_country_iso LowCardinality(String) DEFAULT '',

    -- Đám mây (2 cột)
    cloud_account_id LowCardinality(String) DEFAULT '',
    cloud_region LowCardinality(String) DEFAULT '',

    -- Mở rộng và xuất xứ (6 cột)
    message String DEFAULT '' CODEC(ZSTD(3)),
    extra_fields Map(LowCardinality(String), String),
    flow_features Map(LowCardinality(String), Float64),
    parser_version LowCardinality(String) DEFAULT '',
    mapping_rule_version UInt16 DEFAULT 1,
    ingested_at DateTime64(3, 'UTC') DEFAULT now64(3) CODEC(DoubleDelta, ZSTD(1)),
    INDEX idx_user user_name TYPE bloom_filter GRANULARITY 4,
    INDEX idx_src_ip source_ip TYPE bloom_filter GRANULARITY 4,
    INDEX idx_observer_host observer_host TYPE bloom_filter GRANULARITY 4,
    INDEX idx_dst_port destination_port TYPE set(256) GRANULARITY 4,
    INDEX idx_msg message TYPE tokenbf_v1(8192, 3, 0) GRANULARITY 4
)
ENGINE = MergeTree
PARTITION BY (tenant_id, source_system, toYYYYMM(timestamp))
ORDER BY (event_category, timestamp, event_id)
SETTINGS index_granularity = 8192;
