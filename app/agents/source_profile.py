"""Hồ sơ nguồn log — để lời diễn giải trả lời được "bộ log này là gì".

Câu truy vấn của Data Agent chỉ là MỘT LÁT CẮT (vd. đếm theo hành động trong
24 giờ). Người mới hỏi "bộ log này là gì" thì cần bức tranh toàn cục: log từ
thiết bị nào, trải từ lúc nào tới lúc nào, bao nhiêu sự kiện, gồm những loại sự
kiện gì, đụng tới bao nhiêu máy/IP/tài khoản.

SQL ở đây VIẾT SẴN như các phép kiểm tra phát hiện (app/detect/probes.py): chỉ
tổng hợp, không cột văn bản tự do, không liệt kê IP/tài khoản — chỉ ĐẾM chúng.
Nên kết quả được đánh dấu đã kiểm chứng và đi qua `to_llm_context()` như mọi số
liệu khác.
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field

from app.query.executor import QueryError, on_data_changed, run_aggregate
from app.query.results import AggregateResult, to_llm_context

log = logging.getLogger("aes.investigation")

_TTL = 60.0
_cache: dict[tuple, tuple[float, "SourceProfile"]] = {}


@dataclass
class SourceProfile:
    overview: AggregateResult | None = None
    breakdown: AggregateResult | None = None
    ports: AggregateResult | None = None
    features: AggregateResult | None = None
    names: dict[str, str] = field(default_factory=dict)

    def rows(self, which: str) -> list[dict]:
        r = getattr(self, which)
        if not r:
            return []
        return [dict(zip(r.columns, row)) for row in r.rows]

    def render(self) -> str:
        if not self.overview or not self.overview.rows:
            return ""
        parts = []
        if self.names:
            parts.append("Tên hiển thị của nguồn:\n" + "\n".join(
                f"- {k}: {v}" for k, v in sorted(self.names.items())))
        parts.append("Tổng quan từng nguồn (toàn bộ dữ liệu đang có):\n"
                     + to_llm_context(self.overview))
        if self.breakdown and self.breakdown.rows:
            parts.append("Các loại sự kiện (nhóm / hành động / kết quả):\n"
                         + to_llm_context(self.breakdown))
        if self.ports and self.ports.rows:
            parts.append("Cổng đích hay gặp:\n" + to_llm_context(self.ports))
        if self.features and self.features.rows:
            parts.append("Đặc điểm nội dung (số sự kiện có loại thông tin này):\n"
                         + to_llm_context(self.features))
        return "\n\n".join(parts)


_BLOCK = "('blocked', 'block', 'deny', 'denied', 'drop', 'dropped', 'reject')"


def _lit(s: str) -> str:
    return "'" + s.replace("\\", "\\\\").replace("'", "\\'") + "'"


def _where(sources: list[str] | None) -> str:
    if not sources:
        return ""
    return "WHERE source_system IN (" + ", ".join(
        _lit(x) for x in sorted(set(sources))) + ")"


def _display_names(tenant: str, sources: list[str] | None) -> dict[str, str]:
    try:
        from app.db.engine import fetch_all
        rows = fetch_all("SELECT source_key, display_name, format "
                         "FROM data_sources WHERE tenant_id = %s", (tenant,))
    except Exception:  # noqa: BLE001 - thiếu tên hiển thị thì vẫn có số liệu
        return {}
    want = set(sources or [])
    return {r["source_key"]: f"{r['display_name']} (định dạng {r['format']})"
            for r in rows if not want or r["source_key"] in want}


def build_profile(tenant: str, sources: list[str] | None, *,
                  host: str | None = None,
                  port: int | None = None) -> SourceProfile:
    key = (tenant, tuple(sorted(set(sources or []))), host, port)
    hit = _cache.get(key)
    if hit and time.monotonic() - hit[0] < _TTL:
        return hit[1]

    w = _where(sources)
    p = SourceProfile(names=_display_names(tenant, sources))
    run = lambda sql: run_aggregate(sql, tenant, verified=True,  # noqa: E731
                                    provenance="signal_probe",
                                    host=host, port=port)
    try:
        p.overview = run(f"""
SELECT source_system,
       count()                                               AS so_su_kien,
       min(timestamp)                                        AS tu_luc,
       max(timestamp)                                        AS den_luc,
       anyIf(observer_vendor,  observer_vendor  != '')       AS hang_thiet_bi,
       anyIf(observer_product, observer_product != '')       AS san_pham,
       anyIf(observer_type,    observer_type    != '')       AS loai_thiet_bi,
       uniqExactIf(source_ip,      isNotNull(source_ip))     AS so_ip_nguon,
       uniqExactIf(destination_ip, isNotNull(destination_ip)) AS so_ip_dich,
       uniqExactIf(host_name, host_name != '')               AS so_may,
       uniqExactIf(user_name, user_name != '')               AS so_tai_khoan,
       uniqExactIf(destination_port, destination_port > 0)   AS so_cong_dich
FROM soc.soc_unified_events {w}
GROUP BY source_system ORDER BY so_su_kien DESC LIMIT 10""")
        p.breakdown = run(f"""
