"""Thực thi SQL trên ClickHouse bằng tài khoản CỦA KHÁCH HÀNG.

Điểm quan trọng: mỗi khách hàng một tài khoản ClickHouse riêng, vì ROW POLICY
gắn vào TÀI KHOẢN. Dùng chung một tài khoản thì policy không phân biệt được ai
với ai — và đó là lớp chặn cuối cùng khi mọi thứ ở tầng ứng dụng đều hỏng
(mục 2G.4).

Hai đường thực thi, cố ý tách hẳn nhau:

    run_aggregate()  tài khoản soc_ai_*        -> AggregateResult (AI đọc được)
    run_rows()       tài khoản soc_explorer_*  -> RowResult (CHỈ con người)
"""

from __future__ import annotations

import datetime as dt
import hashlib
import ipaddress
import logging
import time
from functools import lru_cache

from app.config import settings
from app.query.results import AggregateResult, RowResult

log = logging.getLogger("aes.investigation")


class QueryError(RuntimeError):
    """Lỗi từ ClickHouse, đã rút gọn cho người đọc."""


def _clean(msg: str) -> str:
    """Rút thông báo lỗi ClickHouse về một dòng có ích."""
    for line in str(msg).splitlines():
        if "DB::Exception" in line:
            return line.split("DB::Exception:")[-1].strip()[:300]
    return str(msg).strip()[:300]


@lru_cache(maxsize=32)
def _client(user: str, password: str, host: str, port: int):
    import clickhouse_connect

    # KHÔNG gửi giới hạn theo từng truy vấn. Giới hạn nằm ở HỒ SƠ TÀI KHOẢN
    # trên máy chủ (`05_grants.sql`), và đó là chỗ mạnh hơn.
    #
    # ĐÃ VẤP: đoạn này từng gửi max_execution_time / max_result_rows /
    # max_rows_to_read kèm mỗi kết nối, với lý do "ép giới hạn kể cả khi hồ sơ
    # tài khoản bị sửa". Lý do đó tự mâu thuẫn:
    #
    #   - Mọi tài khoản phục vụ đều có `readonly = 1`, mà `readonly = 1` nghĩa
    #     là truy vấn KHÔNG ĐỔI ĐƯỢC SETTING nào. Nên việc gửi vừa bất khả
    #     thi vừa thừa — chính `readonly = 1` mới là thứ bảo đảm một câu truy
    #     vấn không tự nâng giới hạn của mình.
    #   - Nó "chạy được" với `soc_ai_*` chỉ vì các giá trị gửi đi TRÙNG KHỚP
    #     hồ sơ máy chủ (30 giây), nên không có gì thay đổi. Với
    #     `soc_explorer_*` (hồ sơ 60 giây) thì đó là một thay đổi thật, và
    #     ClickHouse từ chối: `Setting max_execution_time is readonly` —
    #     làm HỎNG toàn bộ đường xem log thô của con người.
    #
    # Bài học: một lớp phòng vệ chỉ "hoạt động" khi nó không làm gì cả thì
    # không phải một lớp phòng vệ.
    #
    # ĐÃ VẤP (đo 04/11/2026): client này được chia sẻ giữa mọi luồng (lru_cache),
    # còn clickhouse_connect mặc định gắn MỘT session_id cho cả client và
    # ClickHouse cấm hai truy vấn đồng thời trong cùng một session. Trình duyệt
    # mở dashboard bằng 6 request song song ⇒ 25/30 lời gọi trả HTTP 400
    # "Attempt to execute concurrent queries within the same session".
    # Các tài khoản phục vụ là readonly nên không cần session; tắt session_id.
    return clickhouse_connect.get_client(
        host=host, port=port, username=user, password=password,
        autogenerate_session_id=False,
    )


def _run(sql: str, user: str, password: str, host: str | None, port: int | None):
    client = _client(user, password,
                     host or settings.clickhouse_host,
                     port or settings.clickhouse_port)
    t0 = time.perf_counter()
    sql_hash = hashlib.sha256(sql.encode("utf-8")).hexdigest()[:12]
    log.info("investigation.query_start sql_hash=%s sql_chars=%d", sql_hash,
             len(sql))
    try:
        res = client.query(sql)
    except Exception as e:  # noqa: BLE001
        log.warning("investigation.query_failed sql_hash=%s error_type=%s",
                    sql_hash, type(e).__name__)
        raise QueryError(_clean(e)) from None
    elapsed = int((time.perf_counter() - t0) * 1000)
    log.info("investigation.query_done sql_hash=%s rows=%d columns=%d "
             "elapsed_ms=%d", sql_hash, len(res.result_rows),
             len(res.column_names), elapsed)
    return res, elapsed


def _cell(v):
    """B12: cột IP là IPv6 nên IPv4 đọc ra thành ::ffff:10.0.0.5. Quy về IPv4
    như trước, để giao diện / drilldown / AI thấy "10.0.0.5"."""
    if isinstance(v, ipaddress.IPv6Address) and v.ipv4_mapped:
        return v.ipv4_mapped
    return v


