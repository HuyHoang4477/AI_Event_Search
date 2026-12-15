"""Multi-technique MITRE ML batch scoring engine (T1046, T1110, T1078).

Replaces the legacy Unified_SOC_ML 30-second LightGBM shadow path with the 3
dedicated MITRE ATT&CK models imported from `notebooks/split/`:
  - T1046: Network Service Discovery (60s window, 15 features, min_events >= 5)
  - T1110: Brute Force (300s window, 12 features, min_failed_attempts >= 3)
  - T1078: Valid Accounts (300s window, 16 features, min_success_logins >= 1)

Reads ONLY structured/numeric columns from `soc.soc_unified_events` via tenant
read-only credentials (`soc_ai_<tenant>`) and writes idempotent scores to
`soc.soc_ml_shadow_scores` using `soc_admin`. Never accesses raw logs or text.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import math
import uuid
from collections.abc import Sequence
from typing import Any

from app.config import settings
from app.ml.features import EXTRACTORS, GUARDRAILS
from app.ml.features.common import safe_float
from app.ml.registry import (
    SUPPORTED_TECHNIQUES,
    ModelBundle,
    load_technique_model,
)
from app.ml.settings_store import get_tenant_ml_modes

INSERT_COLUMNS: list[str] = [
    "score_id",
    "tenant_id",
    "source_system",
    "detection_domain",
    "technique_id",
    "detection_scope",
    "entity_type",
    "entity_key",
    "destination_ip",
    "window_start",
    "window_end",
    "scored_at",
    "model_name",
    "model_version",
    "feature_version",
    "would_alert",
    "guardrail_passed",
    "scoring_mode",
    "score",
    "threshold",
    "severity",
    "feature_snapshot",
    "event_ids",
    "run_id",
]


def classify_severity(score: float, bundle: ModelBundle, guardrail_passed: bool) -> str:
    if not guardrail_passed or score < bundle.decision_threshold:
        return "none"
    if score >= bundle.severity_thresholds.get("high", 0.85):
        return "high"
    return "medium"


def build_score_id(
    *,
    tenant: str,
    technique_id: str,
    source_system: str,
    entity_key: str,
    window_start: dt.datetime,
    window_seconds: int,
    model_version: str,
) -> str:
    identity = "|".join((
        tenant,
        technique_id,
        source_system,
        entity_key,
        window_start.isoformat(),
        str(window_seconds),
        model_version,
    ))
    return hashlib.sha256(identity.encode("utf-8")).hexdigest()


def _build_safe_snapshot(
    bundle: ModelBundle,
    features: dict[str, float],
    *,
    guardrail_passed: bool,
    guardrail_reason: str,
    snapshot_extra: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Allowlisted feature snapshot ONLY: numeric model features + safe boolean/code flags."""
    snap: dict[str, Any] = {
        name: round(safe_float(features.get(name)), 6)
        for name in bundle.features
    }
    if not guardrail_passed:
        snap["guardrail_blocked"] = True
        snap["guardrail_reason"] = guardrail_reason[:120]
    if snapshot_extra and snapshot_extra.get("missing_flow_metrics"):
        snap["missing_flow_metrics"] = True
    return snap