SELECT source_system, event_category, event_action, event_outcome,
       count() AS so_su_kien
FROM soc.soc_unified_events {w}
GROUP BY source_system, event_category, event_action, event_outcome
ORDER BY so_su_kien DESC LIMIT 25""")
        p.ports = run(f"""
SELECT source_system, network_transport, destination_port,
       count() AS so_su_kien
FROM soc.soc_unified_events {w + (' AND' if w else 'WHERE')} destination_port > 0
GROUP BY source_system, network_transport, destination_port
ORDER BY so_su_kien DESC LIMIT 10""")
        # Nguồn này CÓ loại thông tin nào — để gợi ý câu hỏi trả lời được, và
        # để lời diễn giải nói đúng "log này dùng để điều tra gì".
        p.features = run(f"""
SELECT source_system,
       countIf(event_category = 'authentication')                     AS dang_nhap,
       countIf(event_category = 'authentication'
               AND event_outcome = 'failure')                         AS dang_nhap_that_bai,
       countIf(lower(event_action) IN {_BLOCK})                       AS ket_noi_bi_chan,
       countIf(url_path != '')                                        AS truy_cap_web,
       countIf(http_response_status_code >= 400)                      AS loi_http,
       countIf(process_name != '')                                    AS co_tien_trinh,
       countIf(rule_name != '')                                       AS co_ten_luat,
       countIf(lower(event_action) = 'alert')                         AS canh_bao
FROM soc.soc_unified_events {w}
GROUP BY source_system ORDER BY source_system LIMIT 10""")
    except QueryError as e:
        log.warning("investigation.source_profile_failed error=%s", str(e)[:200])
        return p

    _cache[key] = (time.monotonic(), p)
    return p


def suggest_questions(p: SourceProfile, limit: int = 6) -> list[str]:
    """Câu hỏi gợi ý THEO NỘI DUNG của nguồn đang chọn. Tất định, không gọi AI.

    Bốn câu viết cứng cũ ("IP nào đăng nhập hỏng…", "quét nhiều cổng…") vô
    nghĩa với log tường lửa hay log web: bấm vào là ra bảng rỗng. Ở đây chỉ
    gợi ý câu mà dữ liệu THẬT SỰ có cột để trả lời.
    """
    ov = p.rows("overview")
    if not ov:
        return []
    ft = {r["source_system"]: r for r in p.rows("features")}

    def tong(col: str, src=ft) -> int:
        return sum(int(r.get(col) or 0) for r in src.values())

    def tong_ov(col: str) -> int:
        return sum(int(r.get(col) or 0) for r in ov)

    q: list[str] = []
    if len(ov) == 1:
        q.append("Bộ log này ghi lại những gì?")
    else:
        q.append("Các nguồn log này ghi lại những gì, mỗi nguồn khác nhau ra sao?")

    if tong("ket_noi_bi_chan"):
        q += ["IP nào bị tường lửa chặn nhiều nhất?",
              "Các kết nối bị chặn nhắm vào cổng nào?"]
    if tong("dang_nhap_that_bai"):
        q += ["Tài khoản nào đăng nhập thất bại nhiều nhất?",
              "IP nào đăng nhập hỏng nhiều lần rồi sau đó đăng nhập thành công?"]
    elif tong("dang_nhap"):
        q.append("Tài khoản nào đăng nhập nhiều nhất, từ những IP nào?")
    if tong("truy_cap_web"):
        q.append("Đường dẫn web nào bị truy cập nhiều nhất?")
        if tong("loi_http"):
            q.append("IP nào gây nhiều lỗi HTTP (4xx/5xx) nhất?")
    if tong("canh_bao"):
        q.append("Có những cảnh báo nào, từ IP nào?")
    # Log tường lửa syslog cũng có process_name ("filterlog") — không phải tiến
    # trình đáng điều tra, nên loại nguồn có kết nối bị chặn.
    if (tong("co_tien_trinh") and not tong("dang_nhap")
            and not tong("ket_noi_bi_chan")):
        q.append("Tiến trình nào xuất hiện nhiều nhất?")
    if tong_ov("so_cong_dich") >= 5:
        q.append("IP nào chạm tới nhiều cổng khác nhau nhất?")
    if tong_ov("so_may") > 1:
        q.append("Máy nào có nhiều sự kiện nhất?")

    tu = min(r["tu_luc"] for r in ov)
    den = max(r["den_luc"] for r in ov)
    gio = (den - tu).total_seconds() / 3600 if tu and den else 0
    q.append("Vẽ biểu đồ số sự kiện theo từng giờ" if gio > 3
             else "Vẽ biểu đồ số sự kiện theo từng phút")

    out: list[str] = []
    for x in q:
        if x not in out:
            out.append(x)
    # Giữ câu biểu đồ ở cuối kể cả khi danh sách dài.
    if len(out) > limit:
        out = out[:limit - 1] + [out[-1]]
    return out


def _invalidate(tenant: str | None) -> None:
    for k in [k for k in _cache if tenant is None or k[0] == tenant]:
        _cache.pop(k, None)


on_data_changed(_invalidate)
