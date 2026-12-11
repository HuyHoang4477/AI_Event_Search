"""Một đường nạp dữ liệu duy nhất, dùng chung cho dòng lệnh và web.

## Vì sao phải dùng chung

Trước đây chỉ có đường dòng lệnh (`app/data/load.py`). Thêm đường web mà viết
lại logic nạp là tạo ra **hai đường code làm cùng một việc** — và khi hai
đường lệch nhau, đường nào lỏng hơn mới là đường thật. Cụ thể ở đây: nếu
đường web quên chạy kiểm chất lượng, hoặc quên xoá phân vùng cũ trước khi ghi,
thì dữ liệu nạp qua web sẽ khác dữ liệu nạp qua dòng lệnh mà không ai biết.

Nên mọi con đường đều đi qua `ingest()` ở file này:

    dòng lệnh   app/data/load.py       -> ingest()
    tải file    POST /api/ingest/commit -> ingest()
    nối CSDL    POST /api/ingest/db-import -> ingest()

Ba cửa vào, một đường ống.
"""

from __future__ import annotations

import datetime as dt
import logging
from dataclasses import dataclass, field
from typing import Any, Iterable

from app.data import quality, registry
from app.data.mapping import engine, spec
from app.data.schema import COLUMNS, TABLE

log = logging.getLogger("aes.ingest.pipeline")

INSERT_COLUMNS = [c.name for c in COLUMNS if c.name != "raw_source"]


@dataclass
class IngestResult:
    ok: bool
    rows_in: int = 0
    rows_out: int = 0
    rows_unparsed: int = 0
    parse_rate: float = 0.0
    quality: list[dict] = field(default_factory=list)
    blocking: list[str] = field(default_factory=list)
    unparsed_samples: list[str] = field(default_factory=list)
    pattern_hits: dict[str, int] = field(default_factory=dict)
    # B14: lệch so với mức bình thường của nguồn (tỉ lệ bóc tụt, cột rỗng dần)
    drift: list[dict] = field(default_factory=list)
    # cột -> {số giá trị ép kiểu / đọc giờ hỏng, giá trị mẫu} để chạy thử chỉ ra vì sao
    cast_failures: dict[str, dict] = field(default_factory=dict)
    preview: list[dict] = field(default_factory=list)
    partitions: list[str] = field(default_factory=list)
    rows_skipped_duplicate: int = 0     # chế độ append: đã có sẵn nên bỏ qua
    error: str = ""
    job_id: int | None = None
    event_breakdown: dict[str, Any] = field(default_factory=dict)


def classify_event_scope(category: object, action: object, outcome: object) -> str:
    """Chính sách auth_core_v1: tách đăng nhập có kết quả khỏi ngữ cảnh phiên."""
    category = str(category or "").strip().lower()
    action = str(action or "").strip().lower()
    outcome = str(outcome or "").strip().lower()
    if not category:
        return "unclassified"
    if category != "authentication":
        return "outside_authentication"
    if action not in {"logoff", "session"} and outcome in {"success", "failure"}:
        return "authentication"
    return "authentication_context"


def _event_breakdown(rows: list[dict], rows_unparsed: int, rows_in: int) -> dict:
    groups: dict[tuple[str, str, str, str, str, str], int] = {}
    scope = {"authentication": 0, "authentication_context": 0,
             "outside_authentication": 0, "unclassified": 0}
    for row in rows:
        category = str(row.get("event_category") or "").strip().lower()
        action = str(row.get("event_action") or "").strip().lower()
        outcome = str(row.get("event_outcome") or "").strip().lower()
        classification = classify_event_scope(category, action, outcome)
        scope[classification] += 1
        event_code = str(row.get("event_code") or "").strip()
        failure_reason = str(row.get("auth_failure_reason") or "").strip().lower()
        key = (classification, category, action, outcome, event_code, failure_reason)
        groups[key] = groups.get(key, 0) + 1
    return {
        "rows_in": rows_in,
        "parsed": len(rows),
        "unparsed": rows_unparsed,
        "classification_policy": "auth_core_v1",
        "scope": scope,
        "groups": [
            {"classification": k[0], "event_category": k[1],
             "event_action": k[2], "event_outcome": k[3],
             "event_code": k[4], "auth_failure_reason": k[5], "count": count}
            for k, count in sorted(groups.items())
        ],
    }


