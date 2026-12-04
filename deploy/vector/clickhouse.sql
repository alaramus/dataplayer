-- The table sinks/clickhouse.yaml writes to (D539); Vector does not make it.
-- Rename `logs` and `dataplayer_logs` to LOG_SHIP_DATABASE and LOG_SHIP_TARGET,
-- and set the TTL to how long entries should stay.

CREATE DATABASE IF NOT EXISTS logs;

CREATE TABLE IF NOT EXISTS logs.dataplayer_logs
(
    time      DateTime64(6, 'UTC'),
    instance  LowCardinality(String),
    host      LowCardinality(String),
    process   LowCardinality(String),
    level     LowCardinality(String),
    logger    LowCardinality(String),
    message   String CODEC(ZSTD(3)),
    -- Empty unless the entry is a failure somebody was shown (`· ref K7Q3PD`).
    ref       String DEFAULT '',
    -- Method and path, without the query string; empty outside a request.
    request   String DEFAULT '',
    -- The traceback, when the entry carries one.
    exception String DEFAULT '' CODEC(ZSTD(3)),
    INDEX ref_lookup ref TYPE bloom_filter GRANULARITY 4
)
ENGINE = MergeTree
PARTITION BY toDate(time)
ORDER BY (instance, process, time)
TTL toDateTime(time) + INTERVAL 30 DAY
SETTINGS ttl_only_drop_parts = 1;
