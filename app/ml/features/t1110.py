"""Feature extraction for MITRE T1110 — Brute Force (300s window, 12 features)."""

from __future__ import annotations

import datetime as dt
from collections.abc import Sequence
from typing import Any

import numpy as np
import pandas as pd

from app.config import settings
from app.data.schema import ip_sql
from app.ml.features.common import (
    AUTH_CORE_SQL,
    MAX_ARRAY_SAMPLES,
    MAX_EVENT_IDS,
    T1110_NET_PORTS,
    ch_time,
    detect_failed_then_success,
    effective_dst_port_sql,
    effective_dst_sql,
    inter_arrival_std,
    rolling_zscore,
    safe_float,
    shannon_entropy,
    source_ip_in_clause,
    sql_lit,
    to_utc,
    validate_window_scope,
)
from app.ml.registry import T1110_FEATURES

WINDOW_SECONDS = 300


def _t1110_event_filter_sql() -> str:
    ports = ", ".join(str(p) for p in T1110_NET_PORTS)
    return (
        f"({AUTH_CORE_SQL} OR "
        f"(event_category = 'network' AND destination_port IN ({ports})))"
    )


def t1110_features_sql(
    tenant: str,
    start: dt.datetime,
    end: dt.datetime,
    *,
    source_system: str | None,
    limit: int,
) -> str:
    """Bounded ClickHouse query unifying Host Auth (auth_core_v1) + Network Auth flows."""
    validate_window_scope(
        tenant,
        start,
        end,
        source_system=source_system,
        limit=limit,
        max_limit=settings.ml_shadow_max_windows_per_run,
    )
    source_filter = f" AND source_system = '{sql_lit(source_system)}'" if source_system else ""

    return f"""
WITH base AS (
    SELECT
        tenant_id,
        source_system,
        {ip_sql("source_ip")} AS source_ip,
        toStartOfInterval(timestamp, INTERVAL {WINDOW_SECONDS} SECOND) AS window_start,
        toUnixTimestamp64Milli(timestamp) / 1000.0 AS ts_sec,
        if(
            event_category = 'authentication',
            if(event_outcome = 'success', 'success', 'failed'),
            if(network_connection_state = 'SF' OR event_outcome = 'success', 'success', 'failed')
        ) AS auth_outcome,
        {effective_dst_sql()} AS eff_dst,
        {effective_dst_port_sql()} AS eff_port,
        event_id
    FROM soc.soc_unified_events
    WHERE tenant_id = '{sql_lit(tenant)}'
      AND source_ip IS NOT NULL
      AND {_t1110_event_filter_sql()}
      AND timestamp >= toDateTime64('{ch_time(start)}', 3, 'UTC')
      AND timestamp <  toDateTime64('{ch_time(end)}', 3, 'UTC'){source_filter}
)
SELECT
    tenant_id,
    source_system,
    source_ip,
    window_start,
    window_start + INTERVAL {WINDOW_SECONDS} SECOND AS window_end,
    count() AS auth_attempt_count,
    countIf(auth_outcome = 'failed') AS failed_auth_count,
    countIf(auth_outcome = 'success') AS success_auth_count,
    countIf(auth_outcome = 'failed') / greatest(count(), 1) AS failed_auth_ratio,
    count() / {float(WINDOW_SECONDS)} AS attempt_rate,
    uniqExact(eff_dst) AS unique_dst_ip_count,
    uniqExact(eff_port) AS unique_dst_port_count,
    entropy(eff_dst) AS dst_ip_entropy,
    entropy(eff_port) AS dst_port_entropy,
    arraySort(x -> x.1, groupArray({MAX_ARRAY_SAMPLES})((ts_sec, auth_outcome))) AS ts_outcomes,
    topK(1)(eff_dst)[1] AS top_dst_ip,
    arraySlice(groupArray({MAX_EVENT_IDS})(event_id), 1, {MAX_EVENT_IDS}) AS event_ids
FROM base
GROUP BY tenant_id, source_system, source_ip, window_start
ORDER BY window_start, source_system, source_ip
LIMIT {int(limit)}
""".strip()


