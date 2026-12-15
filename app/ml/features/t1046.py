"""Feature extraction for MITRE T1046 — Network Service Discovery (60s window, 15 features)."""

from __future__ import annotations

import datetime as dt
from collections.abc import Sequence
from typing import Any

import numpy as np
import pandas as pd

from app.config import settings
from app.data.schema import ip_sql
from app.ml.features.common import (
    FAILED_CONN_STATES,
    MAX_EVENT_IDS,
    ch_time,
    rolling_zscore,
    safe_float,
    shannon_entropy,
    source_ip_in_clause,
    sql_lit,
    to_utc,
    validate_window_scope,
)
from app.ml.registry import T1046_FEATURES

WINDOW_SECONDS = 60


def t1046_features_sql(
    tenant: str,
    start: dt.datetime,
    end: dt.datetime,
    *,
    source_system: str | None,
    limit: int,
) -> str:
    """Bounded ClickHouse aggregate query for T1046 (reads ONLY structured/numeric columns)."""
    validate_window_scope(
        tenant,
        start,
        end,
        source_system=source_system,
        limit=limit,
        max_limit=settings.ml_shadow_max_windows_per_run,
    )
    source_filter = f" AND source_system = '{sql_lit(source_system)}'" if source_system else ""
    failed_states = ", ".join(f"'{sql_lit(s)}'" for s in FAILED_CONN_STATES)

    return f"""
WITH base AS (
    SELECT
        tenant_id,
        source_system,
        {ip_sql("source_ip")} AS source_ip,
        toStartOfInterval(timestamp, INTERVAL {WINDOW_SECONDS} SECOND) AS window_start,
        if(destination_ip IS NOT NULL, {ip_sql("destination_ip")}, '') AS dst_ip,
        toUInt16(ifNull(destination_port, 0)) AS dst_port,
        if(network_protocol = '', 'unknown', lower(network_protocol)) AS service_name,
        if(
            network_connection_state IN ({failed_states}) OR lower(event_outcome) = 'failure',
            toUInt8(1),
            toUInt8(0)
        ) AS is_failed,
        toFloat64(ifNull(network_duration, 0)) AS dur,
        toFloat64(ifNull(source_bytes, 0)) AS orig_b,
        toFloat64(ifNull(destination_bytes, 0)) AS resp_b,
        event_id
    FROM soc.soc_unified_events
    WHERE tenant_id = '{sql_lit(tenant)}'
      AND event_category = 'network'
      AND source_ip IS NOT NULL
      AND timestamp >= toDateTime64('{ch_time(start)}', 3, 'UTC')
      AND timestamp <  toDateTime64('{ch_time(end)}', 3, 'UTC'){source_filter}
)
SELECT
    tenant_id,
    source_system,
    source_ip,
    window_start,
    window_start + INTERVAL {WINDOW_SECONDS} SECOND AS window_end,
    count() AS conn_count,
    uniqExact(dst_ip) AS unique_dst_ip_count,
    uniqExact(dst_port) AS unique_dst_port_count,
    uniqExact(service_name) AS unique_service_count,
    sum(is_failed) AS failed_conn_count,
    sum(is_failed) / greatest(count(), 1) AS failed_conn_ratio,
    count() / {float(WINDOW_SECONDS)} AS conn_rate,
    avg(dur) AS avg_conn_duration,
    sum(orig_b) AS total_orig_bytes,
    sum(resp_b) AS total_resp_bytes,
    uniqExact((dst_ip, dst_port)) AS unique_dst_ip_port_count,
    entropy(dst_port) AS dst_port_entropy,
    entropy(dst_ip) AS dst_ip_entropy,
    groupUniqArray(2048)(dst_port) AS cur_ports,
    topK(1)(dst_ip)[1] AS top_dst_ip,
    arraySlice(groupArray({MAX_EVENT_IDS})(event_id), 1, {MAX_EVENT_IDS}) AS event_ids
FROM base
GROUP BY tenant_id, source_system, source_ip, window_start
ORDER BY window_start, source_system, source_ip
LIMIT {int(limit)}
""".strip()


