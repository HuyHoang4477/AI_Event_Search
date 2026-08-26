CREATE DATABASE IF NOT EXISTS soc;

CREATE TABLE IF NOT EXISTS soc.soc_unified_events
(
    -- ============================================================
    -- 1. TIME & EVENT IDENTITY
    -- ============================================================

    timestamp DateTime64(3)
        CODEC(DoubleDelta, ZSTD(1)),

    event_id String
        CODEC(ZSTD(1)),

    event_kind LowCardinality(String),

    event_category LowCardinality(String),

    event_outcome LowCardinality(Nullable(String)),


    -- ============================================================
    -- 2. OBSERVER / LOG SOURCE
    -- ============================================================

    observer_vendor LowCardinality(Nullable(String)),

    observer_product LowCardinality(Nullable(String)),

    observer_type LowCardinality(Nullable(String)),


    -- ============================================================
    -- 3. NETWORK
    -- ============================================================

    source_ip Nullable(IPv4)
        CODEC(ZSTD(1)),

    destination_ip Nullable(IPv4)
        CODEC(ZSTD(1)),

    source_port Nullable(UInt16)
        CODEC(T64, ZSTD(1)),

    destination_port Nullable(UInt16)
        CODEC(T64, ZSTD(1)),

    network_protocol LowCardinality(Nullable(String)),

    network_transport LowCardinality(Nullable(String)),

    network_direction LowCardinality(Nullable(String)),


    -- ============================================================
    -- 4. NETWORK TRAFFIC
    -- ============================================================

    network_duration Nullable(Float32)
        CODEC(Gorilla, ZSTD(1)),

    source_bytes Nullable(UInt64)
        CODEC(T64, ZSTD(1)),

    destination_bytes Nullable(UInt64)
        CODEC(T64, ZSTD(1)),

    source_packets Nullable(UInt32)
        CODEC(T64, ZSTD(1)),

    destination_packets Nullable(UInt32)
        CODEC(T64, ZSTD(1)),


    -- ============================================================
    -- 5. HOST / PROCESS / FILE
    -- ============================================================

    user_name LowCardinality(Nullable(String)),

    process_name Nullable(String)
        CODEC(ZSTD(1)),

    process_pid Nullable(UInt32)
        CODEC(T64, ZSTD(1)),

    process_parent_name Nullable(String)
        CODEC(ZSTD(1)),

    file_path Nullable(String)
        CODEC(ZSTD(1)),

    file_hash_md5 Nullable(String)
        CODEC(ZSTD(1)),


    -- ============================================================
    -- 6. WEB / APPLICATION
    -- ============================================================

    http_method LowCardinality(Nullable(String)),

    http_response_status_code Nullable(UInt16)
        CODEC(T64, ZSTD(1)),

    url_domain Nullable(String)
        CODEC(ZSTD(1)),


    -- ============================================================
    -- 7. AI / DETECTION / ENRICHMENT
    -- ============================================================

    ai_is_anomaly Nullable(UInt8)
        CODEC(T64, ZSTD(1)),

    ai_score Nullable(Float32)
        CODEC(Gorilla, ZSTD(1)),

    rule_name Nullable(String)
        CODEC(ZSTD(1)),

    enrich_geo_country_iso LowCardinality(Nullable(String)),


    -- ============================================================
    -- 8. RAW EVENT
    -- ============================================================

    message String
        CODEC(ZSTD(3)),


    -- ============================================================
    -- 9. INGESTION METADATA
    -- ============================================================

    ingested_at DateTime64(3)
        DEFAULT now64(3)
        CODEC(DoubleDelta, ZSTD(1)),

    raw_source LowCardinality(Nullable(String)),

    parser_version LowCardinality(Nullable(String))
)
ENGINE = MergeTree
PARTITION BY toYYYYMM(timestamp)
ORDER BY
(
    timestamp,
    event_category,
    -- observer_product,
    -- source_ip
)
SETTINGS index_granularity = 8192;