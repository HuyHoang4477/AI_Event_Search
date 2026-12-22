"""API endpoints for MITRE ATT&CK ML models (T1046, T1110, T1078).

Provides:
  - GET  /api/ml/models    : registry status, checksum verification, tenant modes
  - PUT  /api/ml/settings  : lead/admin 3-mode switch (shadow | advisory | hybrid)
  - GET  /api/ml/scores    : tenant-scoped ML scores & alerts (soc_explorer_<tenant>)
  - POST /api/ml/score     : lead/admin bounded on-demand batch scoring (<= 7 days)
"""

from __future__ import annotations

from contextlib import closing
import datetime as dt
import json
import logging
from typing import Literal

import clickhouse_connect
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from app.api.deps import CurrentUser, current_user
from app.config import settings
from app.data.pipeline import admin_client
from app.ml.registry import SUPPORTED_TECHNIQUES, inspect_registered_models
from app.ml.scorer import score_all
from app.ml.settings_store import (
    VALID_UI_MODES,
    get_tenant_ml_modes,
    set_tenant_ml_mode,
    summarize_effective_mode,
)
from app.query.executor import (
    QueryError,
    data_max_timestamp,
    invalidate_now_cache,
    run_rows,
)

log = logging.getLogger("aes.ml.api")
router = APIRouter(prefix="/api/ml", tags=["ml"])

_ML_QUESTIONS: dict[str, str] = {
    "T1046": "Kiểm tra hành vi rà quét dịch vụ mạng (T1046) từ IP {ip} trong 24 giờ qua",
    "T1110": "Kiểm tra dấu hiệu dò mật khẩu (T1110) từ IP {ip} trong 24 giờ qua",
    "T1078": "Kiểm tra hoạt động đăng nhập đáng ngờ (T1078) từ IP {ip} trong 24 giờ qua",
}


class MlSettingUpdate(BaseModel):
    technique_id: Literal["T1046", "T1110", "T1078", "ALL"]
    mode: Literal["shadow", "advisory", "hybrid"]


class MlScoreRequest(BaseModel):
    techniques: list[str] | None = None
    hours: int = Field(default=24, ge=1, le=168)
    source_system: str | None = None
    limit: int | None = Field(default=None, ge=1, le=10000)


def _require_lead(user: CurrentUser) -> None:
    if not user.is_lead:
        raise HTTPException(
            403,
            "Chỉ Trưởng nhóm / Trưởng ca SOC hoặc Quản trị viên mới được thay đổi chế độ hoặc kích hoạt chấm điểm ML.",
        )


def _esc(v: str) -> str:
    return v.replace("\\", "\\\\").replace("'", "''")


def _utc_iso(v) -> str | None:
    s = str(v or "").strip()
    return (s.replace(" ", "T") + "Z") if s and not s.startswith("1970") else None


@router.get("/models")
def list_ml_models(user: CurrentUser = Depends(current_user)) -> dict:
    """Trạng thái 3 model MITRE trong registry + chế độ vận hành hiện tại của tenant."""
    modes = get_tenant_ml_modes(user.tenant_id)
    overall_mode, affects_alerts = summarize_effective_mode(modes)
    models = inspect_registered_models()
    for item in models:
        item["mode"] = modes.get(item["technique_id"], "shadow")
    return {
        "enabled": settings.ml_shadow_enabled,
        "overall_mode": overall_mode,
        "affects_alerts": affects_alerts,
        "modes": modes,
        "valid_modes": list(VALID_UI_MODES),
        "items": models,
    }


@router.put("/settings")
def update_ml_settings(
    body: MlSettingUpdate,
    user: CurrentUser = Depends(current_user),
) -> dict:
    """Đổi chế độ ML (`shadow` | `advisory` | `hybrid`) cho 1 kỹ thuật hoặc tất cả (Trưởng nhóm/ca SOC hoặc admin)."""
    _require_lead(user)
    try:
        modes = set_tenant_ml_mode(
            user.tenant_id,
            body.technique_id,
            body.mode,
            actor_id=user.user_id,
        )
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from None
    except Exception as exc:  # noqa: BLE001
        log.exception("ml.settings_update_failed tenant=%s", user.tenant_id)
        raise HTTPException(500, f"Không lưu được cấu hình chế độ ML: {type(exc).__name__}") from None

    overall_mode, affects_alerts = summarize_effective_mode(modes)
    return {
        "tenant_id": user.tenant_id,
        "technique_id": body.technique_id,
        "mode": body.mode,
        "modes": modes,
        "overall_mode": overall_mode,
        "affects_alerts": affects_alerts,
    }


