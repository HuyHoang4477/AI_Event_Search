"""API tạo, liệt kê và tải xuống Báo cáo Điều tra & Tổng quan SOC.

Hỗ trợ 3 định dạng tải trực tiếp về máy:
  - `pdf`  : File PDF nhị phân (ReportLab + DejaVuSans Unicode tiếng Việt)
  - `md`   : Markdown có bảng số liệu & khối SQL
  - `json` : Snapshot JSON đầy đủ kèm `content_sha256` kiểm chứng
Ngoài ra cung cấp endpoint xuất CSV an toàn cho Nhật ký kiểm toán.
"""

from __future__ import annotations

import re
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response
from pydantic import BaseModel, Field

from app.agents import store as run_store
from app.agents.state import RunStatus
from app.agents.store import write_audit
from app.api.deps import CurrentUser, current_user
from app.api.routes_dashboard import overview as dashboard_overview
from app.db.engine import fetch_all
from app.reports import builder, renderers, store as report_store

router = APIRouter(prefix="/api/reports", tags=["reports"])

_SAFE_SLUG_RE = re.compile(r"[^A-Za-z0-9_-]+")


def _slug(text: str, fallback: str = "soc_report") -> str:
    s = _SAFE_SLUG_RE.sub("_", (text or "").strip()).strip("_")[:48]
    return s or fallback


class InvestigationReportReq(BaseModel):
    run_id: str | None = None
    session_id: str | None = None
    title: str | None = Field(default=None, max_length=200)
    rows_limit: int = Field(default=200, ge=1, le=1000)


class SummaryReportReq(BaseModel):
    hours: int = Field(default=24, ge=1, le=720)
    source: str = Field(default="", max_length=64)
    hide_system: bool = True
    title: str | None = Field(default=None, max_length=200)


@router.post("/investigation", status_code=201)
def create_investigation_report(
    body: InvestigationReportReq,
    user: CurrentUser = Depends(current_user),
) -> dict:
    """Tạo snapshot Báo cáo Điều tra từ 1 lượt (`run_id`) hoặc cả phiên (`session_id`)."""
    if not body.run_id and not body.session_id:
        raise HTTPException(400, "Cần truyền run_id hoặc session_id.")

    runs = []
    if body.run_id:
        run = run_store.load_run(body.run_id, user.tenant_id)
        if run is None:
            raise HTTPException(404, "Không tìm thấy lượt điều tra.")
        if run.user_id is not None and run.user_id != user.user_id and not user.is_lead:
            raise HTTPException(
                403,
                "Chỉ Trưởng nhóm / Trưởng ca SOC hoặc Quản trị viên mới được xuất báo cáo từ phiên điều tra của thành viên khác.",
            )
        if run.status != RunStatus.DONE:
            raise HTTPException(400, "Chỉ xuất báo cáo cho lượt điều tra đã hoàn tất.")
        runs = [run]
    else:
        meta = run_store.get_session_meta(body.session_id, user.tenant_id)
        if meta is None:
            raise HTTPException(404, "Không tìm thấy phiên điều tra.")
        if meta["user_id"] != user.user_id and not user.is_lead:
            raise HTTPException(
                403,
                "Chỉ Trưởng nhóm / Trưởng ca SOC hoặc Quản trị viên mới được xuất báo cáo từ phiên điều tra của thành viên khác.",
            )
        raw_runs = run_store.list_runs(body.session_id, user.tenant_id, limit=50)
        for item in raw_runs:
            if item.get("status") == RunStatus.DONE.value:
                loaded = run_store.load_run(str(item["id"]), user.tenant_id)
                if loaded is not None:
                    runs.append(loaded)
        if not runs:
            raise HTTPException(400, "Phiên này chưa có lượt điều tra nào hoàn tất.")

    try:
        payload = builder.build_investigation_payload(
            tenant_id=user.tenant_id,
            created_by=user.email,
            runs=runs,
            title=body.title,
            rows_limit=body.rows_limit,
        )
    except ValueError as e:
        raise HTTPException(400, str(e)) from None

    return report_store.create_report(
        tenant_id=user.tenant_id,
        created_by=user.user_id,
        report_type="investigation",
        title=payload["title"],
        payload=payload,
        source_run_id=body.run_id or runs[0].run_id,
        source_session_id=runs[0].session_id,
        filters={"rows_limit": body.rows_limit},
    )


