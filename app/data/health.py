"""Sức khoẻ nguồn log — phát hiện lỗi IM LẶNG sau khi đã nạp được (B14).

Ánh xạ đúng hôm nay chưa chắc đúng sau khi thiết bị nâng firmware. Ba tín hiệu,
đều TẤT ĐỊNH (không AI), đều so với "mức bình thường" HỌC TỪ CHÍNH NGUỒN ĐÓ:

  parse_drop      tỉ lệ bóc tụt         -> hãng đổi định dạng dòng log
  field_drop      cột quan trọng rỗng   -> hãng đổi tên trường, regex vẫn khớp
  events_stopped  agent vẫn sống nhưng hết sự kiện -> tắt auditd / audit policy /
                  xoá log (T1562.001, T1562.002, T1070.001)

Mức bình thường = TRUNG VỊ các lần nạp trước (không phải trung bình — một lần
nạp lỗi không được kéo lệch mốc so sánh). Chưa đủ lịch sử thì nói "đang học",
không đoán.

Mọi truy vấn CSDL nuốt lỗi: theo dõi sức khoẻ là việc phụ, không được làm hỏng
việc nạp dữ liệu (cùng nguyên tắc với registry.py).
"""

from __future__ import annotations

import datetime as dt
import logging
import statistics
from dataclasses import asdict, dataclass
from typing import Any

log = logging.getLogger("aes.ingest.health")

MIN_HISTORY = 3          # số lần nạp tối thiểu để có "mức bình thường"
MIN_ROWS = 20            # cần ít nhất chừng này dòng mới kết luận
HIST_MIN_ROWS = 5        # lô nhỏ hơn bỏ khỏi lịch sử (quá nhiễu)
BASELINE_JOBS = 20       # số lần nạp trước đem ra lấy trung vị
RECENT_MAX_JOBS = 10     # "gần đây" = các lần nạp mới nhất, gộp tới khi đủ MIN_ROWS dòng
PARSE_WARN = 0.10        # tụt ≥ 10 điểm % -> cảnh báo
PARSE_CRIT = 0.30        # tụt ≥ 30 điểm % -> nghiêm trọng
FILL_MIN_BASE = 0.5      # chỉ theo dõi cột thường lấp ≥ 50%
FILL_DROP_RATIO = 0.5    # còn ≤ một nửa mức thường -> cảnh báo
SILENCE_MIN = dt.timedelta(minutes=30)
SILENCE_FACTOR = 6       # im lặng quá 6 lần nhịp gửi bình thường
MIN_BATCHES = 5          # số lô có sự kiện tối thiểu để biết nhịp gửi

# Cột không đem theo dõi độ lấp: luôn có, hoặc tự nhiên thay đổi theo nội dung.
_SKIP_FILL = {"timestamp", "message", "event_kind", "event_category"}


@dataclass
class Issue:
    kind: str                 # parse_drop | field_drop | events_stopped
    severity: str             # warn | critical
    detail: str               # câu tiếng Việt cho người đọc
    column: str = ""
    observed: float | None = None
    baseline: float | None = None
    collector: str = ""

    def to_dict(self) -> dict:
        return {k: v for k, v in asdict(self).items() if v not in (None, "")}


# ══════════════════════════════════════════════════════════════════════
# ĐỘ LẤP CỘT CỦA MỘT LẦN NẠP (ghi vào dq_results làm nền so sánh)
# ══════════════════════════════════════════════════════════════════════
def fill_metrics(rule, rows: list[dict]) -> dict[str, float]:
    if not rows:
        return {}
    cols = [c for c, s in rule.map.items() if s.const is None and c not in _SKIP_FILL][:25]
    n = len(rows)
    return {c: sum(1 for r in rows if r.get(c) not in (None, "")) / n for c in cols}


@dataclass
class _Metric:
    """Cùng hình dạng với quality.CheckResult để registry.save_quality ghi được."""
    check: str
    column: str
    severity: str
    passed: bool
    observed: float | None
    threshold: float | None = None
    detail: str = ""


def metric_rows(fills: dict[str, float]) -> list[_Metric]:
    return [_Metric("fill", c, "info", True, round(v, 4)) for c, v in fills.items()]


def issue_rows(issues: list[Issue]) -> list[_Metric]:
    return [_Metric(f"drift_{i.kind}", i.column, "warn", False, i.observed,
                    i.baseline, i.detail) for i in issues]


