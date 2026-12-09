"""Lưu trữ và truy xuất lịch sử báo cáo từ PostgreSQL (cách ly theo tenant)."""

from __future__ import annotations

import json
import uuid
from typing import Any

from app.agents.store import write_audit
from app.db.engine import connection


def _j(v: Any) -> str:
    return json.dumps(v, ensure_ascii=False, default=str)


def create_report(
    *,
    tenant_id: str,
    created_by: int | None,
    report_type: str,
    title: str,
    payload: dict[str, Any],
    source_run_id: str | None = None,
    source_session_id: str | None = None,
    filters: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Lưu snapshot báo cáo mới vào `soc_reports` và ghi nhật ký kiểm toán."""
    report_id = str(uuid.uuid4())
    sha256 = str((payload.get("integrity") or {}).get("content_sha256") or "")
    with connection() as conn:
        row = conn.execute(
            """
            INSERT INTO soc_reports (
                id, tenant_id, created_by, report_type,
                source_run_id, source_session_id, title,
                filters_json, payload_json, content_sha256
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s::jsonb, %s::jsonb, %s)
            RETURNING id, tenant_id, created_by, report_type,
                      source_run_id, source_session_id, title,
                      filters_json, content_sha256, created_at
            """,
            (
                report_id, tenant_id, created_by, report_type,
                source_run_id, source_session_id, title,
                _j(filters or {}), _j(payload), sha256,
            ),
        ).fetchone()

    write_audit(
        tenant_id=tenant_id,
        user_id=created_by,
        run_id=source_run_id,
        action="report_export",
        prompt=f"create:{report_type}:{title}"[:2000],
        guardrail_verdict=f"report_id={report_id}",
    )
    return _serialize_meta(row)


def list_reports(
    tenant_id: str, *, limit: int = 50, offset: int = 0
) -> list[dict[str, Any]]:
    """Liệt kê lịch sử báo cáo của đúng tenant, mới nhất trước."""
    with connection() as conn:
        rows = conn.execute(
            """
            SELECT r.id, r.tenant_id, r.created_by, r.report_type,
                   r.source_run_id, r.source_session_id, r.title,
                   r.filters_json, r.content_sha256, r.created_at,
                   coalesce(u.display_name, u.email, '') AS author_name
            FROM soc_reports r
            LEFT JOIN users u ON u.id = r.created_by
            WHERE r.tenant_id = %s
            ORDER BY r.created_at DESC
            LIMIT %s OFFSET %s
            """,
            (tenant_id, limit, offset),
        ).fetchall()
    return [_serialize_meta(r) for r in rows]


def get_report(tenant_id: str, report_id: str) -> dict[str, Any] | None:
    """Đọc đầy đủ báo cáo (gồm payload_json). Luôn lọc theo tenant_id."""
    try:
        uuid.UUID(str(report_id))
    except ValueError:
        return None
    with connection() as conn:
        row = conn.execute(
            """
            SELECT r.id, r.tenant_id, r.created_by, r.report_type,
                   r.source_run_id, r.source_session_id, r.title,
                   r.filters_json, r.payload_json, r.content_sha256, r.created_at,
                   coalesce(u.display_name, u.email, '') AS author_name
            FROM soc_reports r
            LEFT JOIN users u ON u.id = r.created_by
            WHERE r.id = %s AND r.tenant_id = %s
            """,
            (report_id, tenant_id),
        ).fetchone()
    if row is None:
        return None
    out = _serialize_meta(row)
    out["payload"] = row["payload_json"]
    return out


def _serialize_meta(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": str(row["id"]),
        "tenant_id": row["tenant_id"],
        "created_by": row["created_by"],
        "author_name": row.get("author_name") or "",
        "report_type": row["report_type"],
        "source_run_id": str(row["source_run_id"]) if row["source_run_id"] else None,
        "source_session_id": str(row["source_session_id"]) if row["source_session_id"] else None,
        "title": row["title"],
        "filters": row.get("filters_json") or {},
        "content_sha256": row["content_sha256"],
        "created_at": row["created_at"].isoformat() if row.get("created_at") else None,
    }