def score_technique(
    technique_id: str,
    tenant: str,
    start: dt.datetime,
    end: dt.datetime,
    *,
    source_system: str | None = None,
    reader,
    writer,
    limit: int | None = None,
    variant: str | None = None,
    scoring_mode: str | None = None,
    lookback_days: int | None = None,
) -> dict[str, Any]:
    """Score bounded time windows for one MITRE technique and persist to ClickHouse."""
    if not settings.ml_shadow_enabled:
        raise RuntimeError("ML đang tắt; đặt ML_SHADOW_ENABLED=true trước khi chấm điểm")

    tid = technique_id.strip().upper()
    if tid not in EXTRACTORS:
        raise ValueError(f"Kỹ thuật ML không được hỗ trợ: {technique_id}")

    eff_limit = limit or settings.ml_shadow_max_windows_per_run
    bundle = load_technique_model(tid, variant=variant, require_enabled=True)
    eff_mode = scoring_mode or get_tenant_ml_modes(tenant).get(tid, "shadow")

    extractor = EXTRACTORS[tid]
    guardrail_fn = GUARDRAILS[tid]
    windows = extractor(
        reader,
        tenant,
        start,
        end,
        source_system=source_system,
        limit=eff_limit,
        lookback_days=lookback_days,
    )
    run_id = str(uuid.uuid4())
    scored_at = dt.datetime.now(dt.timezone.utc)

    if not windows:
        return {
            "run_id": run_id,
            "technique_id": tid,
            "model_name": bundle.model_name,
            "model_version": bundle.model_version,
            "scoring_mode": eff_mode,
            "windows_scored": 0,
            "would_alert": 0,
            "guardrail_blocked": 0,
            "alert_rate": 0.0,
            "threshold": bundle.decision_threshold,
            "truncated": False,
            "scored_at": scored_at.isoformat(),
        }

    import pandas as pd

    feature_rows = [
        {name: safe_float(item["features"].get(name)) for name in bundle.features}
        for item in windows
    ]
    df_x = pd.DataFrame(feature_rows, columns=list(bundle.features))
    scores = bundle.predict_positive_proba(df_x)
    if not all(math.isfinite(float(s)) for s in scores):
        raise RuntimeError(f"Model {tid} trả score không hữu hạn; từ chối ghi batch")

    threshold = bundle.decision_threshold
    domain = str(bundle.metadata.get("domain") or ("network" if tid == "T1046" else "authentication"))
    scope_label = f"window_{bundle.window_seconds}s"

    insert_rows: list[list[Any]] = []
    alerts = 0
    blocked = 0

    for item, feat_map, raw_score in zip(windows, feature_rows, scores):
        score = float(raw_score)
        guardrail_ok, guardrail_reason = guardrail_fn(feat_map, bundle.guardrails)
        above = score >= threshold
        would_alert = 1 if (above and guardrail_ok) else 0
        if would_alert:
            alerts += 1
        elif above and not guardrail_ok:
            blocked += 1

        severity = classify_severity(score, bundle, guardrail_ok)
        score_id = build_score_id(
            tenant=tenant,
            technique_id=tid,
            source_system=item["source_system"],
            entity_key=item["entity_key"],
            window_start=item["window_start"],
            window_seconds=bundle.window_seconds,
            model_version=bundle.model_version,
        )
        snapshot = _build_safe_snapshot(
            bundle,
            feat_map,
            guardrail_passed=guardrail_ok,
            guardrail_reason=guardrail_reason,
            snapshot_extra=item.get("snapshot_extra"),
        )
        insert_rows.append([
            score_id,
            tenant,
            item["source_system"],
            domain,
            tid,
            scope_label,
            item["entity_type"],
            item["entity_key"],
            item["destination_ip"],
            item["window_start"],
            item["window_end"],
            scored_at,
            bundle.model_name,
            bundle.model_version,
            bundle.feature_version,
            would_alert,
            1 if guardrail_ok else 0,
            eff_mode,
            score,
            threshold,
            severity,
            json.dumps(snapshot, separators=(",", ":")),
            item["event_ids"],
            run_id,
        ])

    writer.insert(
        "soc.soc_ml_shadow_scores",
        insert_rows,
        column_names=INSERT_COLUMNS,
    )

    return {
        "run_id": run_id,
        "technique_id": tid,
        "model_name": bundle.model_name,
        "model_version": bundle.model_version,
        "scoring_mode": eff_mode,
        "windows_scored": len(windows),
        "would_alert": alerts,
        "guardrail_blocked": blocked,
        "alert_rate": float(alerts / len(windows)),
        "threshold": threshold,
        "truncated": len(windows) >= eff_limit,
        "scored_at": scored_at.isoformat(),
    }


def score_all(
    tenant: str,
    start: dt.datetime,
    end: dt.datetime,
    *,
    techniques: Sequence[str] | None = None,
    source_system: str | None = None,
    reader,
    writer,
    limit: int | None = None,
    lookback_days: int | None = None,
) -> dict[str, Any]:
    """Run batch scoring across the selected MITRE techniques (default: T1046, T1110, T1078)."""
    selected = (
        tuple(t.strip().upper() for t in techniques if t and t.strip())
        if techniques
        else SUPPORTED_TECHNIQUES
    )
    unknown = [t for t in selected if t not in EXTRACTORS]
    if not selected or unknown:
        raise ValueError(f"Kỹ thuật ML không hợp lệ: {unknown or selected}")

    tenant_modes = get_tenant_ml_modes(tenant)
    per_technique: dict[str, dict[str, Any]] = {}
    total_windows = 0
    total_alerts = 0
    total_blocked = 0

    for tid in selected:
        res = score_technique(
            tid,
            tenant,
            start,
            end,
            source_system=source_system,
            reader=reader,
            writer=writer,
            limit=limit,
            scoring_mode=tenant_modes.get(tid, "shadow"),
            lookback_days=lookback_days,
        )
        per_technique[tid] = res
        total_windows += int(res["windows_scored"])
        total_alerts += int(res["would_alert"])
        total_blocked += int(res["guardrail_blocked"])

    return {
        "tenant": tenant,
        "window_from": start.isoformat(),
        "window_to": end.isoformat(),
        "techniques": list(selected),
        "total_windows_scored": total_windows,
        "total_would_alert": total_alerts,
        "total_guardrail_blocked": total_blocked,
        "per_technique": per_technique,
    }
