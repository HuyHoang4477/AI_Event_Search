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

import logging
import datetime as dt
import re
import time
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query

from app.api.deps import CurrentUser, current_user
from app.db.engine import fetch_all
from app.query.executor import QueryError, data_max_timestamp, run_rows
from app.data.schema import ip_sql

log = logging.getLogger("aes.dashboard")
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


def _win(tenant: str, hours: int, back: int = 0) -> tuple[str, str, dt.datetime]:
    """Cửa sổ `hours` giờ kết thúc tại "bây giờ" lùi `back` giờ (0 = kỳ này)."""
    t1 = _now(tenant) - dt.timedelta(hours=back)
    t0 = t1 - dt.timedelta(hours=hours)
    return (t0.strftime("%Y-%m-%d %H:%M:%S"),
            t1.strftime("%Y-%m-%d %H:%M:%S"), t1)


_SRC_RE = re.compile(r"^[A-Za-z0-9_.\-]{1,64}$")

# Tài khoản do HỆ ĐIỀU HÀNH tự dùng (Windows: SYSTEM, DWM-1, UMFD-0, tài khoản máy
# `PC$`...). Chúng chiếm đa số sự kiện 4624 nên che mất hoạt động của người thật.
_IS_SYS = ("(lower(user_name) IN ('system', 'local service', 'network service', "
           "'anonymous logon') OR startsWith(lower(user_name), 'dwm-') "
           "OR startsWith(lower(user_name), 'umfd-') OR endsWith(user_name, '$'))")

# IP "bên ngoài" = khác loopback; log cục bộ chỉ có 127.0.0.1 nên không đếm là IP nguồn.
_REAL_IP = ("(source_ip IS NOT NULL AND source_ip NOT IN "
            "(toIPv6('127.0.0.1'), toIPv6('::1')))")


def _scope(src: str = "", hide_sys: bool = False) -> str:
    """Mảnh WHERE chung: lọc theo nguồn log và (tuỳ chọn) bỏ tài khoản hệ thống."""
    out = ""
    if src:
        if not _SRC_RE.match(src):
            raise HTTPException(400, "source không hợp lệ")
        out += f" AND source_system = '{_esc(src)}'"
    if hide_sys:
        out += f" AND NOT {_IS_SYS}"
    return out


def _utc_iso(v) -> str | None:
    """ClickHouse trả 'YYYY-MM-DD HH:MM:SS.mmm' (UTC, không múi giờ) -> ISO có 'Z'."""
    s = str(v or "").strip()
    return (s.replace(" ", "T") + "Z") if s and not s.startswith("1970") else None


def _q(sql: str, tenant: str) -> list[list]:
    try:
        return run_rows(sql, tenant).rows
    except QueryError as e:
        raise HTTPException(400, str(e)[:200]) from None


@router.get("/dashboard/summary")
def summary(hours: int = Query(24, ge=1, le=720), src: str = Query(""),
            hide_system: bool = Query(False),
            user: CurrentUser = Depends(current_user)) -> dict:
    """Các thẻ số ở đầu trang."""
    lo, hi, t1 = _win(user.tenant_id, hours)
    t = _esc(user.tenant_id)
    rows = _q(f"""
SELECT count()                                              AS tong_su_kien,
       uniqIf(source_ip, {_REAL_IP})                        AS so_ip,
       uniqIf(user_name, user_name != '')                   AS so_tai_khoan,
       uniq(host_name)                                      AS so_may,
       uniq(source_system)                                  AS so_nguon,
       countIf(event_outcome = 'failure')                   AS so_that_bai,
       countIf(event_outcome = 'success')                   AS so_thanh_cong,
       countIf(event_category = 'authentication')           AS su_kien_dang_nhap
FROM soc.soc_unified_events
WHERE timestamp BETWEEN '{lo}' AND '{hi}' AND tenant_id = '{t}'{_scope(src, hide_system)}
""", user.tenant_id)
    r = rows[0] if rows else [0] * 8
    keys = ["total_events", "distinct_ips", "distinct_users", "distinct_hosts",
            "distinct_sources", "failures", "successes", "auth_events"]
    return {"window_hours": hours, "anchored_to": t1.isoformat(),
            **dict(zip(keys, [int(x or 0) for x in r]))}


