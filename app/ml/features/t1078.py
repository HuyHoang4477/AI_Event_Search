"""Feature extraction for MITRE T1078 — Valid Accounts (300s window, 16 features)."""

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
    T1078_NET_PORTS,
    ch_time,
    effective_dst_port_sql,
    effective_dst_sql,
    inter_arrival_std,
    is_off_hours,
    rolling_zscore,
    safe_float,
    safe_tz_name,
    shannon_entropy,
    source_ip_in_clause,
    sql_lit,
    to_utc,
    validate_window_scope,
)
from app.ml.registry import T1078_FEATURES

WINDOW_SECONDS = 300


def _t1078_event_filter_sql() -> str:
    ports = ", ".join(str(p) for p in T1078_NET_PORTS)
    return (
        f"({AUTH_CORE_SQL} OR "
        f"(event_category = 'network' AND destination_port IN ({ports})))"
    )


def t1078_features_sql(
    tenant: str,
    start: dt.datetime,
    end: dt.datetime,
    *,
    source_system: str | None,
    limit: int,
    tz_name: str | None = None,
) -> str:
    """Bounded ClickHouse query unifying Host Auth (auth_core_v1) + Network Admin/Auth flows."""
    validate_window_scope(
        tenant,
        start,
        end,
        source_system=source_system,
        limit=limit,
        max_limit=settings.ml_shadow_max_windows_per_run,
    )
    source_filter = f" AND source_system = '{sql_lit(source_system)}'" if source_system else ""
    tz = safe_tz_name(tz_name or settings.ml_timezone)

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
        toFloat64(ifNull(network_duration, 0)) AS dur,
        toFloat64(ifNull(source_bytes, 0)) AS orig_b,
        toFloat64(ifNull(destination_bytes, 0)) AS resp_b,
        if(
            network_duration IS NOT NULL OR source_bytes IS NOT NULL OR destination_bytes IS NOT NULL,
            toUInt8(1),
            toUInt8(0)
        ) AS has_flow_metrics,
        if(
            toHour(toTimeZone(timestamp, '{sql_lit(tz)}')) < 7
            OR toHour(toTimeZone(timestamp, '{sql_lit(tz)}')) >= 20
            OR toDayOfWeek(toTimeZone(timestamp, '{sql_lit(tz)}')) >= 6,
            toUInt8(1),
            toUInt8(0)
        ) AS is_off_hours,
        event_id
    FROM soc.soc_unified_events
    WHERE tenant_id = '{sql_lit(tenant)}'
      AND source_ip IS NOT NULL
      AND {_t1078_event_filter_sql()}
      AND timestamp >= toDateTime64('{ch_time(start)}', 3, 'UTC')
      AND timestamp <  toDateTime64('{ch_time(end)}', 3, 'UTC'){source_filter}
)
SELECT
    tenant_id,
    source_system,
    source_ip,
    window_start,
    window_start + INTERVAL {WINDOW_SECONDS} SECOND AS window_end,
    count() AS total_session_count,
    countIf(auth_outcome = 'success') AS success_login_count,
    countIf(auth_outcome = 'failed') AS failed_login_count,
    countIf(auth_outcome = 'success') / greatest(count(), 1) AS success_login_ratio,
    count() / {float(WINDOW_SECONDS)} AS session_rate,
    uniqExact(eff_dst) AS unique_dst_ip_count,
    uniqExact(eff_port) AS unique_dst_port_count,
    entropy(eff_dst) AS dst_ip_entropy,
    entropy(eff_port) AS dst_port_entropy,
    avg(dur) AS duration_mean,
    avg(orig_b) AS orig_bytes_mean,
    avg(resp_b) AS resp_bytes_mean,
    avg(is_off_hours) AS off_hours_ratio,
    sum(has_flow_metrics) AS flow_metrics_present,
    arraySort(groupArray({MAX_ARRAY_SAMPLES})(ts_sec)) AS ts_list,
    topK(1)(eff_dst)[1] AS top_dst_ip,
    arraySlice(groupArray({MAX_EVENT_IDS})(event_id), 1, {MAX_EVENT_IDS}) AS event_ids
