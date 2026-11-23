"""Nguồn dữ liệu và lịch sử nạp.

Đọc từ PostgreSQL — nơi biết dữ liệu TỪ ĐÂU RA, khác với ClickHouse chỉ biết
CÓ GÌ. Không có nhóm này thì giao diện không liệt kê được nguồn để chọn, và
không trả lời được "nguồn này nạp lúc nào, chất lượng ra sao".
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException

from app.api.deps import CurrentUser, current_user
from app.db.engine import fetch_all, fetch_one

router = APIRouter(prefix="/api", tags=["sources"])


def _iso(v):
    return v.isoformat() if v is not None else None


def _dem_su_kien(tenant_id: str) -> dict[str, int]:
    """Số sự kiện HIỆN CÓ trong ClickHouse, theo từng nguồn.

    Một truy vấn gộp cho mọi nguồn. Hỏi ClickHouse chứ không cộng dồn nhật ký
    nạp bên PostgreSQL: nạp lại một nguồn là GHI ĐÈ phân vùng, nên tổng các
    lần nạp không phải số dòng đang có.
    """
    from app.query.executor import QueryError, run_rows
    try:
        r = run_rows(
            "SELECT source_system, count() FROM soc.soc_unified_events "
            "GROUP BY source_system", tenant_id)
        return {str(x[0]): int(x[1]) for x in r.rows}
    except QueryError:
        # Không đọc được ClickHouse thì vẫn trả danh sách nguồn, chỉ thiếu số
        # đếm — thà thiếu một cột còn hơn hỏng cả màn hình.
        return {}


@router.get("/sources/health")
def sources_health(user: CurrentUser = Depends(current_user)) -> dict:
    """Sức khoẻ từng nguồn (B14): tỉ lệ bóc tụt, cột rỗng dần, agent sống mà
    hết sự kiện. So với mức bình thường học từ chính nguồn đó — xem
    app/data/health.py."""
    from app.data import health
    items = health.source_health(user.tenant_id)
    return {"items": items,
            "summary": {k: sum(1 for i in items if i["status"] == k)
                        for k in ("critical", "warn", "learning", "ok")}}


@router.get("/sources")
def list_sources(user: CurrentUser = Depends(current_user)) -> dict:
    """Danh sách nguồn của khách hàng, kèm lần nạp gần nhất.

    Đây là thứ nuôi hộp chọn nguồn trên màn hình hỏi đáp.
    """
    rows = fetch_all(
        """
        SELECT s.id, s.source_key, s.display_name, s.format, s.status,
               count(j.id)                                  AS so_lan_nap,
               max(j.finished_at)                           AS lan_nap_cuoi,
               max(c.last_event_at)                         AS su_kien_moi_nhat,
               (SELECT version FROM mapping_rules m
                 WHERE m.source_id = s.id AND m.status = 'approved'
                 LIMIT 1)                                   AS phien_ban_quy_tac,
               -- Máy đang gửi log vào nguồn này (collector chưa gỡ): để người
               -- dùng nhận ra "nguồn Đăng nhập Windows" chính là máy của họ.
               (SELECT array_agg(DISTINCT c2.host_name ORDER BY c2.host_name)
                  FROM collectors c2
                 WHERE c2.source_id = s.id AND c2.status <> 'disabled'
                   AND c2.ingest_method = 'agent' AND c2.host_name <> '')  AS may
        FROM data_sources s
        LEFT JOIN ingest_jobs j ON j.source_id = s.id AND j.status = 'success'
        LEFT JOIN collectors  c ON c.source_id = s.id
        WHERE s.tenant_id = %s
        GROUP BY s.id, s.source_key, s.display_name, s.format, s.status
        ORDER BY s.source_key
        """,
        (user.tenant_id,))
    # ĐÃ VẤP: cột này từng là `sum(rows_out)` cộng dồn mọi lần nạp — nên nạp
    # lại cùng một file 3 dòng hai lần thì nó báo 6, trong khi ClickHouse chỉ
    # có 3 (lần nạp sau GHI ĐÈ phân vùng, không cộng thêm).
    #
    # PostgreSQL biết "đã nạp những gì", nhưng chỉ ClickHouse biết "hiện còn
    # gì". Con số người dùng cần là con số thứ hai, nên phải hỏi đúng chỗ.
    dem = _dem_su_kien(user.tenant_id)

    return {"items": [
        {"id": r["id"], "source_key": r["source_key"],
         "display_name": r["display_name"], "format": r["format"],
         "status": r["status"], "ingest_count": r["so_lan_nap"],
         "event_count": dem.get(r["source_key"], 0),
         "rule_version": r["phien_ban_quy_tac"],
         "hosts": list(r["may"] or []),
         "last_ingest_at": _iso(r["lan_nap_cuoi"]),
         "latest_event_at": _iso(r["su_kien_moi_nhat"])}
        for r in rows]}


@router.get("/sources/{source_id}")
def get_source(source_id: int,
               user: CurrentUser = Depends(current_user)) -> dict:
    """Chi tiết một nguồn: quy tắc ánh xạ đang hiệu lực + vài lần nạp gần đây."""
    s = fetch_one(
        "SELECT id, source_key, display_name, format, status, created_at "
        "FROM data_sources WHERE id = %s AND tenant_id = %s",
        (source_id, user.tenant_id))
    if s is None:
        raise HTTPException(404, "không có nguồn này")

    rule = fetch_one(
        "SELECT version, yaml_content, yaml_hash, status, approved_at "
        "FROM mapping_rules WHERE source_id = %s AND status = 'approved' "
        "LIMIT 1", (source_id,))
    jobs = fetch_all(
        "SELECT id, rows_in, rows_out, rows_unparsed, parse_rate, status, "
        "error, started_at, finished_at FROM ingest_jobs "
        "WHERE source_id = %s ORDER BY id DESC LIMIT 10", (source_id,))

    return {
        "id": s["id"], "source_key": s["source_key"],
        "display_name": s["display_name"], "format": s["format"],
        "status": s["status"], "created_at": _iso(s["created_at"]),
        "mapping_rule": (
            {"version": rule["version"], "yaml": rule["yaml_content"],
             "hash": rule["yaml_hash"][:12]} if rule else None),
        "recent_jobs": [
            {"id": j["id"], "rows_in": j["rows_in"], "rows_out": j["rows_out"],
             "rows_unparsed": j["rows_unparsed"],
             "parse_rate": float(j["parse_rate"] or 0),
             "status": j["status"], "error": j["error"],
             "started_at": _iso(j["started_at"]),
             "finished_at": _iso(j["finished_at"])} for j in jobs],
    }


@router.get("/ingest/jobs")
def list_jobs(limit: int = 30,
              user: CurrentUser = Depends(current_user)) -> dict:
    """Lịch sử nạp toàn bộ, mới nhất trước — kèm số phép kiểm chất lượng."""
    rows = fetch_all(
        """
        SELECT j.id, s.source_key, j.input_path, j.rows_in, j.rows_out,
               j.rows_unparsed, j.parse_rate, j.status, j.error,
               j.started_at, j.finished_at,
               count(d.id)                                  AS dq_tong,
               count(d.id) FILTER (WHERE NOT d.passed)      AS dq_hong
        FROM ingest_jobs j
        JOIN data_sources s ON s.id = j.source_id
        LEFT JOIN dq_results d ON d.job_id = j.id
        WHERE j.tenant_id = %s
        GROUP BY j.id, s.source_key
        ORDER BY j.id DESC
        LIMIT %s
        """,
        (user.tenant_id, limit))
    return {"items": [
        {"id": r["id"], "source_key": r["source_key"],
         "input_path": r["input_path"].split("/")[-1].split("\\")[-1],
         "rows_in": r["rows_in"], "rows_out": r["rows_out"],
         "rows_unparsed": r["rows_unparsed"],
         "parse_rate": float(r["parse_rate"] or 0),
         "status": r["status"], "error": r["error"],
         "quality_total": r["dq_tong"], "quality_failed": r["dq_hong"],
         "started_at": _iso(r["started_at"]),
         "finished_at": _iso(r["finished_at"])} for r in rows]}


@router.get("/ingest/jobs/{job_id}/quality")
def job_quality(job_id: int,
                user: CurrentUser = Depends(current_user)) -> dict:
    """Chi tiết từng phép kiểm chất lượng của một lần nạp.

    Trả CẢ phép đạt lẫn phép hỏng: chỉ xem phép hỏng thì không biết nguồn này
    đã qua bao nhiêu phép kiểm — mà đó mới là câu trả lời cho "dữ liệu này tin
    được không".
    """
    own = fetch_one("SELECT id FROM ingest_jobs WHERE id = %s AND tenant_id = %s",
                    (job_id, user.tenant_id))
    if own is None:
        raise HTTPException(404, "không có lần nạp này")

    rows = fetch_all(
        "SELECT check_name, column_name, severity, passed, observed, "
        "threshold, detail FROM dq_results WHERE job_id = %s ORDER BY id",
        (job_id,))
    return {"job_id": job_id, "items": [
        {"check": r["check_name"], "column": r["column_name"],
         "severity": r["severity"], "passed": r["passed"],
         "observed": r["observed"], "threshold": r["threshold"],
         "detail": r["detail"]} for r in rows]}
