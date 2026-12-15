"""Batch Network scoring for the isolated AES shadow path."""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import math
import re
import uuid

from app.config import settings
from app.ml.registry import (
    NETWORK_FEATURES,
    T1110_FEATURES,
    load_network_shadow_model,
    load_t1110_shadow_model,
)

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
def _shannon_entropy(values: list) -> float:
    n = len(values)
    if n <= 1:
        return 0.0
    counts: dict = {}
    for v in values:
        counts[v] = counts.get(v, 0) + 1
    ent = 0.0
    for c in counts.values():
        p = c / n
        ent -= p * math.log2(p)
    return float(ent)


def _detect_failed_then_success(outcomes: list[str], min_fails: int = 3) -> int:
    fail_streak = 0
    for out in outcomes:
        if out in {"failure", "failed"}:
            fail_streak += 1
        elif out == "success":
            if fail_streak >= min_fails:
                return 1
            fail_streak = 0
    return 0


def t1110_events_sql(tenant: str, start: dt.datetime, end: dt.datetime,
                     *, source_system: str | None, max_events: int = 200000) -> str:
    """Fetch bounded authentication & web-login events for 300s T1110 windowing."""
    if not _TENANT_RE.fullmatch(tenant):
        raise ValueError("tenant không hợp lệ")
    if end <= start:
        raise ValueError("end phải sau start")
    if source_system and not _SOURCE_RE.fullmatch(source_system):
        raise ValueError("source_system không hợp lệ")

    source_filter = (
        f" AND source_system = '{_lit(source_system)}'" if source_system else ""
    )
    return f"""
SELECT tenant_id,
       source_system,
       toString(source_ip) AS source_ip,
       if(destination_ip IS NOT NULL, toString(destination_ip), ifNull(host_name, '')) AS destination_ip,
       ifNull(destination_port, 0) AS destination_port,
       lower(ifNull(event_outcome, '')) AS event_outcome,
       timestamp,
       event_id
FROM soc.soc_unified_events
WHERE tenant_id = '{_lit(tenant)}'
  AND (
      event_category = 'authentication'
      OR (event_category = 'web' AND positionCaseInsensitive(ifNull(url_path, ''), 'login') > 0)
  )
  AND source_ip IS NOT NULL
  AND lower(ifNull(event_outcome, '')) IN ('success', 'failure', 'failed')
  AND timestamp >= toDateTime64('{_ch_time(start)}', 3, 'UTC')
  AND timestamp <  toDateTime64('{_ch_time(end)}', 3, 'UTC'){source_filter}
ORDER BY source_system, source_ip, timestamp
LIMIT {int(max_events)}
""".strip()


def build_t1110_windows(
    events: list[dict],
    *,
    window_seconds: int = 300,
    min_fails_for_fts: int = 3,
    limit: int | None = None,
) -> list[dict]:
    """Aggregate normalized auth events into 300s windows with exact T1110 features."""
    from collections import defaultdict
    import statistics

    buckets: dict[tuple[str, str, dt.datetime], list[dict]] = defaultdict(list)
    for ev in events:
        ts = ev["timestamp"]
        if isinstance(ts, dt.datetime):
            ts = _utc(ts)
        else:
            ts = dt.datetime.fromisoformat(str(ts).replace("Z", "+00:00"))
            ts = _utc(ts)
        epoch = int(ts.timestamp())
        win_start = dt.datetime.fromtimestamp(
            epoch - (epoch % window_seconds), tz=dt.timezone.utc
        )
        ev_copy = dict(ev)
        ev_copy["timestamp"] = ts
        buckets[(str(ev["source_system"]), str(ev["source_ip"]), win_start)].append(ev_copy)

    ordered_keys = sorted(buckets.keys(), key=lambda k: (k[0], k[1], k[2]))
    if limit is not None:
        ordered_keys = ordered_keys[:limit]

    past_counts: dict[tuple[str, str], list[int]] = defaultdict(list)
    windows: list[dict] = []

    for src_sys, src_ip, win_start in ordered_keys:
        grp = sorted(buckets[(src_sys, src_ip, win_start)], key=lambda x: x["timestamp"])
        total = len(grp)
        outcomes = [str(x.get("event_outcome", "")).lower() for x in grp]
        failed = sum(1 for o in outcomes if o in {"failure", "failed"})
        success = sum(1 for o in outcomes if o == "success")
        dst_ips = [str(x.get("destination_ip") or "") for x in grp]
        dst_ports = [int(x.get("destination_port") or 0) for x in grp]
        ts_secs = [x["timestamp"].timestamp() for x in grp]

        if len(ts_secs) >= 2:
            diffs = [ts_secs[i + 1] - ts_secs[i] for i in range(len(ts_secs) - 1)]
            iat_std = float(statistics.pstdev(diffs))
        else:
            iat_std = 0.0

        hist_key = (src_sys, src_ip)
        past = past_counts[hist_key]
        if len(past) >= 2:
            p_std = float(statistics.pstdev(past))
            zscore = float((total - statistics.mean(past)) / p_std) if p_std > 0 else 0.0
        else:
            zscore = 0.0
        past.append(total)

        dominant_dst = max(set(dst_ips), key=dst_ips.count) if dst_ips else ""
        features = {
            "auth_attempt_count": float(total),
            "failed_auth_count": float(failed),
            "success_auth_count": float(success),
            "failed_auth_ratio": float(failed / max(total, 1)),
            "attempt_rate": float(total / float(window_seconds)),
            "unique_dst_ip_count": float(len(set(dst_ips))),
            "unique_dst_port_count": float(len(set(dst_ports))),
            "dst_ip_entropy": _shannon_entropy(dst_ips),
            "dst_port_entropy": _shannon_entropy(dst_ports),
            "inter_arrival_time_std": iat_std,
            "failed_then_success_flag": float(
                _detect_failed_then_success(outcomes, min_fails=min_fails_for_fts)
            ),
            "attempt_count_zscore": zscore,
        }
        windows.append({
            "source_system": src_sys,
            "source_ip": src_ip,
            "destination_ip": dominant_dst,
            "window_start": win_start,
            "window_end": win_start + dt.timedelta(seconds=window_seconds),
            "event_ids": [str(x.get("event_id", "")) for x in grp[:25]],
            "features": features,
        })

    return windows