@router.post("/summary", status_code=201)
def create_summary_report(
    body: SummaryReportReq,
    user: CurrentUser = Depends(current_user),
) -> dict:
    """Tạo snapshot Báo cáo Tổng quan SOC từ Dashboard hiện tại."""
    ov = dashboard_overview(
        hours=body.hours,
        field="source_ip",
        source=body.source,
        hide_system=body.hide_system,
        user=user,
    )
    payload = builder.build_dashboard_summary_payload(
        tenant_id=user.tenant_id,
        created_by=user.email,
        overview_data=ov,
        hours=body.hours,
        source=body.source,
        hide_system=body.hide_system,
        title=body.title,
    )
    return report_store.create_report(
        tenant_id=user.tenant_id,
        created_by=user.user_id,
        report_type="dashboard_summary",
        title=payload["title"],
        payload=payload,
        filters={
            "hours": body.hours,
            "source": body.source,
            "hide_system": body.hide_system,
        },
    )


@router.get("")
def list_reports(
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    user: CurrentUser = Depends(current_user),
) -> dict:
    """Liệt kê lịch sử báo cáo của khách hàng hiện tại."""
    items = report_store.list_reports(user.tenant_id, limit=limit, offset=offset)
    return {"items": items, "count": len(items)}


@router.get("/audit/csv")
def export_audit_csv(
    limit: int = Query(1000, ge=1, le=5000),
    action: str | None = None,
    user: CurrentUser = Depends(current_user),
) -> Response:
    """Xuất Nhật ký kiểm toán ra CSV an toàn (chống CSV Formula Injection)."""
    params: list = [user.tenant_id]
    where = "WHERE tenant_id = %s"
    if action:
        where += " AND action = %s"
        params.append(action)
    params.append(limit)
    rows = fetch_all(
        f"""
        SELECT id, created_at, user_id, run_id, action, prompt,
               sql_executed, guardrail_verdict, row_count, latency_ms
        FROM audit_log
        {where}
        ORDER BY created_at DESC
        LIMIT %s
        """,
        tuple(params),
    )
    cols = [
        "id", "created_at", "user_id", "run_id", "action",
        "prompt", "sql_executed", "guardrail_verdict", "row_count", "latency_ms",
    ]
    data = [[r.get(c) for c in cols] for r in rows]
    csv_text = renderers.render_safe_csv(cols, data)

    write_audit(
        tenant_id=user.tenant_id,
        user_id=user.user_id,
        run_id=None,
        action="report_export",
        prompt=f"audit_csv:limit={limit}:action={action or 'all'}",
        row_count=len(data),
    )
    filename = f"aes_audit_{_slug(user.tenant_id)}.csv"
    return Response(
        content=csv_text.encode("utf-8"),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/{report_id}")
def get_report(
    report_id: str,
    user: CurrentUser = Depends(current_user),
) -> dict:
    """Xem chi tiết metadata và payload của một báo cáo."""
    item = report_store.get_report(user.tenant_id, report_id)
    if item is None:
        raise HTTPException(404, "Không tìm thấy báo cáo.")
    return item


@router.get("/{report_id}/download")
def download_report(
    report_id: str,
    format: Literal["pdf", "md", "json"] = Query("pdf"),
    user: CurrentUser = Depends(current_user),
) -> Response:
    """Tải file báo cáo (.pdf, .md, .json) trực tiếp về máy."""
    item = report_store.get_report(user.tenant_id, report_id)
    if item is None:
        raise HTTPException(404, "Không tìm thấy báo cáo.")

    payload = item["payload"]
    sha = item["content_sha256"]
    base_name = f"aes_{item['report_type']}_{_slug(report_id[:8])}"

    if format == "pdf":
        try:
            content = renderers.render_pdf(payload)
        except RuntimeError as exc:
            raise HTTPException(503, str(exc)) from None
        media_type = "application/pdf"
        ext = "pdf"
    elif format == "md":
        content = renderers.render_markdown(payload).encode("utf-8")
        media_type = "text/markdown; charset=utf-8"
        ext = "md"
    else:
        content = renderers.render_json(payload)
        media_type = "application/json; charset=utf-8"
        ext = "json"

    write_audit(
        tenant_id=user.tenant_id,
        user_id=user.user_id,
        run_id=item.get("source_run_id"),
        action="report_download",
        prompt=f"download:{format}:{report_id}",
        guardrail_verdict=f"sha256={sha[:16]}",
    )
    return Response(
        content=content,
        media_type=media_type,
        headers={
            "Content-Disposition": f'attachment; filename="{base_name}.{ext}"',
            "X-Report-SHA256": sha,
        },
    )