def t1110_lookback_sql(
    tenant: str,
    start: dt.datetime,
    *,
    lookback_days: int,
    source_system: str | None,
    source_ips: Sequence[str],
) -> str:
    lb_start = to_utc(start) - dt.timedelta(days=max(int(lookback_days), 1))
    source_filter = f" AND source_system = '{sql_lit(source_system)}'" if source_system else ""
    ip_clause = source_ip_in_clause(source_ips)
    return f"""
WITH past_windows AS (
    SELECT
        source_system,
        {ip_sql("source_ip")} AS source_ip,
        toStartOfInterval(timestamp, INTERVAL {WINDOW_SECONDS} SECOND) AS window_start,
        count() AS win_cnt
    FROM soc.soc_unified_events
    WHERE tenant_id = '{sql_lit(tenant)}'
      AND source_ip IS NOT NULL
      AND {_t1110_event_filter_sql()}
      AND {ip_clause}
      AND timestamp >= toDateTime64('{ch_time(lb_start)}', 3, 'UTC')
      AND timestamp <  toDateTime64('{ch_time(start)}', 3, 'UTC'){source_filter}
    GROUP BY source_system, source_ip, window_start
)
SELECT
    source_system,
    source_ip,
    groupArray(2000)(win_cnt) AS past_counts
FROM past_windows
GROUP BY source_system, source_ip
""".strip()