def to_utc(v: Any) -> Any:
    """Chuẩn hoá datetime về UTC CÓ MANG THÔNG TIN MÚI GIỜ.

    ĐÃ VẤP, và vấp HAI LẦN: bản đầu gọi `.replace(tzinfo=None)` để tạo datetime
    "trần". clickhouse-connect hiểu datetime trần là GIỜ ĐỊA PHƯƠNG của máy
    đang chạy rồi quy về UTC — nên log ghi 03:12 bị lưu thành 20:12 hôm trước
    (lệch đúng 7 tiếng, bằng UTC+7 của Việt Nam).

    Lần một sửa ở `load.py`. Nhưng `pipeline.py` giữ một BẢN SAO của hàm này và
    bản sao đó không được sửa — nên đường web vẫn lệch 7 tiếng so với đường
    dòng lệnh, trên cùng một file log. Không lỗi nào được ném ra; hai lần nạp
    cùng một dữ liệu chỉ đơn giản ra hai mốc thời gian khác nhau.

    Nay chỉ còn MỘT bản, ở đây, và `load.py` dùng lại nó.

    Cách đúng: giữ nguyên thông tin múi giờ, để thư viện tự xử lý.
    """
    if isinstance(v, dt.datetime):
        if v.tzinfo is None:
            return v.replace(tzinfo=dt.timezone.utc)
        return v.astimezone(dt.timezone.utc)
    return v


def to_row_tuple(row: dict[str, Any]) -> list[Any]:
    return [to_utc(row.get(c)) for c in INSERT_COLUMNS]


def partitions_of(rows: list[dict], tenant: str, source_system: str) -> set[str]:
    out = set()
    for r in rows:
        ts = r.get("timestamp")
        if isinstance(ts, dt.datetime):
            out.add(f"('{tenant}', '{source_system}', {ts:%Y%m})")
    return out


def _esc(v: str) -> str:
    return str(v).replace("\\", "\\\\").replace("'", "\\'")


def month_impact(rows: list[dict], tenant: str, source: str, client) -> list[dict]:
    """Nạp những dòng này sẽ ĐỘNG TỚI đâu: theo từng tháng, số sự kiện mới và số
    sự kiện đang có của CÙNG nguồn.

    Phân vùng của bảng là (khách hàng, nguồn, THÁNG), và chế độ "thay thế" xoá
    nguyên phân vùng — nên nạp log của MỘT ngày sẽ xoá các ngày khác cùng tháng.
    Hàm này cho giao diện biết điều đó TRƯỚC khi ghi.
    """
    incoming: dict[str, int] = {}
    for r in rows:
        ts = r.get("timestamp")
        if isinstance(ts, dt.datetime):
            incoming[f"{ts:%Y%m}"] = incoming.get(f"{ts:%Y%m}", 0) + 1
    existing: dict[str, int] = {}
    if incoming:
        res = client.query(
            f"SELECT toYYYYMM(timestamp) AS m, count() FROM soc.{TABLE} "
            f"WHERE tenant_id = '{_esc(tenant)}' AND source_system = '{_esc(source)}' "
            f"GROUP BY m")
        existing = {str(m): int(n) for m, n in res.result_rows}
    return [{"month": f"{m[:4]}-{m[4:]}", "incoming": n,
             "existing": existing.get(m, 0)} for m, n in sorted(incoming.items())]


def _existing_ids(client, tenant: str, source: str, ids: list[str]) -> set[str]:
    """Trong `ids`, những event_id đã có trong bảng (theo từng lô, tránh câu quá dài)."""
    found: set[str] = set()
    for i in range(0, len(ids), 5000):
        chunk = ids[i:i + 5000]
        inlist = ", ".join(f"'{_esc(x)}'" for x in chunk)
        res = client.query(
            f"SELECT event_id FROM soc.{TABLE} WHERE tenant_id = '{_esc(tenant)}' "
            f"AND source_system = '{_esc(source)}' AND event_id IN ({inlist})")
        found.update(r[0] for r in res.result_rows)
    return found


def _looks_xml(data: list) -> bool:
    for x in data[:50]:
        if isinstance(x, dict):
            return False
        t = str(x).lstrip("\ufeff \t\r\n")
        if t:
            return t.startswith("<")
    return False