def t1046_lookback_sql(
    tenant: str,
    start: dt.datetime,
    *,
    lookback_days: int,
    source_system: str | None,
    source_ips: Sequence[str],
) -> str:
    """Point-in-time lookback [start - lookback_days, start) for seen_ports & window counts."""
    lb_start = to_utc(start) - dt.timedelta(days=max(int(lookback_days), 1))
    source_filter = f" AND source_system = '{sql_lit(source_system)}'" if source_system else ""
    ip_clause = source_ip_in_clause(source_ips)
    return f"""
WITH past_windows AS (
    SELECT
        source_system,
        {ip_sql("source_ip")} AS source_ip,
        toStartOfInterval(timestamp, INTERVAL {WINDOW_SECONDS} SECOND) AS window_start,
        count() AS win_cnt,
        groupUniqArray(1024)(toUInt16(ifNull(destination_port, 0))) AS win_ports
    FROM soc.soc_unified_events
    WHERE tenant_id = '{sql_lit(tenant)}'
      AND event_category = 'network'
      AND source_ip IS NOT NULL
      AND {ip_clause}
      AND timestamp >= toDateTime64('{ch_time(lb_start)}', 3, 'UTC')
      AND timestamp <  toDateTime64('{ch_time(start)}', 3, 'UTC'){source_filter}
    GROUP BY source_system, source_ip, window_start
)
SELECT
    source_system,
    source_ip,
    arrayDistinct(arrayFlatten(groupArray(512)(win_ports))) AS seen_ports,
    groupArray(2000)(win_cnt) AS past_counts
FROM past_windows
GROUP BY source_system, source_ip
""".strip()


def _apply_t1046_history(
    records: list[dict[str, Any]],
    *,
    initial_seen_ports: dict[tuple[str, str], set[int]] | None = None,
    initial_past_counts: dict[tuple[str, str], list[float]] | None = None,
) -> list[dict[str, Any]]:
    seen_map: dict[tuple[str, str], set[int]] = {
        k: set(v) for k, v in (initial_seen_ports or {}).items() if v
    }
    past_map: dict[tuple[str, str], list[float]] = {
        k: [float(x) for x in v] for k, v in (initial_past_counts or {}).items() if v
    }

    ordered = sorted(
        records,
        key=lambda r: (str(r["source_system"]), str(r["source_ip"]), to_utc(r["window_start"])),
    )
    enriched: list[dict[str, Any]] = []
    for row in ordered:
        key = (str(row["source_system"]), str(row["source_ip"]))
        cur_ports = {int(p) for p in (row.get("cur_ports") or [])}

        seen = seen_map.get(key)
        if seen is None:
            new_port_ratio = 0.0
            seen_map[key] = set(cur_ports)
        else:
            new_port_ratio = len(cur_ports - seen) / max(len(cur_ports), 1)
            seen.update(cur_ports)

        c_val = safe_float(row.get("conn_count"))
        past = past_map.get(key)
        if not past:
            zscore = 0.0
            past_map[key] = [c_val]
        else:
            zscore = rolling_zscore(c_val, past)
            past.append(c_val)

        features = {
            "conn_count": c_val,
            "unique_dst_ip_count": safe_float(row.get("unique_dst_ip_count")),
            "unique_dst_port_count": safe_float(row.get("unique_dst_port_count")),
            "unique_service_count": safe_float(row.get("unique_service_count")),
            "failed_conn_count": safe_float(row.get("failed_conn_count")),
            "failed_conn_ratio": safe_float(row.get("failed_conn_ratio")),
            "conn_rate": safe_float(row.get("conn_rate")),
            "avg_conn_duration": safe_float(row.get("avg_conn_duration")),
            "total_orig_bytes": safe_float(row.get("total_orig_bytes")),
            "total_resp_bytes": safe_float(row.get("total_resp_bytes")),
            "unique_dst_ip_port_count": safe_float(row.get("unique_dst_ip_port_count")),
            "dst_port_entropy": safe_float(row.get("dst_port_entropy")),
            "dst_ip_entropy": safe_float(row.get("dst_ip_entropy")),
            "new_dst_port_ratio": safe_float(new_port_ratio),
            "conn_count_zscore": safe_float(zscore),
        }

        ws = to_utc(row["window_start"])
        we_raw = row.get("window_end")
        we = to_utc(we_raw) if we_raw is not None else ws + dt.timedelta(seconds=WINDOW_SECONDS)
        enriched.append({
            "source_system": str(row["source_system"]),
            "entity_type": "source_ip",
            "entity_key": str(row["source_ip"]),
            "destination_ip": str(row.get("top_dst_ip") or ""),
            "window_start": ws,
            "window_end": we,
            "event_ids": [str(x) for x in (row.get("event_ids") or [])[:MAX_EVENT_IDS]],
            "features": features,
            "snapshot_extra": {},
        })
    return enriched


