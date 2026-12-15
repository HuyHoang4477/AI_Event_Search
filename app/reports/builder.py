"""Dựng payload báo cáo tất định từ dữ liệu đã lưu và kiểm chứng.

Không gọi lại LLM khi xuất báo cáo: mọi số liệu, truy vấn SQL, đánh giá an
ninh và trạng thái kiểm chứng bằng chứng đều đọc trực tiếp từ `RunState`
(PostgreSQL) hoặc snapshot Dashboard (ClickHouse).
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
from typing import Any

from app.agents.state import RunState, RunStatus


def canonical_sha256(payload: dict[str, Any]) -> str:
    """Băm SHA-256 tất định trên nội dung báo cáo (loại trường integrity)."""
    clean = {k: v for k, v in payload.items() if k != "integrity"}
    raw = json.dumps(clean, ensure_ascii=False, sort_keys=True,
                     separators=(",", ":"), default=str).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def _extract_turn(run: RunState, *, rows_limit: int) -> dict[str, Any]:
    """Trích 1 lượt điều tra đã hoàn tất thành khối dữ liệu báo cáo chuẩn."""
    if run.status != RunStatus.DONE:
        raise ValueError(
            f"Lượt điều tra {run.run_id} chưa hoàn thành (status={run.status.value}); "
            "chỉ xuất báo cáo cho các lượt đã hoàn tất."
        )

    ans = run.answer if isinstance(run.answer, dict) else {}
    res = run.result if isinstance(run.result, dict) else {}
    asm = run.assessment if isinstance(run.assessment, dict) else {}
    grd = run.guardrail if isinstance(run.guardrail, dict) else {}
    ev = run.evidence_verification if isinstance(run.evidence_verification, dict) else {}
    usage = (run.token_usage.model_dump()
             if hasattr(run.token_usage, "model_dump")
             else (run.token_usage if isinstance(run.token_usage, dict) else None))

    columns = list(res.get("columns") or [])
    all_rows = list(res.get("rows") or [])
    rows = all_rows[:rows_limit]
    total_rows = int(res.get("row_count") or len(all_rows))

    # Ưu tiên câu SQL thực sự đã chạy (nếu chuyên viên có chỉnh tay trước khi duyệt).
    sql_executed = (run.edited_sql or run.sql or "").strip()

    # Thu thập các phát hiện an ninh & khuyến nghị từ SecurityAgent.
    findings = list(asm.get("findings") or asm.get("techniques") or [])
    recommendations = list(asm.get("recommendations") or asm.get("next_steps") or [])
    severity = str(asm.get("severity") or asm.get("risk_level") or "info")
    summary_text = str(
        ans.get("summary") or ans.get("answer") or asm.get("summary") or ""
    ).strip()
    highlights = list(ans.get("highlights") or ans.get("key_points") or [])

    return {
        "run_id": run.run_id,
        "turn_index": run.turn_index,
        "prompt": run.prompt,
        "language": run.language,
        "llm_provider": run.llm_provider,
        "llm_model": run.llm_model,
        "token_usage": usage,
        "executive_summary": {
            "answer": summary_text,
            "highlights": highlights,
            "severity": severity,
            "evidence_verified": ev.get("ok") if "ok" in ev else ev.get("verified"),
            "evidence_notes": ev.get("issues") or ev.get("warnings") or [],
        },
        "query_transparency": {
            "sql_executed": sql_executed,
            "sql_edited_by_human": bool(run.edited_sql),
            "approved_by": run.approved_by,
            "approved_at": (run.approved_at.isoformat()
                            if isinstance(run.approved_at, dt.datetime)
                            else run.approved_at),
            "guardrail_ok": grd.get("ok"),
            "guardrail_reasons": list(grd.get("reasons") or []),
            "row_count": total_rows,
        },
        "results": {
            "columns": columns,
            "rows": rows,
            "total_rows": total_rows,
            "truncated": len(all_rows) > len(rows),
            "chart": run.chart if isinstance(run.chart, dict) else None,
        },
        "security_findings": {
            "severity": severity,
            "summary": str(asm.get("summary") or ""),
            "findings": findings,
            "recommendations": recommendations,
        },
    }


def build_investigation_payload(
    *,
    tenant_id: str,
    created_by: str,
    runs: list[RunState],
    title: str | None = None,
    rows_limit: int = 200,
    generated_at: dt.datetime | None = None,
) -> dict[str, Any]:
    """Dựng payload chuẩn cho Investigation Report (1 lượt hoặc cả phiên)."""
    if not runs:
        raise ValueError("Không có lượt điều tra nào để xuất báo cáo.")
    rows_limit = max(1, min(int(rows_limit), 1000))

    for r in runs:
        if r.tenant_id != tenant_id:
            raise PermissionError("Không được phép xuất lượt điều tra của khách hàng khác.")

    turns = [_extract_turn(r, rows_limit=rows_limit) for r in runs]
    first = runs[0]
    default_title = (
        f"Báo cáo Điều tra SOC: {first.prompt[:80]}"
        if len(runs) == 1
        else f"Báo cáo Phiên Điều tra SOC ({len(runs)} lượt): {first.prompt[:60]}"
    )
    now = generated_at or dt.datetime.now(dt.timezone.utc)

    payload: dict[str, Any] = {
        "schema_version": "report.v1",
        "report_type": "investigation",
        "title": (title or default_title).strip(),
        "metadata": {
            "tenant_id": tenant_id,
            "created_by": created_by,
            "generated_at_utc": now.astimezone(dt.timezone.utc).isoformat(),
            "session_id": first.session_id,
            "run_ids": [r.run_id for r in runs],
            "turn_count": len(turns),
            "investigation_architecture": "LLM + RAG + IR-to-SQL Guardrail + HITL",
            "raw_logs_included": False,
        },
        "turns": turns,
    }
    payload["integrity"] = {"content_sha256": canonical_sha256(payload)}
    return payload


def build_dashboard_summary_payload(
    *,
    tenant_id: str,
    created_by: str,
    overview_data: dict[str, Any],
    hours: int,
    source: str = "",
    hide_system: bool = True,
    title: str | None = None,
    generated_at: dt.datetime | None = None,
) -> dict[str, Any]:
    """Dựng payload chuẩn cho Báo cáo Tổng quan SOC (SOC Period Summary)."""
    now = generated_at or dt.datetime.now(dt.timezone.utc)
    scope_label = f"nguồn {source}" if source else "tất cả nguồn"
    default_title = f"Báo cáo Tổng quan SOC ({hours} giờ gần nhất · {scope_label})"

    ml_raw = overview_data.get("ml_shadow") or {}
    ml_mode = str(ml_raw.get("mode") or "shadow")
    ml_modes = dict(ml_raw.get("modes") or {})
    ml_affects = bool(ml_raw.get("affects_alerts", False))
    if ml_affects:
        mode_summary = ", ".join(f"{k}={v}" for k, v in sorted(ml_modes.items())) or ml_mode
        ml_disclaimer = (
            f"Tín hiệu ML (MITRE T1046/T1110/T1078) đang bật chế độ bổ trợ Security Agent "
            f"({mode_summary}) với guardrail chống báo động giả và kiểm chứng bằng chứng."
        )
    else:
        ml_disclaimer = (
            "Số liệu ML Shadow chỉ mang tính quan sát thử nghiệm, "
            "không tạo cảnh báo và không ảnh hưởng kết luận của Security Agent."
        )
    ml_shadow = {
        "mode": ml_mode,
        "modes": ml_modes,
        "affects_alerts": ml_affects,
        "disclaimer": ml_disclaimer,
        "items": list(ml_raw.get("items") or []),
    }

    payload: dict[str, Any] = {
        "schema_version": "report.v1",
        "report_type": "dashboard_summary",
        "title": (title or default_title).strip(),
        "metadata": {
            "tenant_id": tenant_id,
            "created_by": created_by,
            "generated_at_utc": now.astimezone(dt.timezone.utc).isoformat(),
            "filters": {
                "hours": hours,
                "source": source or "all",
                "hide_system": hide_system,
            },
            "anchored_to": (overview_data.get("summary") or {}).get("anchored_to"),
        },
        "summary": overview_data.get("summary") or {},
        "previous_period": overview_data.get("previous") or {},
        "signals": list(overview_data.get("signals") or []),
        "sources": list(overview_data.get("sources") or []),
        "top_entities": list(overview_data.get("top") or []),
        "by_category": list(overview_data.get("by_category") or []),
        "by_outcome": list(overview_data.get("by_outcome") or []),
        "ml_shadow": ml_shadow,
    }
    payload["integrity"] = {"content_sha256": canonical_sha256(payload)}
    return payload