def hidden_system(hours: int, src: str, user: CurrentUser) -> int:
    """Số sự kiện bị ẩn vì thuộc tài khoản hệ thống (để người xem biết mình đang ẩn gì)."""
    lo, hi, _ = _win(user.tenant_id, hours)
    t = _esc(user.tenant_id)
    rows = _q(f"""
SELECT countIf({_IS_SYS}) FROM soc.soc_unified_events
WHERE timestamp BETWEEN '{lo}' AND '{hi}' AND tenant_id = '{t}'{_scope(src)}
""", user.tenant_id)
    return int(rows[0][0] or 0) if rows else 0


@router.get("/dashboard/timeline")
def timeline(bucket: str = Query("1h"), hours: int = Query(24, ge=1, le=720),
             src: str = Query(""), hide_system: bool = Query(False),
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
WHERE timestamp BETWEEN '{lo}' AND '{hi}' AND tenant_id = '{t}'{_scope(src, hide_system)}
GROUP BY ts ORDER BY ts
""", user.tenant_id)
    return {"bucket": bucket, "items": [
        {"ts": _utc_iso(r[0]), "total": int(r[1]), "failure": int(r[2]),
         "success": int(r[3])} for r in rows]}


@router.get("/dashboard/distribution")
def distribution(by: str = Query("event_category"),
                 hours: int = Query(24, ge=1, le=720),
                 src: str = Query(""), hide_system: bool = Query(False),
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
WHERE timestamp BETWEEN '{lo}' AND '{hi}' AND tenant_id = '{t}'{_scope(src, hide_system)}
GROUP BY nhom ORDER BY n DESC LIMIT 12
""", user.tenant_id)
    return {"by": by, "items": [{"name": r[0], "value": int(r[1])}
                                for r in rows]}


@router.get("/dashboard/top")
def top(field: str = Query("source_ip"), limit: int = Query(10, ge=1, le=50),
        hours: int = Query(24, ge=1, le=720), src: str = Query(""),
        hide_system: bool = Query(False),
        user: CurrentUser = Depends(current_user)) -> dict:
    """Top thực thể xuất hiện nhiều nhất."""
    allowed = {"source_ip", "user_name", "host_name", "destination_ip",
               "process_name", "url_path"}
    if field not in allowed:
        raise HTTPException(400, f"'field' phải là một trong {sorted(allowed)}")
    lo, hi, _ = _win(user.tenant_id, hours)
    t = _esc(user.tenant_id)
    col = ip_sql(field) if field.endswith("_ip") else field
    cond = (f"{field} IS NOT NULL" if field.endswith("_ip")
            else f"{field} != ''")
    rows = _q(f"""
SELECT {col} AS ten, count() AS n,
       countIf(event_outcome = 'failure') AS that_bai
FROM soc.soc_unified_events
WHERE timestamp BETWEEN '{lo}' AND '{hi}' AND tenant_id = '{t}' AND {cond}{_scope(src, hide_system)}
GROUP BY ten ORDER BY n DESC LIMIT {limit}
""", user.tenant_id)
    return {"field": field, "items": [
        {"name": str(r[0]), "value": int(r[1]), "failures": int(r[2])}
        for r in rows]}


@router.get("/dashboard/recent")
def recent(limit: int = Query(8, ge=1, le=50), src: str = Query(""),
           hide_system: bool = Query(False),
           user: CurrentUser = Depends(current_user)) -> dict:
    """Sự kiện gần nhất. Đường của CON NGƯỜI nên được trả dòng thô."""
    t = _esc(user.tenant_id)
    rows = _q(f"""
SELECT event_id, toString(timestamp), source_system, event_category,
       event_action, event_outcome, host_name, user_name,
       {ip_sql("source_ip")}, message
FROM soc.soc_unified_events
WHERE tenant_id = '{t}'{_scope(src, hide_system)}
ORDER BY timestamp DESC LIMIT {limit}
""", user.tenant_id)
    keys = ["event_id", "timestamp", "source_system", "event_category",
            "event_action", "event_outcome", "host_name", "user_name",
            "source_ip", "message"]
    items = [dict(zip(keys, [str(c) if c is not None else "" for c in r]))
             for r in rows]
    for it in items:
        it["timestamp"] = _utc_iso(it["timestamp"]) or it["timestamp"]
    return {"items": items}