def _apply_t1110_history(
    records: list[dict[str, Any]],
    *,
    initial_past_counts: dict[tuple[str, str], list[float]] | None = None,
) -> list[dict[str, Any]]:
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
        pairs = row.get("ts_outcomes") or []
        if pairs:
            sorted_pairs = sorted(pairs, key=lambda p: float(p[0]))
            ts_vals = [float(p[0]) for p in sorted_pairs]
            outcomes = [str(p[1]) for p in sorted_pairs]
            iat = inter_arrival_std(ts_vals)
            fts = detect_failed_then_success(outcomes, min_fails=3)
        else:
            iat = safe_float(row.get("inter_arrival_time_std"))
            fts = int(safe_float(row.get("failed_then_success_flag")))

        attempts = safe_float(row.get("auth_attempt_count"))
        past = past_map.get(key)
        if not past:
            zscore = 0.0
            past_map[key] = [attempts]
        else:
            zscore = rolling_zscore(attempts, past)
            past.append(attempts)

        features = {
            "auth_attempt_count": attempts,
            "failed_auth_count": safe_float(row.get("failed_auth_count")),
            "success_auth_count": safe_float(row.get("success_auth_count")),
            "failed_auth_ratio": safe_float(row.get("failed_auth_ratio")),
            "attempt_rate": safe_float(row.get("attempt_rate")),
            "unique_dst_ip_count": safe_float(row.get("unique_dst_ip_count")),
            "unique_dst_port_count": safe_float(row.get("unique_dst_port_count")),
            "dst_ip_entropy": safe_float(row.get("dst_ip_entropy")),
            "dst_port_entropy": safe_float(row.get("dst_port_entropy")),
            "inter_arrival_time_std": safe_float(iat),
            "failed_then_success_flag": float(fts),
            "attempt_count_zscore": safe_float(zscore),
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


def extract_t1110_from_clickhouse(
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
    sql = t1110_features_sql(tenant, start, end, source_system=source_system, limit=eff_limit)
    res = reader.query(sql)
    records = [dict(zip(res.column_names, row)) for row in res.result_rows]
    if not records:
        return []

    past_counts: dict[tuple[str, str], list[float]] = {}
    if eff_lb > 0:
        ips = sorted({str(r["source_ip"]) for r in records if r.get("source_ip")})
        if ips:
            lb_sql = t1110_lookback_sql(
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
                    counts = [float(c) for c in (item.get("past_counts") or [])]
                    if counts:
                        past_counts[key] = counts
            except Exception:  # noqa: BLE001
                pass

    return _apply_t1110_history(records, initial_past_counts=past_counts)


def extract_t1110_from_events_df(
    df_events: pd.DataFrame,
    *,
    window_sec: int = WINDOW_SECONDS,
    initial_past_counts: dict[tuple[str, str], list[float]] | None = None,
) -> pd.DataFrame:
    """Pure DataFrame T1110 extractor enforcing auth_core_v1 + network auth parity."""
    if df_events.empty:
        return pd.DataFrame(columns=["source_system", "source_ip", "window_start", *T1110_FEATURES])

    df = df_events.copy()
    if "source_system" not in df.columns:
        df["source_system"] = "sshd_auth"
    if "event_category" in df.columns:
        cat = df["event_category"].fillna("").astype(str)
        action = df.get("event_action", pd.Series("", index=df.index)).fillna("").astype(str)
        outcome = df.get("event_outcome", pd.Series("", index=df.index)).fillna("").astype(str)
        dport = pd.to_numeric(
            df.get("destination_port", pd.Series(np.nan, index=df.index)), errors="coerce"
        )
        keep = (
            (cat == "authentication")
            & (~action.isin(["logoff", "session"]))
            & (outcome.isin(["success", "failure"]))
        ) | ((cat == "network") & (dport.isin(T1110_NET_PORTS)))
        df = df.loc[keep].copy()

    if df.empty:
        return pd.DataFrame(columns=["source_system", "source_ip", "window_start", *T1110_FEATURES])

    ts_col = "timestamp" if "timestamp" in df.columns else "event_timestamp"
    df["_ts"] = pd.to_datetime(df[ts_col], utc=True)
    df["window_start"] = df["_ts"].dt.floor(f"{window_sec}s")
    df["_ts_sec"] = df["_ts"].astype("int64").to_numpy() / 1e9

    if "auth_outcome" in df.columns:
        df["_outcome"] = df["auth_outcome"].astype(str).str.lower().replace({"failure": "failed"})
    else:
        cat = df.get("event_category", pd.Series("authentication", index=df.index)).fillna("")
        out = df.get("event_outcome", pd.Series("", index=df.index)).fillna("").str.lower()
        state = df.get("network_connection_state", pd.Series("", index=df.index)).fillna("")
        is_success = np.where(cat == "authentication", out == "success", (state == "SF") | (out == "success"))
        df["_outcome"] = np.where(is_success, "success", "failed")

    dst_ip = df.get("destination_ip", pd.Series(None, index=df.index))
    host = df.get("host_name", pd.Series("unknown", index=df.index)).fillna("").replace("", "unknown")
    df["_eff_dst"] = np.where(dst_ip.notna() & (dst_ip.astype(str) != ""), dst_ip.astype(str), host.astype(str))

    raw_port = pd.to_numeric(
        df.get("destination_port", pd.Series(np.nan, index=df.index)), errors="coerce"
    )
    proto = df.get("network_protocol", pd.Series("", index=df.index)).fillna("").astype(str).str.lower()
    ltype = df.get("logon_type", pd.Series("", index=df.index)).fillna("").astype(str)
    fallback_port = np.where(
        (proto == "ssh") | (df["source_system"] == "sshd_auth"),
        22,
        np.where(ltype == "10", 3389, np.where(df["source_system"] == "winsec_logon", 445, 0)),
    )
    df["_eff_port"] = np.where(raw_port.notna(), raw_port.fillna(0).astype(int), fallback_port).astype(int)

    df = df.sort_values(["source_system", "source_ip", "window_start", "_ts"]).reset_index(drop=True)
    records: list[dict[str, Any]] = []
    for (src_sys, src_ip, ws), grp in df.groupby(
        ["source_system", "source_ip", "window_start"], sort=True
    ):
        n = len(grp)
        fails = int((grp["_outcome"] == "failed").sum())
        succs = int((grp["_outcome"] == "success").sum())
        ts_outcomes = list(zip(grp["_ts_sec"].tolist(), grp["_outcome"].tolist()))
        top_dst = str(grp["_eff_dst"].mode().iloc[0]) if n > 0 else ""
        records.append({
            "source_system": str(src_sys),
            "source_ip": str(src_ip),
            "window_start": ws.to_pydatetime(),
            "window_end": (ws + pd.Timedelta(seconds=window_sec)).to_pydatetime(),
            "auth_attempt_count": n,
            "failed_auth_count": fails,
            "success_auth_count": succs,
            "failed_auth_ratio": fails / max(n, 1),
            "attempt_rate": n / float(window_sec),
            "unique_dst_ip_count": int(grp["_eff_dst"].nunique()),
            "unique_dst_port_count": int(grp["_eff_port"].nunique()),
            "dst_ip_entropy": shannon_entropy(grp["_eff_dst"].to_numpy()),
            "dst_port_entropy": shannon_entropy(grp["_eff_port"].to_numpy()),
            "ts_outcomes": ts_outcomes,
            "top_dst_ip": top_dst,
            "event_ids": grp["event_id"].astype(str).tolist()[:MAX_EVENT_IDS]
            if "event_id" in grp.columns
            else [],
        })

    enriched = _apply_t1110_history(records, initial_past_counts=initial_past_counts)
    rows = [
        {
            "source_system": item["source_system"],
            "source_ip": item["entity_key"],
            "window_start": item["window_start"],
            **item["features"],
        }
        for item in enriched
    ]
    return pd.DataFrame(rows, columns=["source_system", "source_ip", "window_start", *T1110_FEATURES])


def check_t1110_guardrail(features: dict[str, float], guardrails: dict[str, Any]) -> tuple[bool, str]:
    min_fails = int(guardrails.get("min_failed_attempts", 3))
    fails = safe_float(features.get("failed_auth_count"))
    if fails < min_fails:
        return False, f"failed_auth_count={int(fails)} < min_failed_attempts={min_fails}"
    return True, "ok"