def extract_t1046_from_clickhouse(
    reader,
    tenant: str,
    start: dt.datetime,
    end: dt.datetime,
    *,
    source_system: str | None = None,
    limit: int | None = None,
    lookback_days: int | None = None,
) -> list[dict[str, Any]]:
    eff_limit = limit or settings.ml_shadow_max_windows_per_run
    eff_lb = settings.ml_baseline_lookback_days if lookback_days is None else lookback_days
    sql = t1046_features_sql(tenant, start, end, source_system=source_system, limit=eff_limit)
    res = reader.query(sql)
    records = [dict(zip(res.column_names, row)) for row in res.result_rows]
    if not records:
        return []

    seen_ports: dict[tuple[str, str], set[int]] = {}
    past_counts: dict[tuple[str, str], list[float]] = {}
    if eff_lb > 0:
        ips = sorted({str(r["source_ip"]) for r in records if r.get("source_ip")})
        if ips:
            lb_sql = t1046_lookback_sql(
                tenant,
                start,
                lookback_days=eff_lb,
                source_system=source_system,
                source_ips=ips,
            )
            try:
                lb_res = reader.query(lb_sql)
                for lb_row in lb_res.result_rows:
                    item = dict(zip(lb_res.column_names, lb_row))
                    key = (str(item["source_system"]), str(item["source_ip"]))
                    ports = {int(p) for p in (item.get("seen_ports") or [])}
                    if ports:
                        seen_ports[key] = ports
                    counts = [float(c) for c in (item.get("past_counts") or [])]
                    if counts:
                        past_counts[key] = counts
            except Exception:  # noqa: BLE001
                pass

    return _apply_t1046_history(
        records, initial_seen_ports=seen_ports, initial_past_counts=past_counts
    )