def previous_period(hours: int, user: CurrentUser, src: str = "",
                    hide_sys: bool = False) -> dict:
    """Ba con số của KỲ TRƯỚC (cùng độ dài) để thẻ hiện ▲/▼ so sánh."""
    lo, hi, _ = _win(user.tenant_id, hours, back=hours)
    t = _esc(user.tenant_id)
    rows = _q(f"""
SELECT count(), countIf(event_outcome = 'failure'), uniqIf(source_ip, {_REAL_IP})
FROM soc.soc_unified_events
WHERE timestamp BETWEEN '{lo}' AND '{hi}' AND tenant_id = '{t}'{_scope(src, hide_sys)}
""", user.tenant_id)
    r = rows[0] if rows else [0, 0, 0]
    return {"total_events": int(r[0] or 0), "failures": int(r[1] or 0),
            "distinct_ips": int(r[2] or 0)}


# ── Nguồn log và collector ──────────────────────────────────────────────

def _agent_collectors(tenant: str) -> list[dict]:
    """Collector kiểu agent của khách hàng, kèm trạng thái online/offline."""
    from app.api.routes_collectors import _is_online
    rows = fetch_all(
        "SELECT c.collector_key, c.host_name, c.status, c.last_seen_at, "
        "c.expected_interval_sec, c.last_error, s.source_key "
        "FROM collectors c JOIN data_sources s ON s.id = c.source_id "
        "WHERE c.tenant_id = %s AND c.ingest_method = 'agent'", (tenant,))
    out = []
    for r in rows:
        online = _is_online(r["last_seen_at"], r["expected_interval_sec"])
        state = r["status"] if r["status"] in {"paused", "disabled"} else (
            "online" if online else "offline")
        seen = r["last_seen_at"]
        out.append({"key": r["collector_key"], "host": r["host_name"],
                    "source_key": r["source_key"], "state": state,
                    "last_seen_at": seen.isoformat() if seen else None,
                    "error": r["last_error"] or ""})
    return out


def source_cards(hours: int, user: CurrentUser) -> list[dict]:
    """Một thẻ cho MỖI nguồn log: tên dễ hiểu, số sự kiện, số máy, lần nhận gần nhất, collector."""
    lo, hi, _ = _win(user.tenant_id, hours)
    t = _esc(user.tenant_id)
    win = {r[0]: r for r in _q(f"""
SELECT source_system, count(), uniq(host_name), countIf(event_outcome = 'failure')
FROM soc.soc_unified_events
WHERE timestamp BETWEEN '{lo}' AND '{hi}' AND tenant_id = '{t}'
GROUP BY source_system""", user.tenant_id)}
    allt = {r[0]: r for r in _q(f"""
SELECT source_system, count(), toString(max(timestamp))
FROM soc.soc_unified_events WHERE tenant_id = '{t}'
GROUP BY source_system""", user.tenant_id)}
    names = {r["source_key"]: r["display_name"] for r in fetch_all(
        "SELECT source_key, display_name FROM data_sources WHERE tenant_id = %s",
        (user.tenant_id,))}
    cols = _agent_collectors(user.tenant_id)
    out = []
    for key in sorted(set(allt) | set(names)):
        w = win.get(key)
        mine = [c for c in cols if c["source_key"] == key]
        out.append({
            "source_key": key,
            "name": names.get(key) or key,
            "window_events": int(w[1]) if w else 0,
            "window_hosts": int(w[2]) if w else 0,
            "window_failures": int(w[3]) if w else 0,
            "total_events": int(allt[key][1]) if key in allt else 0,
            "last_event_at": _utc_iso(allt[key][2]) if key in allt else None,
            # "agent" = có máy đang gửi liên tục; "file" = nạp thủ công
            "kind": "agent" if mine else "file",
            "collectors": {s: sum(c["state"] == s for c in mine)
                           for s in ("online", "offline", "paused", "disabled")},
        })
    out.sort(key=lambda c: (-c["window_events"], c["source_key"]))
    return out