FROM base
GROUP BY tenant_id, source_system, source_ip, window_start
ORDER BY window_start, source_system, source_ip
LIMIT {int(limit)}
""".strip()


def t1078_lookback_sql(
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
      AND {_t1078_event_filter_sql()}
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


def _apply_t1078_history(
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
        ts_list = row.get("ts_list") or []
        iat = inter_arrival_std(ts_list) if ts_list else safe_float(row.get("inter_arrival_time_std"))

        sessions = safe_float(row.get("total_session_count"))
        past = past_map.get(key)
        if not past:
            first_seen = 1.0
            zscore = 0.0
            past_map[key] = [sessions]
        else:
            first_seen = 0.0
            zscore = rolling_zscore(sessions, past)
            past.append(sessions)

        features = {
            "total_session_count": sessions,
            "success_login_count": safe_float(row.get("success_login_count")),
            "failed_login_count": safe_float(row.get("failed_login_count")),
            "success_login_ratio": safe_float(row.get("success_login_ratio")),
            "session_rate": safe_float(row.get("session_rate")),
            "unique_dst_ip_count": safe_float(row.get("unique_dst_ip_count")),
            "unique_dst_port_count": safe_float(row.get("unique_dst_port_count")),
            "dst_ip_entropy": safe_float(row.get("dst_ip_entropy")),
            "dst_port_entropy": safe_float(row.get("dst_port_entropy")),
            "duration_mean": safe_float(row.get("duration_mean")),
            "orig_bytes_mean": safe_float(row.get("orig_bytes_mean")),
            "resp_bytes_mean": safe_float(row.get("resp_bytes_mean")),
            "off_hours_ratio": safe_float(row.get("off_hours_ratio")),
            "inter_arrival_time_std": safe_float(iat),
            "is_first_seen_ip": first_seen,
            "session_count_zscore": safe_float(zscore),
        }

        flow_present = int(safe_float(row.get("flow_metrics_present")))
        extra: dict[str, Any] = {}
        if flow_present == 0:
            extra["missing_flow_metrics"] = True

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
            "snapshot_extra": extra,
        })
    return enriched


def extract_t1078_from_clickhouse(
    reader,
    tenant: str,
    start: dt.datetime,
    end: dt.datetime,
    *,
    source_system: str | None = None,
    limit: int | None = None,
    lookback_days: int | None = None,
    tz_name: str | None = None,
) -> list[dict[str, Any]]:
    eff_limit = limit or settings.ml_shadow_max_windows_per_run
    eff_lb = settings.ml_baseline_lookback_days if lookback_days is None else lookback_days
    sql = t1078_features_sql(
        tenant,
        start,
        end,
        source_system=source_system,
        limit=eff_limit,
        tz_name=tz_name,
    )
    res = reader.query(sql)
    records = [dict(zip(res.column_names, row)) for row in res.result_rows]
    if not records:
        return []

    past_counts: dict[tuple[str, str], list[float]] = {}
    if eff_lb > 0:
        ips = sorted({str(r["source_ip"]) for r in records if r.get("source_ip")})
        if ips:
            lb_sql = t1078_lookback_sql(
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

    return _apply_t1078_history(records, initial_past_counts=past_counts)


def extract_t1078_from_events_df(
    df_events: pd.DataFrame,
    *,
    window_sec: int = WINDOW_SECONDS,
    tz_name: str = "UTC",
    initial_past_counts: dict[tuple[str, str], list[float]] | None = None,
) -> pd.DataFrame:
    """Pure DataFrame T1078 extractor enforcing auth_core_v1 + network admin ports."""
    if df_events.empty:
        return pd.DataFrame(columns=["source_system", "source_ip", "window_start", *T1078_FEATURES])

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
        ) | ((cat == "network") & (dport.isin(T1078_NET_PORTS)))
        df = df.loc[keep].copy()

    if df.empty:
        return pd.DataFrame(columns=["source_system", "source_ip", "window_start", *T1078_FEATURES])

    ts_col = "timestamp" if "timestamp" in df.columns else "event_timestamp"
    df["_ts"] = pd.to_datetime(df[ts_col], utc=True)
    df["window_start"] = df["_ts"].dt.floor(f"{window_sec}s")
    df["_ts_sec"] = df["_ts"].astype("int64").to_numpy() / 1e9
    df["_off_hours"] = [1 if is_off_hours(t.to_pydatetime(), tz_name) else 0 for t in df["_ts"]]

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

    dur_col = "network_duration" if "network_duration" in df.columns else "duration"
    orig_col = "source_bytes" if "source_bytes" in df.columns else "orig_bytes"
    resp_col = "destination_bytes" if "destination_bytes" in df.columns else "resp_bytes"
    dur_raw = pd.to_numeric(df.get(dur_col, pd.Series(np.nan, index=df.index)), errors="coerce")
    orig_raw = pd.to_numeric(df.get(orig_col, pd.Series(np.nan, index=df.index)), errors="coerce")
    resp_raw = pd.to_numeric(df.get(resp_col, pd.Series(np.nan, index=df.index)), errors="coerce")
    df["_has_flow"] = (dur_raw.notna() | orig_raw.notna() | resp_raw.notna()).astype(int)
    df["_dur"] = dur_raw.fillna(0.0)
    df["_orig_b"] = orig_raw.fillna(0.0)
    df["_resp_b"] = resp_raw.fillna(0.0)

    df = df.sort_values(["source_system", "source_ip", "window_start", "_ts"]).reset_index(drop=True)
    records: list[dict[str, Any]] = []
    for (src_sys, src_ip, ws), grp in df.groupby(
        ["source_system", "source_ip", "window_start"], sort=True
    ):
        n = len(grp)
        succs = int((grp["_outcome"] == "success").sum())
        fails = int((grp["_outcome"] == "failed").sum())
        top_dst = str(grp["_eff_dst"].mode().iloc[0]) if n > 0 else ""
        records.append({
            "source_system": str(src_sys),
            "source_ip": str(src_ip),
            "window_start": ws.to_pydatetime(),
            "window_end": (ws + pd.Timedelta(seconds=window_sec)).to_pydatetime(),
            "total_session_count": n,
            "success_login_count": succs,
            "failed_login_count": fails,
            "success_login_ratio": succs / max(n, 1),
            "session_rate": n / float(window_sec),
            "unique_dst_ip_count": int(grp["_eff_dst"].nunique()),
            "unique_dst_port_count": int(grp["_eff_port"].nunique()),
            "dst_ip_entropy": shannon_entropy(grp["_eff_dst"].to_numpy()),
            "dst_port_entropy": shannon_entropy(grp["_eff_port"].to_numpy()),
            "duration_mean": float(grp["_dur"].mean()),
            "orig_bytes_mean": float(grp["_orig_b"].mean()),
            "resp_bytes_mean": float(grp["_resp_b"].mean()),
            "off_hours_ratio": float(grp["_off_hours"].mean()),
            "flow_metrics_present": int(grp["_has_flow"].sum()),
            "ts_list": grp["_ts_sec"].tolist(),
            "top_dst_ip": top_dst,
            "event_ids": grp["event_id"].astype(str).tolist()[:MAX_EVENT_IDS]
            if "event_id" in grp.columns
            else [],
        })

    enriched = _apply_t1078_history(records, initial_past_counts=initial_past_counts)
    rows = [
        {
            "source_system": item["source_system"],
            "source_ip": item["entity_key"],
            "window_start": item["window_start"],
            **item["features"],
        }
        for item in enriched
    ]
    return pd.DataFrame(rows, columns=["source_system", "source_ip", "window_start", *T1078_FEATURES])


def check_t1078_guardrail(features: dict[str, float], guardrails: dict[str, Any]) -> tuple[bool, str]:
    min_success = int(guardrails.get("min_success_logins", 1))
    success = safe_float(features.get("success_login_count"))
    if success < min_success:
        return False, f"success_login_count={int(success)} < min_success_logins={min_success}"
    return True, "ok"