def map_rows(rule: spec.MappingRule, data: Iterable, tenant: str,
             year_hint: int | None = None):
    """Áp quy tắc ánh xạ. `data` là dòng chữ hoặc bản ghi dict."""
    fmt = rule.parse.format
    if fmt in {"jsonl", "json", "records", "xml"}:
        # Mẫu dạng BẢN GHI đọc cả JSON lẫn Windows Event XML: cùng một sự kiện
        # Windows đến từ Winlogbeat (JSON) hay từ .evtx / Event Viewer (XML)
        # thì vẫn là một mẫu `windows_security`. Nhận theo nội dung, không
        # theo khai báo.
        data = list(data)
        fmt = "xml" if _looks_xml(data) else "jsonl"
    if fmt in {"jsonl", "json", "records"}:
        rows, unparsed, st = engine.run_records(rule, data, year_hint)
    elif fmt in {"csv", "tsv"}:
        rows, unparsed, st = engine.run_delimited(rule, data, year_hint)
    elif fmt == "xml":
        rows, unparsed, st = engine.run_xml(rule, data, year_hint)
    else:
        rows, unparsed, st = engine.run_text(rule, data, year_hint)
    for r in rows:
        r["tenant_id"] = tenant
    return rows, unparsed, st


def ingest(*, rule: spec.MappingRule, data: Iterable, tenant: str,
           client=None, year_hint: int | None = None,
           dry_run: bool = False, input_label: str = "",
           preview_rows: int = 5, rule_text: str = "",
           log_registry: bool = True, replace_partitions: bool = True,
           collector_id: int | None = None,
           enforce_quality: bool = True,
           skip_existing: bool = False,
           agent_id: str = "aes-agent/0.1") -> IngestResult:
    """Chạy trọn một mẻ nạp.

    `dry_run=True` làm đủ mọi thứ TRỪ việc ghi vào ClickHouse — nên màn hình
    xem trước bên web thấy đúng cái mà lần nạp thật sẽ tạo ra, kể cả kết quả
    kiểm chất lượng. Xem trước mà đi đường khác thì nó không còn là xem trước.
    """
    src_id = rule_id = job_id = None
    log.info("pipeline.start tenant=%s source=%s format=%s dry_run=%s "
             "input=%s log_registry=%s", tenant, rule.id, rule.parse.format,
             dry_run, input_label or "(unknown)", log_registry)
    if log_registry:
        src_id = registry.ensure_source(
            tenant, rule.id, rule.display_name or rule.id, rule.parse.format)
        # Lưu YAML NGUYÊN VĂN khi có (đường dòng lệnh đọc từ file). Bản
        # `model_dump_json` đã mất chú thích và thứ tự người viết — mà quy tắc
        # ánh xạ là tài liệu người đọc, không phải chỉ là dữ liệu cho máy.
        rule_id = registry.ensure_rule(
            src_id, rule_text or rule.model_dump_json(indent=1), rule.version)
        job_id = registry.start_job(tenant, src_id, rule_id,
                                    input_label or "(không rõ)",
                                    collector_id=collector_id)

    try:
        rows, unparsed, st = map_rows(rule, data, tenant, year_hint)
        event_breakdown = (_event_breakdown(rows, len(unparsed), st.total)
                           if collector_id is not None else {})
        if collector_id is not None:
            for row in rows:
                row["agent_id"] = agent_id
                row["collector_id"] = str(collector_id)
    except Exception as e:  # noqa: BLE001
        log.exception("pipeline.map.failed tenant=%s source=%s job_id=%s",
                      tenant, rule.id, job_id)
        registry.finish_job(job_id, rows_in=0, rows_out=0, rows_unparsed=0,
                            parse_rate=0.0, status="failed", error=str(e)[:500])
        return IngestResult(ok=False, error=f"{type(e).__name__}: {e}",
                            job_id=job_id)
    log.info("pipeline.map.result tenant=%s source=%s job_id=%s total=%d "
             "parsed=%d unparsed=%d parse_rate=%.4f pattern_hits=%s "
             "cast_failures=%s ipv6_only=%s", tenant, rule.id, job_id, st.total, st.parsed,
             len(unparsed), st.parse_rate, st.pattern_hits, st.cast_failures, st.ipv6)

    # Chốt lần hai cho cùng một lỗi: nếu `timestamp` không phải datetime thì
    # khoá phân vùng không dựng được, và lần nạp lại sẽ NHÂN ĐÔI dữ liệu thay
    # vì ghi đè. Thà từ chối ngay còn hơn im lặng làm hỏng dữ liệu.
    xau = next((r for r in rows
                if r.get("timestamp") is not None
                and not isinstance(r["timestamp"], dt.datetime)), None)
    if xau is not None:
        loi = (f"cột 'timestamp' phải là ngày giờ, đang là "
               f"{type(xau['timestamp']).__name__} ({xau['timestamp']!r}). "
               f"Thêm `parse:` (ví dụ `parse: iso8601`) vào mục map.timestamp.")
        registry.finish_job(job_id, rows_in=st.total, rows_out=0,
                            rows_unparsed=len(unparsed),
                            parse_rate=st.parse_rate, status="failed",
                            error=loi)
        log.error("pipeline.timestamp.invalid tenant=%s source=%s job_id=%s "
                  "value_type=%s", tenant, rule.id, job_id,
                  type(xau["timestamp"]).__name__)
        return IngestResult(ok=False, rows_in=st.total, error=loi, job_id=job_id)

    checks = quality.run_checks(rule, rows, st.parse_rate)
    # B14 — sức khoẻ nguồn: lần nạp này có lệch so với mức THƯỜNG của chính
    # nguồn này không (thiết bị đổi định dạng, đổi tên trường)? Không chặn nạp
    # — chỉ báo, và ghi lại độ lấp từng cột làm nền cho các lần sau.
    from app.data import health
    drift = (health.check_ingest(tenant, rule, rows, st.parse_rate, st.total,
                                 exclude_job=job_id)
             if (log_registry or dry_run) else [])
    if drift:
        log.warning("pipeline.drift tenant=%s source=%s job_id=%s issues=%s",
                    tenant, rule.id, job_id, [(i.kind, i.column, i.observed, i.baseline)
                                              for i in drift])
    if log_registry:
        registry.save_quality(job_id, list(checks)
                              + health.metric_rows(health.fill_metrics(rule, rows))
                              + health.issue_rows(drift))

    q = [{"check": c.check, "column": c.column, "severity": c.severity,
          "passed": c.passed, "observed": c.observed,
          "threshold": c.threshold} for c in checks]
    blocking = ([f"{c.check}({c.column})" for c in checks if c.is_blocking]
                if enforce_quality else [])
    log.info("pipeline.quality tenant=%s source=%s job_id=%s checks=%s "
             "blocking=%s preview_rows=%d", tenant, rule.id, job_id,
             [(c.check, c.column, c.passed, c.observed, c.threshold)
              for c in checks], blocking, min(preview_rows, len(rows)))

    # Xem trước: vài dòng ĐÃ ánh xạ, bỏ cột rỗng cho dễ đọc.
    preview = [{k: (v.isoformat() if isinstance(v, dt.datetime) else v)
                for k, v in r.items()
                if v not in (None, "", [], {}) and k != "tenant_id"}
               for r in rows[:preview_rows]]

    res = IngestResult(
        ok=not blocking, rows_in=st.total, rows_out=len(rows),
        rows_unparsed=len(unparsed), parse_rate=st.parse_rate,
        quality=q, blocking=blocking,
        unparsed_samples=[f"dòng {n}: {ln[:160]}" for n, ln in unparsed[:5]],
        pattern_hits=dict(st.pattern_hits or {}), preview=preview,
        drift=[i.to_dict() for i in drift],
        cast_failures={c: {"count": n, "sample": st.cast_samples.get(c, "")}
                       for c, n in (st.cast_failures or {}).items()},
        job_id=job_id, event_breakdown=event_breakdown)

    if blocking:
        log.warning("pipeline.blocked tenant=%s source=%s job_id=%s reasons=%s",
                    tenant, rule.id, job_id, blocking)
        registry.finish_job(job_id, rows_in=st.total, rows_out=0,
                            rows_unparsed=len(unparsed),
                            parse_rate=st.parse_rate, status="failed",
                            error="; ".join(blocking),
                            event_breakdown=event_breakdown)
        res.error = ("Không đạt kiểm chất lượng mức 'error', không nạp: "
                     + ", ".join(blocking))
        return res

    if dry_run or client is None:
        log.info("pipeline.dry_run.done tenant=%s source=%s job_id=%s "
                 "rows_in=%d rows_out=%d unparsed=%d", tenant, rule.id, job_id,
                 st.total, len(rows), len(unparsed))
        registry.finish_job(job_id, rows_in=st.total, rows_out=0,
                            rows_unparsed=len(unparsed),
                            parse_rate=st.parse_rate, status="success",
                            error="chạy thử, chưa ghi",
                            event_breakdown=event_breakdown)
        return res

    # ── Ghi vào ClickHouse ──────────────────────────────────────────
    # Nạp lại = xoá phân vùng rồi ghi lại. Đây là cách đạt idempotent mà không
    # cần ReplacingMergeTree — với ReplacingMergeTree thì dữ liệu trùng vẫn
    # hiện ra cho tới khi ClickHouse chạy gộp ngầm, mà lúc nào gộp thì mình
    # không điều khiển được.
    # ĐÃ VẤP: `event_raw` từng KHÔNG nằm trong vòng xoá này, nên bảng chính thì
    # idempotent còn bản ghi gốc thì nhân thêm một bộ đầy đủ sau MỖI lần nạp
    # lại — 5 lần nạp ra 5 bản của cùng một `event_id`. Không lỗi nào được ném
    # ra, và trang tra cứu vẫn trông bình thường vì nó lọc theo `event_id`.
    # Chỉ lộ ra khi đếm: `count()` gấp 5 lần `uniqExact(event_id)`.
    # Hai bảng có CÙNG khoá phân vùng nên cùng một chuỗi `p` dùng được cho cả hai.
    parts = sorted(partitions_of(rows, tenant, rule.id))
    if replace_partitions:
        for p in parts:
            log.debug("pipeline.partition.replace tenant=%s source=%s partition=%s",
                      tenant, rule.id, p)
            for t in (TABLE, "event_raw"):
                client.command(f"ALTER TABLE soc.{t} DROP PARTITION {p}")
            for gold in ("gold_scan_1m", "gold_auth_1m", "gold_session_1m"):
                try:
                    client.command(f"ALTER TABLE soc.{gold} DROP PARTITION {p}")
                except Exception:  # noqa: BLE001,S110
                    pass
    res.partitions = parts

    # Chế độ THÊM VÀO (replace_partitions=False) + skip_existing: bỏ các sự kiện
    # đã có (cùng event_id, đã băm từ nội dung) nên nạp lại cùng file hai lần
    # KHÔNG nhân đôi. Làm TRƯỚC khi chèn để bảng đếm sẵn (MV) cũng không cộng dồn.
    if skip_existing and not replace_partitions and rows:
        have = _existing_ids(client, tenant, rule.id, [r["event_id"] for r in rows])
        if have:
            rows = [r for r in rows if r["event_id"] not in have]
            res.rows_skipped_duplicate = len(have)
            res.rows_out = len(rows)
            event_breakdown["duplicates"] = len(have)
            log.info("pipeline.append.skip_existing tenant=%s source=%s skipped=%d "
                     "remaining=%d", tenant, rule.id, len(have), len(rows))
    if not rows:
        registry.finish_job(job_id, rows_in=st.total, rows_out=0,
                            rows_unparsed=len(unparsed),
                            parse_rate=st.parse_rate, status="success",
                            error="mọi sự kiện đã có sẵn, không ghi thêm",
                            event_breakdown=event_breakdown)
        if collector_id is not None:
            registry.update_agent_collector(collector_id, events=0)
        return res

    client.insert(f"soc.{TABLE}", [to_row_tuple(r) for r in rows],
                  column_names=INSERT_COLUMNS)
    client.insert(
        "soc.event_raw",
        [[r["event_id"], tenant, rule.id, to_utc(r["timestamp"]),
          r.get("message", "")] for r in rows],
        column_names=["event_id", "tenant_id", "source_system", "timestamp",
                      "raw_source"])

    from app.query.executor import invalidate_now_cache
    invalidate_now_cache(tenant)   # "bây giờ" của dashboard/tác tử đã cũ

    registry.finish_job(job_id, rows_in=st.total, rows_out=len(rows),
                        rows_unparsed=len(unparsed),
                        parse_rate=st.parse_rate, status="success",
                        event_breakdown=event_breakdown)
    moi_nhat = max((r["timestamp"] for r in rows if r.get("timestamp")),
                   default=None)
    if collector_id is not None:
        registry.update_agent_collector(collector_id, events=len(rows),
                                        last_event_at=moi_nhat)
    else:
        registry.touch_collector(tenant, src_id, input_label or rule.id,
                                 len(rows), moi_nhat)
    log.info("pipeline.commit.done tenant=%s source=%s job_id=%s rows_in=%d "
             "rows_out=%d unparsed=%d partitions=%s", tenant, rule.id, job_id,
             st.total, len(rows), len(unparsed), parts)
    return res


def admin_client(host: str | None = None, port: int | None = None):
    """Kết nối ClickHouse bằng tài khoản quản trị — CHỈ để nạp dữ liệu.

    Đây là tài khoản duy nhất được ghi. Tuyệt đối không dùng nó cho đường phục
    vụ truy vấn: mọi truy vấn của tác tử và của chuyên viên đều đi qua tài
    khoản chỉ-đọc theo khách hàng, để row policy có hiệu lực.
    """
    import clickhouse_connect

    from app.config import settings
    return clickhouse_connect.get_client(
        host=host or settings.clickhouse_host,
        port=port or settings.clickhouse_port,
        username=settings.clickhouse_admin_user,
        password=settings.clickhouse_admin_password)