def score_t1110_shadow(tenant: str, start: dt.datetime, end: dt.datetime,
                       *, source_system: str | None, reader, writer,
                       limit: int | None = None) -> dict:
    """Score bounded 300-second authentication windows with the T1110 XGBoost bundle."""
    if not settings.ml_shadow_enabled:
        raise RuntimeError("ML shadow đang tắt; đặt ML_SHADOW_ENABLED=true")
    limit = limit or settings.ml_shadow_max_windows_per_run
    bundle = load_t1110_shadow_model()
    meta = bundle.metadata
    win_sec = int(meta["window_seconds"])
    min_fails = int(meta["min_failed_attempts_rule"])

    sql = t1110_events_sql(tenant, start, end, source_system=source_system)
    result = reader.query(sql)
    events = [dict(zip(result.column_names, row)) for row in result.result_rows]
    windows = build_t1110_windows(
        events, window_seconds=win_sec, min_fails_for_fts=min_fails, limit=limit
    )
    if not windows:
        return {
            "run_id": str(uuid.uuid4()),
            "detector": "t1110",
            "model_name": meta["model_name"],
            "model_version": meta["model_version"],
            "windows_scored": 0,
            "would_alert": 0,
            "truncated": False,
        }

    import pandas as pd

    feature_rows = []
    for w in windows:
        row_vals = {}
        for name in T1110_FEATURES:
            val = float(w["features"].get(name, 0.0))
            row_vals[name] = val if math.isfinite(val) else 0.0
        feature_rows.append(row_vals)

    x = pd.DataFrame(feature_rows, columns=T1110_FEATURES)
    scores = bundle.model.predict_proba(x)[:, 1]
    if not all(math.isfinite(float(s)) for s in scores):
        raise RuntimeError("Model T1110 trả score không hữu hạn; từ chối ghi batch")

    threshold = float(meta["decision_threshold"])
    run_id = str(uuid.uuid4())
    scored_at = dt.datetime.now(dt.timezone.utc)
    insert_rows = []
    alert_count = 0

    for w, feat_vals, raw_score in zip(windows, feature_rows, scores):
        score = float(raw_score)
        failed_cnt = int(feat_vals["failed_auth_count"])
        would_alert = int(score >= threshold and failed_cnt >= min_fails)
        alert_count += would_alert

        identity = "|".join((
            tenant, w["source_system"], w["source_ip"], w["destination_ip"],
            w["window_start"].isoformat(), meta["model_name"], meta["model_version"],
        ))
        score_id = hashlib.sha256(identity.encode("utf-8")).hexdigest()
        insert_rows.append([
            score_id, tenant, w["source_system"], "authentication", f"window_{win_sec}s",
            "ip", w["source_ip"], w["destination_ip"], w["window_start"],
            w["window_end"], scored_at, meta["model_name"], meta["model_version"],
            meta["feature_version"], would_alert, score, threshold,
            json.dumps(feat_vals, separators=(",", ":")), w["event_ids"], run_id,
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
        "detector": "t1110",
        "model_name": meta["model_name"],
        "model_version": meta["model_version"],
        "windows_scored": len(windows),
        "would_alert": alert_count,
        "alert_rate": float(alert_count / len(windows)),
        "threshold": threshold,
        "min_failed_attempts_rule": min_fails,
        "truncated": len(windows) >= limit,
        "scored_at": scored_at.isoformat(),
    }
