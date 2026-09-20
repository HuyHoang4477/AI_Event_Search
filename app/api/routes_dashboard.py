"""Dashboard và nhật ký kiểm toán — thay cho dữ liệu giả.

Mọi con số ở đây đến từ truy vấn THẬT trên ClickHouse và PostgreSQL. Trước đó
ba màn hình Dashboard / Audit / chi tiết sự kiện chạy bằng
`frontend/src/lib/mock-data.js`, tức là hiện số bịa — và đó là thứ hỏng cả
buổi bảo vệ chỉ với một câu hỏi "con số này ở đâu ra?".

Hai quyết định đáng nêu:

**Dashboard chạy bằng tài khoản `soc_explorer_*`, không phải `soc_ai_*`.**
Nó là màn hình của CON NGƯỜI, không phải đường của tác tử. Kết quả của nó
không bao giờ đi vào prompt, nên nó không cần bị ràng buộc "mỗi nhóm ≥ 5 dòng".

**"Bây giờ" neo theo sự kiện mới nhất**, giống hệt tác tử (mục 4.4). Dữ liệu
là log lịch sử; tính theo giờ máy tính thì mọi thẻ đều hiện 0 và người xem
tưởng hệ thống hỏng.
"""

from __future__ import annotations

import datetime as dt

from fastapi import APIRouter, Depends, HTTPException, Query

from app.api.deps import CurrentUser, current_user
from app.query.executor import QueryError, data_max_timestamp, run_rows

router = APIRouter(prefix="/api", tags=["dashboard"])

BUCKETS = {"5m": "toStartOfFiveMinutes", "15m": "toStartOfFifteenMinutes",
           "1h": "toStartOfHour", "1d": "toStartOfDay"}


def _esc(v: str) -> str:
    return v.replace("\\", "\\\\").replace("'", "''")


def _now(tenant: str) -> dt.datetime:
    try:
        return data_max_timestamp(tenant)
    except Exception:  # noqa: BLE001
        return dt.datetime.now(dt.timezone.utc)


def _win(tenant: str, hours: int) -> tuple[str, str, dt.datetime]:
    t1 = _now(tenant)
    t0 = t1 - dt.timedelta(hours=hours)
    return (t0.strftime("%Y-%m-%d %H:%M:%S"),
            t1.strftime("%Y-%m-%d %H:%M:%S"), t1)


def _q(sql: str, tenant: str) -> list[list]:
    try:
        return run_rows(sql, tenant).rows
    except QueryError as e:
        raise HTTPException(400, str(e)[:200]) from None


@router.get("/dashboard/summary")
def summary(hours: int = Query(24, ge=1, le=720),
            user: CurrentUser = Depends(current_user)) -> dict:
    """Sáu thẻ số ở đầu trang."""
    lo, hi, t1 = _win(user.tenant_id, hours)
    t = _esc(user.tenant_id)
    rows = _q(f"""
SELECT count()                                              AS tong_su_kien,
       uniq(source_ip)                                      AS so_ip,
       uniq(user_name)                                      AS so_tai_khoan,
       uniq(host_name)                                      AS so_may,
       uniq(source_system)                                  AS so_nguon,
       countIf(event_outcome = 'failure')                   AS so_that_bai,
       countIf(event_outcome = 'success')                   AS so_thanh_cong,
       countIf(event_category = 'authentication')           AS su_kien_dang_nhap
FROM soc.soc_unified_events
WHERE timestamp BETWEEN '{lo}' AND '{hi}' AND tenant_id = '{t}'
""", user.tenant_id)
    r = rows[0] if rows else [0] * 8
    keys = ["total_events", "distinct_ips", "distinct_users", "distinct_hosts",
            "distinct_sources", "failures", "successes", "auth_events"]
    return {"window_hours": hours, "anchored_to": t1.isoformat(),
            **dict(zip(keys, [int(x or 0) for x in r]))}


@router.get("/dashboard/timeline")
def timeline(bucket: str = Query("1h"), hours: int = Query(24, ge=1, le=720),
             user: CurrentUser = Depends(current_user)) -> dict:
    """Số sự kiện theo thời gian, tách thành công / thất bại."""
    if bucket not in BUCKETS:
        raise HTTPException(400, f"bucket phải là một trong {list(BUCKETS)}")
    lo, hi, _ = _win(user.tenant_id, hours)
    t = _esc(user.tenant_id)
    rows = _q(f"""
SELECT {BUCKETS[bucket]}(timestamp)              AS ts,
       count()                                   AS tong,
       countIf(event_outcome = 'failure')        AS that_bai,
       countIf(event_outcome = 'success')        AS thanh_cong
FROM soc.soc_unified_events
WHERE timestamp BETWEEN '{lo}' AND '{hi}' AND tenant_id = '{t}'
GROUP BY ts ORDER BY ts
""", user.tenant_id)
    return {"bucket": bucket, "items": [
        {"ts": str(r[0]), "total": int(r[1]), "failure": int(r[2]),
         "success": int(r[3])} for r in rows]}