# ══════════════════════════════════════════════════════════════════════
# LỊCH SỬ
# ══════════════════════════════════════════════════════════════════════
def _history(tenant: str, source_key: str, exclude_job: int | None = None,
             limit: int = BASELINE_JOBS + RECENT_MAX_JOBS) -> list[dict]:
    """Các lần nạp THÀNH CÔNG đủ lớn, mới nhất trước, kèm độ lấp từng cột."""
    try:
        from app.db.engine import fetch_all
        jobs = fetch_all(
            """
            SELECT j.id, j.rows_in, j.parse_rate, j.finished_at
              FROM ingest_jobs j JOIN data_sources s ON s.id = j.source_id
             WHERE j.tenant_id = %s AND s.source_key = %s AND j.status = 'success'
               AND j.rows_in >= %s AND j.id <> %s
             ORDER BY j.finished_at DESC NULLS LAST
             LIMIT %s
            """,
            (tenant, source_key, HIST_MIN_ROWS, exclude_job or -1, limit))
        if not jobs:
            return []
        fills = fetch_all(
            "SELECT job_id, column_name, observed FROM dq_results "
            "WHERE check_name = 'fill' AND job_id = ANY(%s)",
            ([j["id"] for j in jobs],))
    except Exception as e:  # noqa: BLE001
        log.warning("health.history.failed source=%s error=%s", source_key, e)
        return []
    by_job: dict[int, dict[str, float]] = {}
    for f in fills:
        by_job.setdefault(f["job_id"], {})[f["column_name"]] = f["observed"]
    return [{"id": j["id"], "rows": int(j["rows_in"]),
             "parse_rate": float(j["parse_rate"]) if j["parse_rate"] is not None else None,
             "at": j["finished_at"], "fill": by_job.get(j["id"], {})} for j in jobs]


def _median(xs: list[float]) -> float | None:
    xs = [x for x in xs if x is not None]
    return statistics.median(xs) if xs else None


def compare(cur_rate: float, cur_fill: dict[str, float], cur_rows: int,
            base: list[dict]) -> list[Issue]:
    """So một lần nạp (hoặc gộp vài lần gần nhất) với mức bình thường."""
    if cur_rows < MIN_ROWS or len(base) < MIN_HISTORY:
        return []
    out: list[Issue] = []
    b_rate = _median([j["parse_rate"] for j in base])
    if b_rate is not None and cur_rate < b_rate - PARSE_WARN:
        sev = "critical" if cur_rate < b_rate - PARSE_CRIT else "warn"
        out.append(Issue(
            "parse_drop", sev,
            f"Tỉ lệ bóc {cur_rate:.0%}, nguồn này thường {b_rate:.0%} — thiết bị có thể "
            f"đã đổi định dạng log (nâng firmware, đổi cấu hình). Dòng hỏng nằm ở "
            f"'không bóc được' của lần nạp.",
            observed=round(cur_rate, 4), baseline=round(b_rate, 4)))
    for col, cur in cur_fill.items():
        hist = [j["fill"][col] for j in base if col in j["fill"]]
        if len(hist) < MIN_HISTORY:
            continue
        b = _median(hist)
        if b is not None and b >= FILL_MIN_BASE and cur <= b * FILL_DROP_RATIO:
            out.append(Issue(
                "field_drop", "warn",
                f"Cột {col} chỉ có giá trị ở {cur:.0%} bản ghi, thường là {b:.0%} — trường "
                f"nguồn có thể đã đổi tên. Truy vấn theo {col} sẽ thiếu dữ liệu.",
                column=col, observed=round(cur, 4), baseline=round(b, 4)))
    return out


def check_ingest(tenant: str, rule, rows: list[dict], parse_rate: float,
                 total: int, exclude_job: int | None = None) -> list[Issue]:
    """Gọi NGAY LÚC NẠP (cả chạy thử): lần này có lệch so với mức thường không?

    Lô quá nhỏ (collector gửi vài dòng mỗi lô) thì bỏ qua ở đây — tổng hợp
    theo nguồn (source_health) gộp nhiều lô lại rồi mới so.
    """
    if total < MIN_ROWS:
        return []
    base = _history(tenant, rule.id, exclude_job=exclude_job, limit=BASELINE_JOBS)
    return compare(parse_rate, fill_metrics(rule, rows), total, base)