def attention(hours: int, src: str, hide_sys: bool, user: CurrentUser) -> list[dict]:
    """Những điều đáng xem, dạng dữ liệu có cấu trúc (giao diện tự viết câu).

    Quy tắc cố định, không AI: (1) máy có xác thực thất bại; (2) collector im lặng
    hoặc đang báo lỗi.
    """
    lo, hi, _ = _win(user.tenant_id, hours)
    t = _esc(user.tenant_id)
    ky = "24 giờ qua" if hours == 24 else f"{hours // 24} ngày qua"
    items: list[dict] = []
    for r in _q(f"""
SELECT source_system, host_name, count(), uniqIf(user_name, user_name != ''),
       toString(max(timestamp))
FROM soc.soc_unified_events
WHERE timestamp BETWEEN '{lo}' AND '{hi}' AND tenant_id = '{t}'
  AND event_outcome = 'failure'{_scope(src, hide_sys)}
GROUP BY source_system, host_name ORDER BY count() DESC LIMIT 3""", user.tenant_id):
        host = r[1] or "(không rõ máy)"
        items.append({
            "kind": "failures", "severity": "warn" if int(r[2]) >= 5 else "info",
            "source_key": r[0], "host": host, "count": int(r[2]),
            "users": int(r[3]), "last_at": _utc_iso(r[4]),
            "question": f"Máy {host} có những lần xác thực thất bại nào trong {ky}?"
            if r[1] else f"Những lần xác thực thất bại của nguồn {r[0]} trong {ky}?"})
    for c in _agent_collectors(user.tenant_id):
        if src and c["source_key"] != src:
            continue
        if c["state"] == "offline":
            items.append({"kind": "collector_offline", "severity": "warn",
                          "collector": c["key"], "host": c["host"],
                          "source_key": c["source_key"],
                          "last_seen_at": c["last_seen_at"]})
        if c["error"]:
            items.append({"kind": "collector_error", "severity": "warn",
                          "collector": c["key"], "host": c["host"],
                          "source_key": c["source_key"], "error": c["error"][:200]})
    # B14 — sức khoẻ nguồn: lỗi IM LẶNG (tỉ lệ bóc tụt, cột rỗng dần, agent sống
    # mà hết sự kiện). Nghiêm trọng xếp trước. Lỗi ở đây không được làm hỏng
    # cả dashboard.
    try:
        from app.data import health
        for s in health.source_health(user.tenant_id):
            if src and s["source_key"] != src:
                continue
            for i in s["issues"]:
                items.append({**i, "source_key": s["source_key"],
                              "display_name": s["display_name"]})
    except Exception as e:  # noqa: BLE001
        log.warning("dashboard.attention.health_failed error=%s", e)
    items.sort(key=lambda x: 0 if x.get("severity") == "critical" else 1)
    return items


_SIGNAL_QUESTION = {
    "T1046": "IP {ip} đã quét những gì trong {kỳ}?",
    "T1110": "IP {ip} đã thử đăng nhập vào những máy nào trong {kỳ}?",
    "T1078": "IP {ip} có đăng nhập thành công sau nhiều lần thất bại trong {kỳ} không?",
}


def _signal_rule(tid: str, th: dict) -> str:
    """Ngưỡng kích hoạt, viết bằng lời, lấy từ chính signatures.yaml."""
    g = th.get
    if tid == "T1110":
        return (f"≥ {g('min_failures', '?')} lần xác thực thất bại từ một nguồn, hoặc rải "
                f"mật khẩu: ≥ {g('spray_distinct_users', '?')} tài khoản và "
                f"≥ {g('spray_min_failures', '?')} lần thất bại")
    if tid == "T1078":
        return (f"đăng nhập thành công sau ≥ {g('require_preceding_failures', '?')} lần "
                f"thất bại từ cùng IP/máy")
    if tid == "T1046":
        return (f"≥ {g('min_events', '?')} sự kiện từ một nguồn và (≥ "
                f"{g('min_distinct_dst_ports', '?')} cổng khác nhau, hoặc ≥ "
                f"{g('min_distinct_url_paths', '?')} đường dẫn, hoặc ≥ "
                f"{int(float(g('min_404_ratio', 0)) * 100)}% lỗi 404)")
    return ""


def _cell(v):
    if isinstance(v, (list, tuple)):
        return [str(x) for x in v[:5]]
    if isinstance(v, (int, float, str)) or v is None:
        return v
    return str(v)


