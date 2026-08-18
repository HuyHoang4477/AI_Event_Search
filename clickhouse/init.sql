CREATE TABLE IF NOT EXISTS soc.events
(
    event_id UUID DEFAULT generateUUIDv4(),

    `@timestamp` DateTime64(3),

    event_dataset LowCardinality(String),
    event_category LowCardinality(String),
    event_action LowCardinality(String),

    event_severity UInt8,

    source_ip IPv4,
    destination_ip IPv4,

    source_port UInt16,
    destination_port UInt16,

    user_name LowCardinality(String),
    host_name LowCardinality(String),

    process_name String,
    process_command_line String,

    message String,

    raw String
)
ENGINE = MergeTree
PARTITION BY toYYYYMMDD(`@timestamp`)
ORDER BY (
    event_dataset,
    host_name,
    `@timestamp`
)
TTL toDateTime(`@timestamp`) + INTERVAL 180 DAY;