#!/usr/bin/env python3
"""Collect structured phase evidence (telemetry, SQL probes, ML scores) for AES lab runs.

Designed to run inside the `aes-lab` backend container (or locally against ClickHouse)
so PowerShell lab helpers can save machine-readable JSON per phase without manual UI steps.
"""
from __future__ import annotations

import argparse
from contextlib import closing
import datetime as dt
import json
from pathlib import Path
import re
import sys
import time
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import clickhouse_connect

from app.config import settings
from app.data.pipeline import admin_client
from app.detect.probes import PROBES
from app.ml.registry import SUPPORTED_TECHNIQUES
from app.ml.scorer import score_all
from app.query.executor import QueryError, run_aggregate


def _parse_utc(value: str) -> dt.datetime:
    parsed = dt.datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        raise argparse.ArgumentTypeError("Timestamp must include timezone (e.g. Z or +00:00)")
    return parsed.astimezone(dt.timezone.utc)


def _esc(val: str) -> str:
    return val.replace("\\", "\\\\").replace("'", "\\'")


def _ch_ts(ts: dt.datetime) -> str:
    return ts.astimezone(dt.timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def _iso_utc(val: Any) -> str | None:
    if val is None:
        return None
    if isinstance(val, dt.datetime):
        if val.tzinfo is None:
            val = val.replace(tzinfo=dt.timezone.utc)
        return val.astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    text = str(val).strip()
    if not text or text.startswith("1970"):
        return None
    return text.replace(" ", "T") + ("Z" if not text.endswith("Z") else "")


def _json_safe(val: Any) -> Any:
    if isinstance(val, dt.datetime):
        return _iso_utc(val)
    if isinstance(val, (str, int, float, bool)) or val is None:
        return val
    return str(val)


def collect_telemetry(
    tenant: str,
    start: dt.datetime,
    end: dt.datetime,
    *,
    source_system: str | None = None,
    wait_seconds: int = 45,
    poll_interval: float = 3.0,
    settle_seconds: float = 5.0,
) -> dict[str, Any]:
    """Poll ClickHouse until telemetry arrives for the window, returning aggregate counts."""
    lo = _ch_ts(start - dt.timedelta(seconds=5))
    hi = _ch_ts(end + dt.timedelta(seconds=5))
    safe_tenant = _esc(tenant)

    sql = f"""
SELECT source_system,
       count()                 AS event_count,
       uniqExact(source_ip)    AS distinct_src_ips,
       uniqExact(user_name)    AS distinct_users,
       min(timestamp)          AS min_ts,
       max(timestamp)          AS max_ts
FROM soc.soc_unified_events
WHERE tenant_id = '{safe_tenant}'
  AND timestamp BETWEEN '{lo}' AND '{hi}'
GROUP BY source_system
ORDER BY event_count DESC
""".strip()

    t_begin = time.perf_counter()
    deadline = t_begin + max(0, wait_seconds)
    by_source: list[dict[str, Any]] = []
    expected_events = 0
    total_events = 0
    error = ""
    settled = False

    while True:
        try:
            res = run_aggregate(sql, tenant, verified=True, provenance="lab_telemetry_check")
            by_source = [
                {
                    "source_system": str(row[0] or ""),
                    "event_count": int(row[1] or 0),
                    "distinct_src_ips": int(row[2] or 0),
                    "distinct_users": int(row[3] or 0),
                    "min_ts": _iso_utc(row[4]),
                    "max_ts": _iso_utc(row[5]),
                }
                for row in res.rows
            ]
            total_events = sum(item["event_count"] for item in by_source)
            if source_system:
                expected_events = sum(
                    item["event_count"]
                    for item in by_source
                    if item["source_system"] == source_system
                )
            else:
                expected_events = total_events
            error = ""
        except QueryError as exc:
            error = str(exc)
            by_source = []
            total_events = 0
            expected_events = 0

        if expected_events > 0:
            if not settled and settle_seconds > 0:
                settled = True
                time.sleep(settle_seconds)
                continue
            break

        if time.perf_counter() >= deadline:
            break
        time.sleep(max(0.5, poll_interval))

    elapsed_ms = int((time.perf_counter() - t_begin) * 1000)
    return {
        "tenant": tenant,
        "window_from": _iso_utc(start),
        "window_to": _iso_utc(end),
        "expected_source_system": source_system,
        "telemetry_ok": expected_events > 0 and not error,
        "wait_elapsed_ms": elapsed_ms,
        "total_events": total_events,
        "expected_source_events": expected_events,
        "by_source": by_source,
        "error": error,
    }


def collect_probes(
    tenant: str,
    start: dt.datetime,
    end: dt.datetime,
    *,
    source_system: str | None = None,
) -> dict[str, Any]:
    """Run all deterministic SQL probes on minute-aligned window boundaries."""
    # v_scan_1m / v_auth_1m use 1-minute floored buckets; floor start so we never drop the active bucket.
    t0 = start.replace(second=0, microsecond=0) - dt.timedelta(minutes=1)
    t1 = end.replace(second=0, microsecond=0) + dt.timedelta(minutes=1)
    sources = [source_system] if source_system else None

    results: dict[str, Any] = {}
    triggered_techniques: list[str] = []
    total_ms = 0

    for tid, fn in PROBES.items():
        p0 = time.perf_counter()
        pr = fn(tenant, t0, t1, sources=sources)
        dur_ms = int((time.perf_counter() - p0) * 1000)
        total_ms += dur_ms
        if pr.triggered:
            triggered_techniques.append(tid)

        rows_out: list[dict[str, Any]] = []
        if pr.result and pr.result.rows:
            cols = list(pr.result.columns)
            for row in pr.result.rows[:20]:
                rows_out.append({c: _json_safe(v) for c, v in zip(cols, row)})

        results[tid] = {
            "technique_id": tid,
            "name": pr.name,
            "tactic": pr.tactic,
            "triggered": bool(pr.triggered),
            "row_count": pr.row_count,
            "thresholds": pr.thresholds,
            "rows": rows_out,
            "error": pr.error,
            "duration_ms": dur_ms,
        }

    return {
        "tenant": tenant,
        "window_from": _iso_utc(t0),
        "window_to": _iso_utc(t1),
        "source_system": source_system,
        "triggered_techniques": triggered_techniques,
        "any_triggered": bool(triggered_techniques),
        "total_duration_ms": total_ms,
        "probes": results,
    }


def collect_ml(
    tenant: str,
    start: dt.datetime,
    end: dt.datetime,
    *,
    techniques: list[str],
    source_system: str | None = None,
    limit: int | None = None,
    lookback_days: int | None = None,
) -> dict[str, Any]:
    """Run ML batch scoring and query detailed per-window scores from ClickHouse."""
    if not settings.ml_shadow_enabled:
        raise RuntimeError("ML_SHADOW_ENABLED must be true to collect ML scores.")

    t0 = start - dt.timedelta(seconds=5)
    t1 = end + dt.timedelta(seconds=5)

    ai_user, ai_password = settings.clickhouse_ai_credentials(tenant)
    reader = clickhouse_connect.get_client(
        host=settings.clickhouse_host,
        port=settings.clickhouse_port,
        database=settings.clickhouse_database,
        username=ai_user,
        password=ai_password,
        autogenerate_session_id=False,
    )

    p0 = time.perf_counter()
    with closing(reader), closing(admin_client()) as writer:
        score_summary = score_all(
            tenant,
            t0,
            t1,
            techniques=techniques,
            source_system=source_system,
            reader=reader,
            writer=writer,
            limit=limit,
            lookback_days=lookback_days,
        )
    duration_ms = int((time.perf_counter() - p0) * 1000)

    # Read back detailed window scores for the scored window via soc_ai_<tenant>
    safe_tenant = _esc(tenant)
    lo = _ch_ts(t0 - dt.timedelta(seconds=30))
    hi = _ch_ts(t1 + dt.timedelta(seconds=30))
    tech_list = ", ".join(f"'{_esc(t)}'" for t in techniques)
    src_clause = f" AND source_system = '{_esc(source_system)}'" if source_system else ""

    agg_sql = f"""
SELECT technique_id,
       count()                                                  AS windows_scored,
       countIf(score >= threshold)                              AS windows_above_threshold,
       countIf(would_alert = 1 AND guardrail_passed = 1)        AS windows_triggered,
       countIf(score >= threshold AND guardrail_passed = 0)     AS guardrail_blocked_count,
       round(max(score), 4)                                     AS max_score,
       round(avg(score), 4)                                     AS avg_score,
       round(max(threshold), 4)                                 AS ml_threshold,
       argMax(model_name, score)                                AS model_name,
       argMax(model_version, score)                             AS model_version,
       argMax(entity_key, score)                                AS top_entity,
       argMax(severity, score)                                  AS top_severity
FROM soc.soc_ml_shadow_scores FINAL
WHERE tenant_id = '{safe_tenant}'
  AND technique_id IN ({tech_list})
  AND window_end >= '{lo}'
  AND window_start <= '{hi}'{src_clause}
GROUP BY technique_id
""".strip()

    per_technique: dict[str, Any] = {}
    query_error = ""
    try:
        agg_res = run_aggregate(agg_sql, tenant, verified=True, provenance="lab_ml_summary")
        for row in agg_res.rows:
            rec = dict(zip(agg_res.columns, row))
            tid = str(rec["technique_id"])
            win_triggered = int(rec["windows_triggered"] or 0)
            per_technique[tid] = {
                "technique_id": tid,
                "windows_scored": int(rec["windows_scored"] or 0),
                "windows_above_threshold": int(rec["windows_above_threshold"] or 0),
                "windows_triggered": win_triggered,
                "guardrail_blocked_count": int(rec["guardrail_blocked_count"] or 0),
                "triggered": win_triggered > 0,
                "max_score": float(rec["max_score"] or 0.0),
                "avg_score": float(rec["avg_score"] or 0.0),
                "threshold": float(rec["ml_threshold"] or 0.0),
                "model_name": str(rec["model_name"] or ""),
                "model_version": str(rec["model_version"] or ""),
                "top_entity": str(rec["top_entity"] or ""),
                "top_severity": str(rec["top_severity"] or "none"),
            }
    except QueryError as exc:
        query_error = str(exc)

    for tid in techniques:
        per_technique.setdefault(
            tid,
            {
                "technique_id": tid,
                "windows_scored": 0,
                "windows_above_threshold": 0,
                "windows_triggered": 0,
                "guardrail_blocked_count": 0,
                "triggered": False,
                "max_score": None,
                "avg_score": None,
                "threshold": None,
                "model_name": "",
                "model_version": "",
                "top_entity": "",
                "top_severity": "none",
            },
        )

    triggered_techs = [tid for tid, info in per_technique.items() if info["triggered"]]
    return {
        "tenant": tenant,
        "window_from": _iso_utc(t0),
        "window_to": _iso_utc(t1),
        "source_system": source_system,
        "techniques": techniques,
        "duration_ms": duration_ms,
        "triggered_techniques": triggered_techs,
        "any_triggered": bool(triggered_techs),
        "per_technique": per_technique,
        "scorer_raw": score_summary,
        "query_error": query_error,
    }


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--action",
        required=True,
        choices=["telemetry", "probes", "ml"],
        help="Which evidence layer to collect.",
    )
    parser.add_argument("--tenant", required=True)
    parser.add_argument("--from", dest="start", required=True, type=_parse_utc)
    parser.add_argument("--to", dest="end", required=True, type=_parse_utc)
    parser.add_argument("--source-system", default=None)
    parser.add_argument("--techniques", default=",".join(SUPPORTED_TECHNIQUES))
    parser.add_argument("--wait-seconds", type=int, default=45)
    parser.add_argument("--poll-interval", type=float, default=3.0)
    parser.add_argument("--settle-seconds", type=float, default=5.0)
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument("--lookback-days", type=int, default=None)
    args = parser.parse_args()

    if not re.fullmatch(r"[a-z][a-z0-9_-]{0,99}", args.tenant):
        parser.error("Invalid tenant id")
    if args.end <= args.start:
        parser.error("--to must be after --from")

    if args.action == "telemetry":
        out = collect_telemetry(
            args.tenant,
            args.start,
            args.end,
            source_system=args.source_system,
            wait_seconds=args.wait_seconds,
            poll_interval=args.poll_interval,
            settle_seconds=args.settle_seconds,
        )
    elif args.action == "probes":
        out = collect_probes(
            args.tenant,
            args.start,
            args.end,
            source_system=args.source_system,
        )
    else:
        techs = [t.strip().upper() for t in args.techniques.split(",") if t.strip()]
        unknown = [t for t in techs if t not in SUPPORTED_TECHNIQUES]
        if not techs or unknown:
            parser.error(f"Invalid techniques: {unknown or techs}")
        out = collect_ml(
            args.tenant,
            args.start,
            args.end,
            techniques=techs,
            source_system=args.source_system,
            limit=args.limit,
            lookback_days=args.lookback_days,
        )

    print(json.dumps(out, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