def extract_t1046_from_events_df(
    df_events: pd.DataFrame,
    *,
    window_sec: int = WINDOW_SECONDS,
    initial_seen_ports: dict[tuple[str, str], set[int]] | None = None,
    initial_past_counts: dict[tuple[str, str], list[float]] | None = None,
) -> pd.DataFrame:
    """Pure DataFrame T1046 feature extractor for exact offline parity testing."""
    if df_events.empty:
        return pd.DataFrame(columns=["source_system", "source_ip", "window_start", *T1046_FEATURES])

    df = df_events.copy()
    if "source_system" not in df.columns:
        df["source_system"] = "zeek_conn"
    ts_col = "timestamp" if "timestamp" in df.columns else "event_timestamp"
    df["_ts"] = pd.to_datetime(df[ts_col], utc=True)
    df["window_start"] = df["_ts"].dt.floor(f"{window_sec}s")
    df["_dst_ip"] = df["destination_ip"].fillna("").astype(str)
    df["_dst_port"] = pd.to_numeric(df["destination_port"], errors="coerce").fillna(0).astype(int)

    svc_col = "network_protocol" if "network_protocol" in df.columns else "network_application"
    if svc_col in df.columns:
        df["_service"] = df[svc_col].fillna("").astype(str).str.lower().replace("", "unknown")
    else:
        df["_service"] = "unknown"

    failed_set = {s.lower() for s in FAILED_CONN_STATES}
    state_series = (
        df["network_connection_state"].fillna("").astype(str).str.lower()
        if "network_connection_state" in df.columns
        else pd.Series("", index=df.index)
    )
    outcome_series = (
        df["event_outcome"].fillna("").astype(str).str.lower()
        if "event_outcome" in df.columns
        else pd.Series("", index=df.index)
    )
    df["_is_failed"] = (state_series.isin(failed_set) | (outcome_series == "failure")).astype(np.int8)
    df["_dur"] = pd.to_numeric(df.get("network_duration", pd.Series(0.0, index=df.index)), errors="coerce").fillna(0.0)
    df["_orig_b"] = pd.to_numeric(df.get("source_bytes", pd.Series(0.0, index=df.index)), errors="coerce").fillna(0.0)
    df["_resp_b"] = pd.to_numeric(df.get("destination_bytes", pd.Series(0.0, index=df.index)), errors="coerce").fillna(0.0)

    records: list[dict[str, Any]] = []
    for (src_sys, src_ip, ws), grp in df.groupby(
        ["source_system", "source_ip", "window_start"], sort=True
    ):
        n = len(grp)
        failed = int(grp["_is_failed"].sum())
        pairs = set(zip(grp["_dst_ip"].tolist(), grp["_dst_port"].tolist()))
        top_dst = str(grp["_dst_ip"].mode().iloc[0]) if n > 0 else ""
        records.append({
            "source_system": str(src_sys),
            "source_ip": str(src_ip),
            "window_start": ws.to_pydatetime(),
            "window_end": (ws + pd.Timedelta(seconds=window_sec)).to_pydatetime(),
            "conn_count": n,
            "unique_dst_ip_count": int(grp["_dst_ip"].nunique()),
            "unique_dst_port_count": int(grp["_dst_port"].nunique()),
            "unique_service_count": int(grp["_service"].nunique()),
            "failed_conn_count": failed,
            "failed_conn_ratio": failed / max(n, 1),
            "conn_rate": n / float(window_sec),
            "avg_conn_duration": float(grp["_dur"].mean()),
            "total_orig_bytes": float(grp["_orig_b"].sum()),
            "total_resp_bytes": float(grp["_resp_b"].sum()),
            "unique_dst_ip_port_count": len(pairs),
            "dst_port_entropy": shannon_entropy(grp["_dst_port"].to_numpy()),
            "dst_ip_entropy": shannon_entropy(grp["_dst_ip"].to_numpy()),
            "cur_ports": grp["_dst_port"].unique().tolist(),
            "top_dst_ip": top_dst,
            "event_ids": grp["event_id"].astype(str).tolist()[:MAX_EVENT_IDS]
            if "event_id" in grp.columns
            else [],
        })

    enriched = _apply_t1046_history(
        records,
        initial_seen_ports=initial_seen_ports,
        initial_past_counts=initial_past_counts,
    )
    rows = []
    for item in enriched:
        r = {
            "source_system": item["source_system"],
            "source_ip": item["entity_key"],
            "window_start": item["window_start"],
            **item["features"],
        }
        rows.append(r)
    return pd.DataFrame(rows, columns=["source_system", "source_ip", "window_start", *T1046_FEATURES])


def check_t1046_guardrail(features: dict[str, float], guardrails: dict[str, Any]) -> tuple[bool, str]:
    min_events = int(guardrails.get("min_events", 5))
    conn_count = safe_float(features.get("conn_count"))
    if conn_count < min_events:
        return False, f"conn_count={int(conn_count)} < min_events={min_events}"
    return True, "ok"