# ══════════════════════════════════════════════════════════════════════
# COLLECTOR: agent sống nhưng hết sự kiện
# ══════════════════════════════════════════════════════════════════════
def _collector_issues(tenant: str, now: dt.datetime) -> dict[int, list[Issue]]:
    """{source_id: [Issue]} cho collector đang ONLINE mà sự kiện đã ngừng."""
    try:
        from app.api.routes_collectors import _is_online
        from app.db.engine import fetch_all
        cols = fetch_all(
            """
            SELECT id, source_id, collector_key, host_name, last_seen_at,
                   last_event_at, expected_interval_sec
              FROM collectors
             WHERE tenant_id = %s AND ingest_method = 'agent' AND status <> 'disabled'
            """, (tenant,))
        if not cols:
            return {}
        batches = fetch_all(
            """
            SELECT collector_id, finished_at FROM ingest_jobs
             WHERE tenant_id = %s AND collector_id = ANY(%s) AND rows_out > 0
               AND finished_at > now() - interval '7 days'
             ORDER BY collector_id, finished_at
            """, (tenant, [c["id"] for c in cols]))
    except Exception as e:  # noqa: BLE001
        log.warning("health.collectors.failed tenant=%s error=%s", tenant, e)
        return {}
    times: dict[int, list[dt.datetime]] = {}
    for b in batches:
        times.setdefault(b["collector_id"], []).append(b["finished_at"])
    out: dict[int, list[Issue]] = {}
    for c in cols:
        if not _is_online(c["last_seen_at"], c["expected_interval_sec"]):
            continue                    # mất kết nối: cảnh báo collector_offline đã lo
        ts = times.get(c["id"], [])
        if len(ts) < MIN_BATCHES or c["last_event_at"] is None:
            continue                    # chưa đủ lịch sử để biết nhịp bình thường
        gaps = [(b - a).total_seconds() for a, b in zip(ts, ts[1:]) if b > a]
        if not gaps:
            continue
        nguong = max(SILENCE_MIN, dt.timedelta(seconds=statistics.median(gaps) * SILENCE_FACTOR))
        im = now - c["last_event_at"]
        if im > nguong:
            phut = int(im.total_seconds() // 60)
            out.setdefault(c["source_id"], []).append(Issue(
                "events_stopped", "critical",
                f"Agent {c['collector_key']} vẫn kết nối nhưng {phut} phút không gửi sự "
                f"kiện nào (bình thường ≤ {int(nguong.total_seconds() // 60)} phút). Kiểm "
                f"tra dịch vụ ghi log trên máy {c['host_name'] or '?'} còn chạy không — tắt "
                f"auditd / audit policy hoặc xoá log là kỹ thuật che dấu vết (T1562, T1070).",
                observed=round(im.total_seconds()), baseline=round(nguong.total_seconds()),
                collector=c["collector_key"]))
    return out


# ══════════════════════════════════════════════════════════════════════
# TỔNG HỢP THEO NGUỒN
# ══════════════════════════════════════════════════════════════════════
def source_health(tenant: str, now: dt.datetime | None = None) -> list[dict[str, Any]]:
    now = now or dt.datetime.now(dt.timezone.utc)
    try:
        from app.db.engine import fetch_all
        sources = fetch_all(
            "SELECT id, source_key, display_name FROM data_sources "
            "WHERE tenant_id = %s AND status <> 'disabled' ORDER BY source_key", (tenant,))
    except Exception as e:  # noqa: BLE001
        log.warning("health.sources.failed tenant=%s error=%s", tenant, e)
        return []
    col_issues = _collector_issues(tenant, now)
    out = []
    for s in sources:
        hist = _history(tenant, s["source_key"])
        # "Gần đây": gộp các lần nạp mới nhất tới khi đủ MIN_ROWS dòng (collector
        # gửi lô nhỏ); phần còn lại là nền để lấy trung vị.
        k, dem = 0, 0
        while k < min(len(hist), RECENT_MAX_JOBS) and dem < MIN_ROWS:
            dem += hist[k]["rows"]
            k += 1
        recent, base = hist[:k], hist[k:]
        issues: list[Issue] = []
        if recent:
            rows = sum(j["rows"] for j in recent)
            rate = (sum((j["parse_rate"] or 0) * j["rows"] for j in recent) / rows) if rows else 0.0
            fill: dict[str, float] = {}
            for col in {c for j in recent for c in j["fill"]}:
                vals = [(j["fill"][col], j["rows"]) for j in recent if col in j["fill"]]
                tot = sum(w for _, w in vals)
                if tot:
                    fill[col] = sum(v * w for v, w in vals) / tot
            issues = compare(rate, fill, rows, base)
        else:
            rate = None
        issues += col_issues.get(s["id"], [])
        status = ("critical" if any(i.severity == "critical" for i in issues)
                  else "warn" if issues
                  else "learning" if len(base) < MIN_HISTORY else "ok")
        out.append({
            "source_key": s["source_key"], "display_name": s["display_name"],
            "status": status, "issues": [i.to_dict() for i in issues],
            "recent_parse_rate": round(rate, 4) if rate is not None else None,
            "baseline_parse_rate": (round(_median([j["parse_rate"] for j in base]), 4)
                                    if len(base) >= MIN_HISTORY else None),
            "jobs_seen": len(hist),
            "last_job_at": hist[0]["at"].isoformat() if hist and hist[0]["at"] else None,
        })
    return out
