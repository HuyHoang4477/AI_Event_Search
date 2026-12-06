"""Batch Network scoring for the isolated AES shadow path."""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import math
import re
import uuid

from app.config import settings
from app.ml.registry import NETWORK_FEATURES, load_network_shadow_model

_TENANT_RE = re.compile(r"^[a-z][a-z0-9_-]{0,99}$")
_SOURCE_RE = re.compile(r"^[A-Za-z0-9_.-]{1,64}$")
_QUERY_COLUMNS = (
    "tenant_id, source_system, source_ip, destination_ip, window_start, window_end, "
    "event_ids, connection_count, unique_dst_ports, connections_per_second, "
    "failed_connection_ratio, total_source_bytes, total_destination_bytes, "
    "avg_source_bytes, std_source_bytes, mean_duration, std_duration, "
    "dst_port_diversity, dominant_dst_port"
)


def _utc(value: dt.datetime) -> dt.datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=dt.timezone.utc)
    return value.astimezone(dt.timezone.utc)


def _ch_time(value: dt.datetime) -> str:
    return _utc(value).strftime("%Y-%m-%d %H:%M:%S.%f")[:-3]


def _lit(value: str) -> str:
    return value.replace("\\", "\\\\").replace("'", "''")


def network_features_sql(tenant: str, start: dt.datetime, end: dt.datetime,
                         *, source_system: str | None, limit: int) -> str:
    """Build a bounded aggregate query; no message/command/raw text is read."""
    if not _TENANT_RE.fullmatch(tenant):
        raise ValueError("tenant không hợp lệ")
    if end <= start:
        raise ValueError("end phải sau start")
    if source_system and not _SOURCE_RE.fullmatch(source_system):
        raise ValueError("source_system không hợp lệ")
    if not 1 <= limit <= settings.ml_shadow_max_windows_per_run:
        raise ValueError("limit vượt ML_SHADOW_MAX_WINDOWS_PER_RUN")

    source_filter = (
        f" AND source_system = '{_lit(source_system)}'" if source_system else ""
    )
    return f"""
WITH
base AS (
    SELECT tenant_id, source_system, toString(source_ip) AS source_ip,
           toString(destination_ip) AS destination_ip,
           toStartOfInterval(timestamp, INTERVAL 30 SECOND) AS window_start,
           ifNull(destination_port, 0) AS destination_port,
           toFloat64(ifNull(source_bytes, 0)) AS source_bytes,
           toFloat64(ifNull(destination_bytes, 0)) AS destination_bytes,
           toFloat64(ifNull(network_duration, 0)) AS network_duration,
           upper(event_outcome) AS event_outcome,
           event_id
    FROM soc.soc_unified_events
    WHERE tenant_id = '{_lit(tenant)}'
      AND event_category = 'network'
      AND source_ip IS NOT NULL
      AND timestamp >= toDateTime64('{_ch_time(start)}', 3, 'UTC')
      AND timestamp <  toDateTime64('{_ch_time(end)}', 3, 'UTC'){source_filter}
),
port_counts AS (
    SELECT tenant_id, source_system, source_ip, destination_ip, window_start,
           destination_port, count() AS port_count
    FROM base
    GROUP BY tenant_id, source_system, source_ip, destination_ip,
             window_start, destination_port
),
dominant AS (
    SELECT tenant_id, source_system, source_ip, destination_ip, window_start,
           argMax(destination_port, port_count) AS dominant_dst_port
    FROM port_counts
    GROUP BY tenant_id, source_system, source_ip, destination_ip, window_start
),
aggregated AS (
    SELECT tenant_id, source_system, source_ip, destination_ip, window_start,
           count() AS connection_count,
           uniqExact(destination_port) AS unique_dst_ports,
           count() / 30.0 AS connections_per_second,
           countIf(event_outcome != 'SUCCESS') / count() AS failed_connection_ratio,
           sum(source_bytes) AS total_source_bytes,
           sum(destination_bytes) AS total_destination_bytes,
           avg(source_bytes) AS avg_source_bytes,
           stddevSamp(source_bytes) AS std_source_bytes,
           avg(network_duration) AS mean_duration,
           stddevSamp(network_duration) AS std_duration,
           uniqExact(destination_port) / (count() + 0.000001) AS dst_port_diversity,
           arraySlice(groupArray(event_id), 1, 25) AS event_ids
    FROM base
    GROUP BY tenant_id, source_system, source_ip, destination_ip, window_start
)
SELECT a.tenant_id, a.source_system, a.source_ip, a.destination_ip,
       a.window_start, a.window_start + INTERVAL 30 SECOND AS window_end,
       a.event_ids, a.connection_count, a.unique_dst_ports,
       a.connections_per_second, a.failed_connection_ratio,
       a.total_source_bytes, a.total_destination_bytes, a.avg_source_bytes,
       ifNull(a.std_source_bytes, 0.0) AS std_source_bytes,
       a.mean_duration, ifNull(a.std_duration, 0.0) AS std_duration,
       a.dst_port_diversity, d.dominant_dst_port
FROM aggregated AS a
INNER JOIN dominant AS d USING
    (tenant_id, source_system, source_ip, destination_ip, window_start)
ORDER BY a.window_start, a.source_ip, a.destination_ip
LIMIT {int(limit)}
""".strip()


