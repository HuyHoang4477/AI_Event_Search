-- database/clickhouse/init.sql
-- Bảng network_traffic khớp 1:1 với dictionary/cicids_dict.json

CREATE DATABASE IF NOT EXISTS cic_ids;

CREATE TABLE IF NOT EXISTS cic_ids.network_traffic
(
    `timestamp`                  DateTime,
    `source.ip`                  String,
    `source.port`                Int32,
    `source.packets`             Int64,
    `source.bytes`               Int64,
    `destination.ip`             String,
    `destination.port`           Int32,
    `destination.packets`        Int64,
    `destination.bytes`          Int64,
    `network.transport`          LowCardinality(String),
    `event.duration`             Int64,
    `cic.flow.bytes_per_sec`     Float64,
    `cic.flow.packets_per_sec`   Float64,
    `cic.tcp.syn_count`          Int32,
    `cic.tcp.ack_count`          Int32,
    `cic.tcp.fin_count`          Int32,
    `cic.tcp.rst_count`          Int32,
    `attack.label`               LowCardinality(String)
)
ENGINE = MergeTree()
PARTITION BY toYYYYMM(`timestamp`)
ORDER BY (`timestamp`, `source.ip`, `destination.ip`)
SETTINGS index_granularity = 8192;

-- Gợi ý index phụ (bloom filter) cho các cột hay dùng WHERE dạng IP/label,
-- giúp query nhanh hơn khi dataset lớn (CIC-IDS gốc ~2.8 triệu dòng).
ALTER TABLE cic_ids.network_traffic
    ADD INDEX IF NOT EXISTS idx_src_ip (`source.ip`) TYPE bloom_filter GRANULARITY 4;

ALTER TABLE cic_ids.network_traffic
    ADD INDEX IF NOT EXISTS idx_dst_ip (`destination.ip`) TYPE bloom_filter GRANULARITY 4;

ALTER TABLE cic_ids.network_traffic
    ADD INDEX IF NOT EXISTS idx_attack_label (`attack.label`) TYPE bloom_filter GRANULARITY 4;