def signals(hours: int, user: CurrentUser) -> list[dict]:
    """Tín hiệu MITRE: chạy 3 phép kiểm tra SQL viết sẵn, KHÔNG gọi LLM.

    Dữ liệu là số tổng hợp theo (IP, máy) nên không phá nguyên tắc "AI không
    thấy log thô"; ở đây cũng không có AI nào trong đường đi.

    `data_available` phân biệt "không phát hiện" (có dữ liệu phù hợp mà không
    vượt ngưỡng) với "chưa có dữ liệu để kiểm" (vd. T1110 cần log đăng nhập).
    """
    from app.detect import probes

    t1 = _now(user.tenant_id)
    t0 = t1 - dt.timedelta(hours=hours)
    ky = "24 giờ qua" if hours == 24 else f"{hours // 24} ngày qua"
    t = _esc(user.tenant_id)
    lo, hi = t0.strftime("%Y-%m-%d %H:%M:%S"), t1.strftime("%Y-%m-%d %H:%M:%S")
    try:
        cats = {r[0]: int(r[1]) for r in _q(f"""
SELECT event_category, count() FROM soc.soc_unified_events
WHERE timestamp BETWEEN '{lo}' AND '{hi}' AND tenant_id = '{t}'
GROUP BY event_category""", user.tenant_id)}
    except HTTPException:
        cats = None
    need = {"T1110": ("authentication",), "T1078": ("authentication",),
            "T1046": ("web", "network")}
    out = []
    for p in probes.run_all(user.tenant_id, t0, t1):
        rows = []
        if p.result:
            cols = p.result.columns
            for r in p.result.rows[:5]:
                d = {c: _cell(v) for c, v in zip(cols, r)}
                ip = d.get("source_ip")
                q = (_SIGNAL_QUESTION[p.technique_id]
                     .replace("{ip}", str(ip)).replace("{kỳ}", ky)) if ip else None
                rows.append({"values": d, "question": q})
        available = (None if cats is None else
                     any(cats.get(c, 0) > 0 for c in need.get(p.technique_id, ())))
        out.append({"technique_id": p.technique_id, "name": p.name,
                    "tactic": p.tactic, "triggered": p.triggered,
                    "count": p.row_count, "error": p.error or None,
                    "rule": _signal_rule(p.technique_id, p.thresholds or {}),
                    "data_available": available, "rows": rows})
    return out