@router.get("/scores")
def list_ml_scores(
    technique: str = Query(""),
    only_alerts: bool = Query(True),
    limit: int = Query(50, ge=1, le=200),
    user: CurrentUser = Depends(current_user),
) -> dict:
    """Xem các cửa sổ đã chấm điểm ML của tenant (chạy qua tài khoản soc_explorer_<tenant>)."""
    tid = technique.strip().upper()
    if tid and tid not in SUPPORTED_TECHNIQUES:
        raise HTTPException(400, f"Kỹ thuật không hợp lệ: {technique}")

    tenant = _esc(user.tenant_id)
    tech_filter = (
        f"AND technique_id = '{tid}'"
        if tid
        else "AND technique_id IN ('T1046', 'T1110', 'T1078')"
    )
    alert_filter = "AND would_alert = 1 AND guardrail_passed = 1" if only_alerts else ""

    sql = f"""
SELECT score_id, technique_id, source_system, entity_key, destination_ip,
       window_start, window_end, scored_at, model_name, model_version,
       would_alert, guardrail_passed, scoring_mode, round(score, 4) AS score,
       round(threshold, 4) AS threshold, severity, feature_snapshot
FROM soc.soc_ml_shadow_scores FINAL
WHERE tenant_id = '{tenant}'
  AND scored_at >= now() - INTERVAL 30 DAY
  {tech_filter}
  {alert_filter}
ORDER BY scored_at DESC, score DESC
LIMIT {int(limit)}
""".strip()

    try:
        res = run_rows(sql, user.tenant_id)
    except QueryError as exc:
        raise HTTPException(400, str(exc)[:200]) from None

    items = []
    for row in res.rows:
        rec = dict(zip(res.columns, row))
        raw_snap = rec.get("feature_snapshot") or "{}"
        try:
            snap = json.loads(raw_snap) if isinstance(raw_snap, str) else raw_snap
        except json.JSONDecodeError:
            snap = {}
        ip = str(rec.get("entity_key") or "")
        t_code = str(rec.get("technique_id") or "")
        q_tpl = _ML_QUESTIONS.get(t_code, "IP {ip} đã làm gì trong 24 giờ qua?")
        items.append({
            "score_id": rec.get("score_id"),
            "technique_id": t_code,
            "source_system": rec.get("source_system"),
            "source_ip": ip,
            "destination_ip": rec.get("destination_ip") or "",
            "window_start": _utc_iso(rec.get("window_start")),
            "window_end": _utc_iso(rec.get("window_end")),
            "scored_at": _utc_iso(rec.get("scored_at")),
            "model_name": rec.get("model_name"),
            "model_version": rec.get("model_version"),
            "would_alert": bool(rec.get("would_alert")),
            "guardrail_passed": bool(rec.get("guardrail_passed")),
            "scoring_mode": rec.get("scoring_mode") or "shadow",
            "score": float(rec.get("score") or 0.0),
            "threshold": float(rec.get("threshold") or 0.0),
            "severity": rec.get("severity") or "none",
            "feature_snapshot": snap,
            "question": q_tpl.format(ip=ip) if ip else None,
        })
    return {"items": items}


@router.post("/score")
def trigger_ml_scoring(
    body: MlScoreRequest,
    user: CurrentUser = Depends(current_user),
) -> dict:
    """Chấm điểm ML theo yêu cầu trên cửa sổ giới hạn (tối đa 7 ngày, Trưởng nhóm/ca SOC hoặc admin)."""
    _require_lead(user)
    if not settings.ml_shadow_enabled:
        raise HTTPException(
            400,
            "Chấm điểm ML đang tắt. Đặt ML_SHADOW_ENABLED=true trong môi trường backend.",
        )

    techs = (
        [t.strip().upper() for t in body.techniques if t and t.strip()]
        if body.techniques
        else list(SUPPORTED_TECHNIQUES)
    )
    unknown = [t for t in techs if t not in SUPPORTED_TECHNIQUES]
    if not techs or unknown:
        raise HTTPException(400, f"Kỹ thuật ML không hợp lệ: {unknown or techs}")

    try:
        anchor = data_max_timestamp(user.tenant_id)
    except Exception:  # noqa: BLE001
        anchor = dt.datetime.now(dt.timezone.utc)
    end = anchor + dt.timedelta(seconds=1)
    start = anchor - dt.timedelta(hours=body.hours)

    ai_user, ai_password = settings.clickhouse_ai_credentials(user.tenant_id)
    reader = clickhouse_connect.get_client(
        host=settings.clickhouse_host,
        port=settings.clickhouse_port,
        database=settings.clickhouse_database,
        username=ai_user,
        password=ai_password,
        autogenerate_session_id=False,
    )
    try:
        with closing(reader), closing(admin_client()) as writer:
            result = score_all(
                user.tenant_id,
                start,
                end,
                techniques=techs,
                source_system=body.source_system,
                reader=reader,
                writer=writer,
                limit=body.limit,
            )
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from None
    except Exception as exc:  # noqa: BLE001
        log.exception("ml.score_failed tenant=%s", user.tenant_id)
        raise HTTPException(500, f"Lỗi khi chấm điểm ML: {str(exc)[:200]}") from None

    invalidate_now_cache(user.tenant_id)

    try:
        from app.db.engine import connection

        with connection() as conn:
            conn.execute(
                """
                INSERT INTO audit_log (tenant_id, user_id, action, prompt, guardrail_verdict, row_count)
                VALUES (%s, %s, 'ml_scored', %s, 'ok', %s)
                """,
                (
                    user.tenant_id,
                    user.user_id,
                    f"ML score {','.join(techs)} ({body.hours}h)",
                    int(result.get("total_windows_scored") or 0),
                ),
            )
    except Exception:  # noqa: BLE001
        log.debug("ml.audit_log_skipped tenant=%s", user.tenant_id)

    return result