def _rows(res) -> list[list]:
    return [[_cell(v) for v in r] for r in res.result_rows]


def run_aggregate(sql: str, tenant: str, *,
                  verified: bool,
                  window: tuple[dt.datetime, dt.datetime] | None = None,
                  provenance: str = "compiled_ir",
                  host: str | None = None,
                  port: int | None = None) -> AggregateResult:
    """Chạy truy vấn tổng hợp bằng tài khoản AI của khách hàng.

    `verified` phải do bộ kiểm duyệt lớp 3 truyền vào. Nó quyết định kết quả có
    được phép đi vào prompt hay không — xem app/query/results.py.
    """
    user, password = settings.clickhouse_ai_credentials(tenant)
    res, ms = _run(sql, user, password, host, port)
    rows = _rows(res)
    return AggregateResult(
        columns=list(res.column_names),
        rows=rows,
        row_count=len(rows),
        provenance=provenance,
        k_anon_min=settings.k_anonymity_min,
        aggregate_only_verified=verified,
        elapsed_ms=ms,
        resolved_window=window,
    )


def run_rows(sql: str, tenant: str, *,
             host: str | None = None,
             port: int | None = None) -> RowResult:
    """Chạy truy vấn trả về DÒNG THÔ, bằng tài khoản của CON NGƯỜI.

    Kết quả của hàm này không bao giờ đi vào prompt: `RowResult` không có đường
    nào tới `to_llm_context()`. Đó là ranh giới ở mục 8C — dòng log thô tới
    trình duyệt chuyên viên thì được, tới mô hình ngôn ngữ thì không.
    """
    user, password = settings.clickhouse_explorer_credentials(tenant)
    res, _ = _run(sql, user, password, host, port)
    rows = _rows(res)
    return RowResult(
        columns=list(res.column_names),
        rows=rows,
        row_count=len(rows),
        sql=sql,
    )


_NOW_TTL = 30.0
_now_cache: dict[tuple, tuple[float, dt.datetime]] = {}


_data_changed_hooks: list = []


def on_data_changed(fn) -> None:
    """Đăng ký hàm chạy khi dữ liệu của một khách hàng vừa đổi (nạp mới).

    Để các bộ đệm khác (vd. trang tổng quan) tự xoá mà không bắt mọi đường nạp
    phải biết chúng tồn tại.
    """
    if fn not in _data_changed_hooks:
        _data_changed_hooks.append(fn)


def invalidate_now_cache(tenant: str | None = None) -> None:
    """Xoá bộ đệm "bây giờ" và mọi bộ đệm đăng ký — gọi sau khi nạp dữ liệu mới."""
    for k in [k for k in _now_cache if tenant is None or k[0] == tenant]:
        _now_cache.pop(k, None)
    for fn in _data_changed_hooks:
        try:
            fn(tenant)
        except Exception:  # noqa: BLE001 - một hook hỏng không được chặn việc nạp
            log.warning("executor.hook_failed hook=%s", getattr(fn, "__name__", fn))


def data_max_timestamp(tenant: str, *, source_systems: list[str] | None = None,
                       host: str | None = None,
                       port: int | None = None) -> dt.datetime:
    """Sự kiện mới nhất trong bảng — dùng làm "bây giờ" (mục 4.4).

    Dữ liệu là log lịch sử, nên tính "24 giờ qua" theo giờ máy tính sẽ trả về
    rỗng. Neo vào sự kiện mới nhất thì câu hỏi vẫn có nghĩa.

    Có bộ đệm 30 giây theo khách hàng: `max(timestamp)` quét cả bảng (khoá sắp
    xếp bắt đầu bằng event_category) và từng được gọi ở MỖI request chat, MỖI
    lần duyệt và 5 lần mỗi lần mở dashboard. Đệm tách theo nguồn được chọn;
    nạp dữ liệu mới thì xoá đệm.
    """
    sources = tuple(sorted(set(source_systems or [])))
    key = (tenant, sources, host, port)
    hit = _now_cache.get(key)
    if hit and time.monotonic() - hit[0] < _NOW_TTL:
        return hit[1]
    user, password = settings.clickhouse_ai_credentials(tenant)
    where = ""
    if sources:
        literals = ", ".join("'" + x.replace(chr(92), chr(92) * 2).replace("'", chr(92) + "'") + "'"
                              for x in sources)
        where = f" WHERE source_system IN ({literals})"
    res, _ = _run("SELECT max(timestamp) FROM soc.soc_unified_events" + where,
                  user, password, host, port)
    v = res.result_rows[0][0] if res.result_rows else None
    if v is None:
        return dt.datetime.now(dt.timezone.utc)
    v = v if v.tzinfo else v.replace(tzinfo=dt.timezone.utc)
    _now_cache[key] = (time.monotonic(), v)
    return v