def ml_shadow_summary(hours: int, user: CurrentUser,
                      ml_from: dt.datetime | None = None,
                      ml_to: dt.datetime | None = None) -> dict:
    """Tóm tắt 3 bộ phát hiện ML (T1046, T1110, T1078) + chế độ hoạt động theo tenant."""
    from app.config import settings
    from app.ml.settings_store import get_tenant_ml_modes, summarize_effective_mode

    modes = get_tenant_ml_modes(user.tenant_id, fetch_fn=fetch_all)
    overall_mode, affects_alerts = summarize_effective_mode(modes)
    tenant = _esc(user.tenant_id)
    ml_time_filter = (
        f"AND shadow.window_start >= toDateTime64('{ml_from.astimezone(dt.timezone.utc).strftime('%Y-%m-%d %H:%M:%S')}', 3, 'UTC') "
        f"AND shadow.window_start < toDateTime64('{(ml_to.astimezone(dt.timezone.utc) + dt.timedelta(minutes=1)).strftime('%Y-%m-%d %H:%M:%S')}', 3, 'UTC')"
        if ml_from and ml_to else "AND shadow.window_start >= now() - INTERVAL 30 DAY"
    )
    rows = _q(f"""
SELECT shadow.technique_id, shadow.model_name, shadow.model_version,
       count() AS windows_scored,
       countIf(shadow.would_alert = 1 AND shadow.guardrail_passed = 1) AS would_alert,
       countIf(shadow.score >= shadow.threshold AND shadow.guardrail_passed = 0) AS guardrail_blocked,
       round(
           100.0 * countIf(shadow.would_alert = 1 AND shadow.guardrail_passed = 1) / greatest(count(), 1),
           2
       ) AS alert_rate_pct,
       max(shadow.threshold) AS decision_threshold,
       round(avg(shadow.score), 4) AS avg_score,
       round(quantile(0.95)(shadow.score), 4) AS p95_score,
       min(shadow.window_start) AS first_window,
       max(shadow.window_end) AS last_window,
       max(shadow.scored_at) AS last_scored_at
FROM soc.soc_ml_shadow_scores AS shadow FINAL
WHERE shadow.tenant_id = '{tenant}'
  AND shadow.technique_id IN ('T1046', 'T1110', 'T1078')
  {ml_time_filter}
GROUP BY shadow.technique_id, shadow.model_name, shadow.model_version
ORDER BY shadow.technique_id, shadow.model_name, shadow.model_version
""", user.tenant_id)
    cols = (
        "technique_id", "model_name", "model_version", "windows_scored",
        "would_alert", "guardrail_blocked", "alert_rate_pct",
        "decision_threshold", "avg_score", "p95_score",
        "first_window", "last_window", "last_scored_at",
    )
    items = []
    for row in rows:
        item = dict(zip(cols, row))
        tid = str(item.get("technique_id") or "")
        item["scoring_mode"] = modes.get(tid, "shadow")
        item["first_window"] = _utc_iso(item.get("first_window"))
        item["last_window"] = _utc_iso(item.get("last_window"))
        item["last_scored_at"] = _utc_iso(item.get("last_scored_at"))
        items.append(item)

    ky = (f"{ml_from.astimezone(dt.timezone.utc).strftime('%d/%m %H:%M')}–"
          f"{ml_to.astimezone(dt.timezone.utc).strftime('%d/%m %H:%M')} UTC"
          if ml_from and ml_to else ("24 giờ qua" if hours == 24 else f"{hours // 24} ngày qua"))
    alert_time_filter = (
        f"AND window_start >= toDateTime64('{ml_from.astimezone(dt.timezone.utc).strftime('%Y-%m-%d %H:%M:%S')}', 3, 'UTC') "
        f"AND window_start < toDateTime64('{(ml_to.astimezone(dt.timezone.utc) + dt.timedelta(minutes=1)).strftime('%Y-%m-%d %H:%M:%S')}', 3, 'UTC')"
        if ml_from and ml_to else "AND window_start >= now() - INTERVAL 30 DAY"
    )
    top_alerts: dict[str, list[dict]] = {"T1046": [], "T1110": [], "T1078": []}
    try:
        alert_rows = _q(f"""
SELECT technique_id, entity_key AS source_ip, source_system,
       count() AS alert_windows,
       round(max(score), 4) AS max_score,
       argMax(severity, score) AS severity,
       max(window_end) AS last_seen
FROM soc.soc_ml_shadow_scores FINAL
WHERE tenant_id = '{tenant}'
  AND technique_id IN ('T1046', 'T1110', 'T1078')
  AND would_alert = 1
  AND guardrail_passed = 1
  {alert_time_filter}
GROUP BY technique_id, entity_key, source_system
ORDER BY technique_id, max_score DESC, alert_windows DESC
LIMIT 30
""", user.tenant_id)
        for r in alert_rows:
            if len(r) < 7:
                continue
            tid, ip, src_sys, win_cnt, max_sc, sev, last_seen = r[:7]
            tid_s = str(tid or "")
            if tid_s not in top_alerts or len(top_alerts[tid_s]) >= 3:
                continue
            ip_s = str(ip or "")
            q_tpl = _SIGNAL_QUESTION.get(tid_s, "IP {ip} đã làm gì trong {kỳ}?")
            top_alerts[tid_s].append({
                "source_ip": ip_s,
                "source_system": str(src_sys or ""),
                "alert_windows": int(win_cnt or 0),
                "max_score": float(max_sc or 0.0),
                "severity": str(sev or "medium"),
                "last_seen": _utc_iso(last_seen),
                "question": q_tpl.replace("{ip}", ip_s).replace("{kỳ}", ky) if ip_s else None,
            })
    except HTTPException:
        pass

    return {
        "enabled": settings.ml_shadow_enabled,
        "mode": overall_mode,
        "modes": modes,
        "affects_alerts": affects_alerts,
        "items": items,
        "top_alerts": top_alerts,
    }


_OV_TTL = 20.0
_ov_cache: dict[tuple, tuple[float, dict]] = {}


def _clear_overview(tenant: str | None = None) -> None:
    """Dữ liệu vừa đổi (nạp mới) -> bỏ bản tổng quan đã đệm của khách hàng đó."""
    for k in [k for k in _ov_cache if tenant is None or k[0] == tenant]:
        _ov_cache.pop(k, None)