@router.get("/dashboard/distribution")
def distribution(by: str = Query("event_category"),
                 hours: int = Query(24, ge=1, le=720),
                 user: CurrentUser = Depends(current_user)) -> dict:
    """Phân bố theo một chiều. Danh sách cột CỐ ĐỊNH, không nhận cột tuỳ ý."""
    allowed = {"event_category", "event_outcome", "source_system",
               "event_action", "network_protocol", "rule_severity"}
    if by not in allowed:
        raise HTTPException(400, f"'by' phải là một trong {sorted(allowed)}")
    lo, hi, _ = _win(user.tenant_id, hours)
    t = _esc(user.tenant_id)
    rows = _q(f"""
SELECT if({by} = '', '(trống)', toString({by})) AS nhom, count() AS n
FROM soc.soc_unified_events
WHERE timestamp BETWEEN '{lo}' AND '{hi}' AND tenant_id = '{t}'
GROUP BY nhom ORDER BY n DESC LIMIT 12
""", user.tenant_id)
    return {"by": by, "items": [{"name": r[0], "value": int(r[1])}
                                for r in rows]}


@router.get("/dashboard/top")
def top(field: str = Query("source_ip"), limit: int = Query(10, ge=1, le=50),
        hours: int = Query(24, ge=1, le=720),
        user: CurrentUser = Depends(current_user)) -> dict:
    """Top thực thể xuất hiện nhiều nhất."""
    allowed = {"source_ip", "user_name", "host_name", "destination_ip",
               "process_name", "url_path"}
    if field not in allowed:
        raise HTTPException(400, f"'field' phải là một trong {sorted(allowed)}")
    lo, hi, _ = _win(user.tenant_id, hours)
    t = _esc(user.tenant_id)
    col = ("IPv4NumToString(source_ip)" if field == "source_ip"
           else "IPv4NumToString(destination_ip)" if field == "destination_ip"
           else field)
    cond = (f"{field} IS NOT NULL" if field.endswith("_ip")
            else f"{field} != ''")
    rows = _q(f"""
SELECT {col} AS ten, count() AS n,
       countIf(event_outcome = 'failure') AS that_bai
FROM soc.soc_unified_events
WHERE timestamp BETWEEN '{lo}' AND '{hi}' AND tenant_id = '{t}' AND {cond}
GROUP BY ten ORDER BY n DESC LIMIT {limit}
""", user.tenant_id)
    return {"field": field, "items": [
        {"name": str(r[0]), "value": int(r[1]), "failures": int(r[2])}
        for r in rows]}


@router.get("/dashboard/recent")
def recent(limit: int = Query(8, ge=1, le=50),
           user: CurrentUser = Depends(current_user)) -> dict:
    """Sự kiện gần nhất. Đường của CON NGƯỜI nên được trả dòng thô."""
    t = _esc(user.tenant_id)
    rows = _q(f"""
SELECT event_id, toString(timestamp), source_system, event_category,
       event_action, event_outcome, host_name, user_name,
       IPv4NumToString(source_ip), message
FROM soc.soc_unified_events
WHERE tenant_id = '{t}'
ORDER BY timestamp DESC LIMIT {limit}
""", user.tenant_id)
    keys = ["event_id", "timestamp", "source_system", "event_category",
            "event_action", "event_outcome", "host_name", "user_name",
            "source_ip", "message"]
    return {"items": [dict(zip(keys, [str(c) if c is not None else ""
                                      for c in r])) for r in rows]}


@router.get("/audit")
def audit(limit: int = Query(50, ge=1, le=200), action: str | None = None,
          user: CurrentUser = Depends(current_user)) -> dict:
    """Nhật ký kiểm toán — hạng mục giao nộp của đề tài.

    `sql_executed` lưu câu SAU chuẩn hoá, tức đúng chuỗi đã gửi cho ClickHouse
    chứ không phải chuỗi AI đề xuất trước kiểm duyệt. Lưu chuỗi trước kiểm
    duyệt thì nhật ký sai lệch ngay tại chỗ nó cần chính xác nhất.
    """
    from app.db.engine import fetch_all

    sql = ("SELECT a.id, a.user_id, u.email, a.run_id, a.action, a.prompt, "
           "a.sql_executed, a.guardrail_verdict, a.row_count, a.latency_ms, "
           "a.created_at FROM audit_log a "
           "LEFT JOIN users u ON u.id = a.user_id "
           "WHERE a.tenant_id = %s")
    params: list = [user.tenant_id]
    if action:
        sql += " AND a.action = %s"
        params.append(action)
    sql += " ORDER BY a.id DESC LIMIT %s"
    params.append(limit)

    rows = fetch_all(sql, tuple(params))
    return {"items": [
        {"id": r["id"], "user": r["email"] or f"user:{r['user_id']}",
         "run_id": str(r["run_id"]) if r["run_id"] else None,
         "action": r["action"], "prompt": r["prompt"],
         "sql_executed": r["sql_executed"],
         "guardrail_verdict": r["guardrail_verdict"],
         "row_count": r["row_count"], "latency_ms": r["latency_ms"],
         "created_at": r["created_at"].isoformat()} for r in rows]}