def score_network_shadow(tenant: str, start: dt.datetime, end: dt.datetime,
                         *, source_system: str | None, reader, writer,
                         limit: int | None = None) -> dict:
    """Score bounded 30-second windows and persist every score for shadow review."""
    if not settings.ml_shadow_enabled:
        raise RuntimeError("ML shadow đang tắt; đặt ML_SHADOW_ENABLED=true")
    limit = limit or settings.ml_shadow_max_windows_per_run
    bundle = load_network_shadow_model()
    sql = network_features_sql(
        tenant, start, end, source_system=source_system, limit=limit
    )
    result = reader.query(sql)
    records = [dict(zip(result.column_names, row)) for row in result.result_rows]
    if not records:
        return {"run_id": str(uuid.uuid4()), "windows_scored": 0,
                "would_alert": 0, "truncated": False,
                "model_version": bundle.metadata["model_version"]}

    import pandas as pd

    feature_rows = []
    for row in records:
        values = {}
        for name in NETWORK_FEATURES:
            value = float(row.get(name) or 0.0)
            values[name] = value if math.isfinite(value) else 0.0
        feature_rows.append(values)
    x = pd.DataFrame(feature_rows, columns=NETWORK_FEATURES)
    scores = bundle.model.predict_proba(x)[:, 1]
    if not all(math.isfinite(float(score)) for score in scores):
        raise RuntimeError("Model trả score không hữu hạn; từ chối ghi batch")
    threshold = float(bundle.metadata["decision_threshold"])
    run_id = str(uuid.uuid4())
    scored_at = dt.datetime.now(dt.timezone.utc)
    insert_rows = []
    for row, feature_values, raw_score in zip(records, feature_rows, scores):
        score = float(raw_score)
        window_start = row["window_start"]
        if isinstance(window_start, dt.datetime):
            window_start = _utc(window_start)
        else:
            window_start = dt.datetime.fromisoformat(str(window_start)).replace(
                tzinfo=dt.timezone.utc
            )
        identity = "|".join((
            tenant, row["source_system"], row["source_ip"], row["destination_ip"],
            window_start.isoformat(), bundle.metadata["model_version"],
        ))
        score_id = hashlib.sha256(identity.encode("utf-8")).hexdigest()
        snapshot = feature_values
        event_ids = [str(x) for x in (row.get("event_ids") or [])[:25]]
        insert_rows.append([
            score_id, tenant, row["source_system"], "network", "window_30s",
            "ip", row["source_ip"], row["destination_ip"], window_start,
            _utc(row["window_end"]) if isinstance(row["window_end"], dt.datetime)
            else window_start + dt.timedelta(seconds=30), scored_at,
            "LightGBM", bundle.metadata["model_version"],
            bundle.metadata["feature_version"], int(score >= threshold), score,
            threshold, json.dumps(snapshot, separators=(",", ":")), event_ids, run_id,
        ])

    writer.insert(
        "soc.soc_ml_shadow_scores",
        insert_rows,
        column_names=[
            "score_id", "tenant_id", "source_system", "detection_domain",
            "detection_scope", "entity_type", "entity_key", "destination_ip",
            "window_start", "window_end", "scored_at", "model_name",
            "model_version", "feature_version", "would_alert", "score",
            "threshold", "feature_snapshot", "event_ids", "run_id",
        ],
    )
    return {
        "run_id": run_id,
        "model_version": bundle.metadata["model_version"],
        "windows_scored": len(records),
        "would_alert": int(sum(float(s) >= threshold for s in scores)),
        "alert_rate": float(sum(float(s) >= threshold for s in scores) / len(scores)),
        "threshold": threshold,
        "truncated": len(records) >= limit,
        "scored_at": scored_at.isoformat(),
    }