from app.query.executor import on_data_changed  # noqa: E402

on_data_changed(_clear_overview)


@router.get("/dashboard/overview")
def overview(hours: Annotated[int, Query(ge=1, le=720)] = 24,
             field: Annotated[str, Query()] = "source_ip",
             source: Annotated[str, Query()] = "",
             hide_system: Annotated[bool, Query()] = True,
             ml_from: Annotated[str | None, Query(max_length=40)] = None,
             ml_to: Annotated[str | None, Query(max_length=40)] = None,
             user: CurrentUser = Depends(current_user)) -> dict:
    """Toàn bộ trang Tổng quan trong MỘT lần gọi.

    Trước đây trình duyệt bắn 6 request, mỗi cái tự tính "bây giờ" rồi chạy
    truy vấn riêng. Ở đây "bây giờ" tính một lần (có đệm), các truy vấn con
    chạy song song, và kết quả đệm 20 giây theo (khách hàng, khoảng, trường,
    nguồn, ẩn-hệ-thống).

    `source` lọc mọi khối theo MỘT nguồn log; `hide_system` bỏ tài khoản hệ
    thống. Khối `sources` (dải nguồn) và `signals` (MITRE) luôn nhìn TẤT CẢ nguồn.

    Lỗi TỪNG KHỐI không làm hỏng cả trang: khối lỗi trả `null` và nằm trong
    `errors`, các khối còn lại vẫn hiện.
    """
    from concurrent.futures import ThreadPoolExecutor

    _scope(source)       # kiểm `source` hợp lệ sớm: sai thì 400 chứ không thành "lỗi khối"
    ml_start = ml_end = None
    if bool(ml_from) != bool(ml_to):
        raise HTTPException(400, "Cần chọn cả thời điểm bắt đầu và kết thúc cho bộ lọc ML")
    if ml_from and ml_to:
        try:
            ml_start = dt.datetime.fromisoformat(ml_from.replace("Z", "+00:00"))
            ml_end = dt.datetime.fromisoformat(ml_to.replace("Z", "+00:00"))
        except ValueError:
            raise HTTPException(400, "Thời gian ML không hợp lệ") from None
        if ml_start.tzinfo is None or ml_end.tzinfo is None or ml_start >= ml_end:
            raise HTTPException(400, "Khoảng thời gian ML không hợp lệ")
    key = (user.tenant_id, hours, field, source, hide_system, ml_from, ml_to)
    hit = _ov_cache.get(key)
    if hit and time.monotonic() - hit[0] < _OV_TTL:
        return {**hit[1], "cached": True}

    bucket = "1d" if hours > 168 else "1h"
    parts = {
        "summary": lambda: summary(hours, source, hide_system, user),
        "timeline": lambda: timeline(bucket, hours, source, hide_system, user)["items"],
        "by_category": lambda: distribution("event_category", hours, source, hide_system, user)["items"],
        "by_outcome": lambda: distribution("event_outcome", hours, source, hide_system, user)["items"],
        "top": lambda: top(field, 8, hours, source, hide_system, user)["items"],
        "recent": lambda: recent(8, source, hide_system, user)["items"],
        "previous": lambda: previous_period(hours, user, source, hide_system),
        "signals": lambda: signals(hours, user),
        "ml_shadow": lambda: ml_shadow_summary(hours, user, ml_start, ml_end),
        "sources": lambda: source_cards(hours, user),
        "attention": lambda: attention(hours, source, hide_system, user),
        "hidden_system": lambda: hidden_system(hours, source, user) if hide_system else 0,
    }
    _now(user.tenant_id)   # làm ấm đệm "bây giờ" một lần trước khi chia luồng
    out: dict = {"errors": {}}
    with ThreadPoolExecutor(len(parts)) as ex:
        futs = {k: ex.submit(fn) for k, fn in parts.items()}
        for k, f in futs.items():
            try:
                out[k] = f.result()
            except HTTPException as e:
                out[k], out["errors"][k] = None, str(e.detail)[:160]
            except Exception as e:  # noqa: BLE001
                out[k], out["errors"][k] = None, f"{type(e).__name__}"
    if not out["errors"]:
        _ov_cache[key] = (time.monotonic(), out)
    out["generated_at"] = dt.datetime.now(dt.timezone.utc).isoformat()
    return {**out, "cached": False}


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
