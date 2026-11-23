"""Dịch phiếu truy vấn thành SQL ClickHouse (mục 4.5 của kế hoạch).

Dựng cây cú pháp bằng `sqlglot.exp` rồi render. Không có f-string nào chứa dữ
liệu người dùng, nên **SQL injection không phải được giảm thiểu — nó bất khả
thi về mặt cấu trúc**.

Bộ dịch tự chèn hai thứ mà AI không được phép quên:
  1. Ràng buộc thời gian (luôn có, kể cả khi phiếu xin "tất cả")
  2. Bộ lọc khách hàng, lấy từ PHIÊN ĐĂNG NHẬP chứ không từ phiếu (mục 2G.5)
  3. HAVING count() >= k khi gom nhóm theo cột định danh
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, field
from functools import reduce

from sqlglot import exp

from app.query.catalog import (PRE_AGGREGATED_TABLES, CatalogColumn,
                               SchemaCatalog, needs_k_anonymity)
from app.query.ir import Filter, Having, Metric, QueryIR

DIALECT = "clickhouse"

BUCKET_FN = {
    "1m": "toStartOfMinute",
    "5m": "toStartOfFiveMinutes",
    "15m": "toStartOfFifteenMinutes",
    "1h": "toStartOfHour",
    "1d": "toStartOfDay",
}
UNIT_SECONDS = {"m": 60, "h": 3600, "d": 86400, "w": 604800}

# Cột thời gian của mỗi bảng. Các view đếm sẵn dùng `bucket` chứ không phải
# `timestamp` — nếu không biết điều này thì mọi truy vấn trên chúng đều hỏng.
TIME_COLUMN = {
    "v_scan_1m": "bucket",
    "v_auth_1m": "bucket",
    "v_session_1m": "bucket",
}


class CompileError(ValueError):
    pass


@dataclass
class CompiledQuery:
    sql: str
    projections: list[str]
    aggregate_aliases: set[str]
    group_keys: list[str]
    k_anon_applied: bool
    resolved_window: tuple[dt.datetime, dt.datetime]
    table: str
    notes: list[str] = field(default_factory=list)


def time_column(table: str) -> str:
    return TIME_COLUMN.get(table, "timestamp")


def resolve_window(ir: QueryIR, now: dt.datetime) -> tuple[dt.datetime, dt.datetime]:
    """Giải nghĩa khoảng thời gian.

    `now` do TimeAnchor cung cấp — ở chế độ data_max nó là sự kiện mới nhất
    trong bảng, không phải giờ máy tính. Dữ liệu là log lịch sử nên nếu tính
    theo giờ máy tính thì mọi câu "24 giờ qua" đều trả về rỗng (mục 4.4).
    """
    tr = ir.time_range
    if tr.kind == "absolute":
        return tr.start, tr.end
    if tr.kind == "all":
        # Vẫn PHẢI có ràng buộc thời gian — "tất cả" nghĩa là 10 năm, không
        # phải bỏ mệnh đề WHERE.
        return now - dt.timedelta(days=3650), now
    n, unit = int(tr.last[:-1]), tr.last[-1]
    return now - dt.timedelta(seconds=n * UNIT_SECONDS[unit]), now


def _lit(value) -> exp.Expression:
    """Hằng số. Mọi giá trị đi qua đây, nên không có đường nào ghép chuỗi thô."""
    if isinstance(value, bool):
        return exp.Literal.number(1 if value else 0)
    if isinstance(value, (int, float)):
        return exp.Literal.number(value)
    if isinstance(value, dt.datetime):
        return exp.Literal.string(value.strftime("%Y-%m-%d %H:%M:%S"))
    return exp.Literal.string(str(value))


def _is_ip(col: CatalogColumn | None) -> bool:
    return bool(col) and ("IPv4" in col.ch_type or "IPv6" in col.ch_type)


def _ip_str(e: exp.Expression) -> exp.Expression:
    """IP (kiểu IPv6) ra chữ; IPv4 bỏ tiền tố ::ffff: — khớp schema.ip_sql()."""
    return exp.Anonymous(this="replaceRegexpOne", expressions=[
        exp.Anonymous(this="toString", expressions=[e]),
        exp.Literal.string("^::ffff:"), exp.Literal.string("")])


def _col_expr(col: CatalogColumn, name: str) -> exp.Expression:
    """Biểu thức đọc cột. IP đổi sang chuỗi để JSON và biểu đồ dùng được."""
    e = exp.column(name)
    if _is_ip(col):
        return _ip_str(e)
    return e


def _coerce(col: CatalogColumn | None, value):
    """Ép giá trị lọc về đúng kiểu cột.

    Sửa sẵn hai lỗi AI hay mắc: lọc cổng bằng chuỗi ('22' thay vì 22), và sai
    hoa thường trên cột có danh sách giá trị ('Authentication' thay vì
    'authentication'). Sửa ở đây thì khỏi tốn một vòng gọi AI.
    """
    if col is None:
        return value
    if any(t in col.ch_type for t in ("Int", "Float")) and isinstance(value, str):
        try:
            return int(value) if "." not in value else float(value)
        except ValueError:
            raise CompileError(
                f"cột '{col.name}' là số, không nhận giá trị '{value}'") from None
    if col.enum_values and isinstance(value, str) and value not in col.enum_values:
        for v in col.enum_values:
            if v.lower() == value.lower():
                return v
    return value


def _filter_expr(f: Filter, cat: SchemaCatalog, table: str) -> exp.Expression:
    col = cat.column(table, f.field)
    if col is None:
        near = cat.nearest(table, f.field)
        hint = f"; gần giống: {near}" if near else ""
        raise CompileError(f"cột '{f.field}' không có trong bảng {table}{hint}")
    if f.op not in col.filter_ops:
        raise CompileError(
            f"cột '{f.field}' (vai trò {col.role}) không dùng được phép lọc "
            f"'{f.op}'; chỉ nhận: {list(col.filter_ops)}")

    is_ip = _is_ip(col)
    left = exp.column(f.field)

    if f.op == "is_empty":
        return (exp.Is(this=left, expression=exp.Null()) if is_ip
                else exp.EQ(this=left, expression=exp.Literal.string("")))
    if f.op == "is_not_empty":
        return (exp.Not(this=exp.Is(this=left, expression=exp.Null())) if is_ip
                else exp.NEQ(this=left, expression=exp.Literal.string("")))

    if f.op == "cidr":
        # isIPAddressInRange nhận chuỗi; IPv4 phải bỏ ::ffff: thì mới khớp
        # dải 10.0.0.0/8.
        return exp.Anonymous(this="isIPAddressInRange", expressions=[
            _ip_str(left), exp.Literal.string(str(f.value))])

    if f.op in {"in", "not_in"}:
        items = [_lit(_coerce(col, v)) for v in f.value]
        if is_ip:
            items = [exp.Anonymous(this="toIPv6", expressions=[i]) for i in items]
        node = exp.In(this=left, expressions=items)
        return exp.Not(this=node) if f.op == "not_in" else node

    if f.op == "between":
        lo, hi = (_lit(_coerce(col, v)) for v in f.value)
        return exp.Between(this=left, low=lo, high=hi)

    if f.op == "contains":
        return exp.Anonymous(this="positionCaseInsensitive", expressions=[
            left, exp.Literal.string(str(f.value))]) > exp.Literal.number(0)
    if f.op == "starts_with":
        return exp.Anonymous(this="startsWith",
                             expressions=[left, exp.Literal.string(str(f.value))])

    right = _lit(_coerce(col, f.value))
    if is_ip:
        right = exp.Anonymous(this="toIPv6", expressions=[right])
    cmp = {"eq": exp.EQ, "neq": exp.NEQ, "gt": exp.GT,
           "gte": exp.GTE, "lt": exp.LT, "lte": exp.LTE}[f.op]
    return cmp(this=left, expression=right)


def _metric_expr(m: Metric, cat: SchemaCatalog, table: str,
                 tcol: str) -> exp.Expression:
    if m.agg == "count":
        return exp.Count(this=exp.Star())

    if m.agg == "count_if":
        return exp.Anonymous(this="countIf",
                             expressions=[_filter_expr(m.condition, cat, table)])

    if m.agg == "rate_per_sec":
        span = exp.Anonymous(this="greatest", expressions=[
            exp.Anonymous(this="dateDiff", expressions=[
                exp.Literal.string("second"),
                exp.Min(this=exp.column(tcol)),
                exp.Max(this=exp.column(tcol))]),
            exp.Literal.number(1)])
        return exp.Div(this=exp.Count(this=exp.Star()), expression=span)

    col = cat.column(table, m.field)
    if col is None:
        near = cat.nearest(table, m.field)
        hint = f"; gần giống: {near}" if near else ""
        raise CompileError(f"cột '{m.field}' không có trong bảng {table}{hint}")
    if m.agg not in col.allowed_aggs:
        raise CompileError(
            f"cột '{m.field}' (vai trò {col.role}) không dùng được phép tính "
            f"'{m.agg}'; chỉ nhận: {list(col.allowed_aggs)}")

    inner = exp.column(m.field)
    if m.agg == "count_distinct":
        return exp.Anonymous(this="uniqExact", expressions=[inner])
    if m.agg == "p95":
        return exp.Anonymous(this="quantile(0.95)", expressions=[inner])
    return {"sum": exp.Sum, "avg": exp.Avg,
            "min": exp.Min, "max": exp.Max}[m.agg](this=inner)


def compile_ir(ir: QueryIR, cat: SchemaCatalog, now: dt.datetime,
               tenant: str, k_anonymity_min: int = 5,
               max_limit: int = 1000,
               source_systems: list[str] | None = None) -> CompiledQuery:
    table = ir.table
    if not cat.has_table(table):
        raise CompileError(f"bảng '{table}' không nằm trong danh sách cho phép")

    tcol = time_column(table)
    t0, t1 = resolve_window(ir, now)
    notes: list[str] = []

    selects: list[exp.Expression] = []
    group_by: list[exp.Expression] = []

    # ── mốc thời gian ───────────────────────────────────────────────
    if ir.time_bucket:
        ts = exp.column(tcol)
        fn = BUCKET_FN.get(ir.time_bucket)
        bucket = (exp.Anonymous(this=fn, expressions=[ts]) if fn
                  else exp.Anonymous(this="toStartOfInterval", expressions=[
                      ts, exp.Interval(this=exp.Literal.number(6),
                                       unit=exp.var("HOUR"))]))
        selects.append(exp.alias_(bucket, "ts"))
        group_by.append(exp.column("ts"))

    # ── cột gom nhóm ────────────────────────────────────────────────
    has_identifier = False
    for d in ir.dimensions:
        col = cat.column(table, d)
        if col is None:
            near = cat.nearest(table, d)
            hint = f"; gần giống: {near}" if near else ""
            raise CompileError(f"cột '{d}' không có trong bảng {table}{hint}")
        if col.is_text:
            # Không sửa được, không cho thử lại: gom nhóm theo cột văn bản là
            # bản dump log thô đội lốt GROUP BY (mục 5, luật R3).
            raise CompileError(
                f"cột '{d}' là cột văn bản, không gom nhóm được. Cột văn bản "
                f"chỉ dùng để LỌC (contains / starts_with).")
        has_identifier = has_identifier or col.is_identifier
        selects.append(exp.alias_(_col_expr(col, d), d))
        group_by.append(exp.column(d))

    # ── phép đếm ────────────────────────────────────────────────────
    agg_aliases: set[str] = set()
    for m in ir.metrics:
        selects.append(exp.alias_(_metric_expr(m, cat, table, tcol), m.alias))
        agg_aliases.add(m.alias)

    # ── WHERE: thời gian + khách hàng + bộ lọc của phiếu ────────────
    where = exp.Between(this=exp.column(tcol), low=_lit(t0), high=_lit(t1))

    # Khách hàng lấy từ PHIÊN, không bao giờ từ phiếu. AI không được phép lọc
    # trên tenant_id (danh mục đặt nó là meta), và row policy của ClickHouse là
    # lớp chặn cuối nếu hai lớp trên hỏng (mục 2G.5).
    where = exp.and_(where, exp.EQ(this=exp.column("tenant_id"),
                                   expression=exp.Literal.string(tenant)))

    # Nguồn dữ liệu do NGƯỜI DÙNG chọn trên giao diện, bộ dịch tự chèn — đúng
    # cùng một cơ chế với tenant_id ở trên, và vì cùng một lý do: thứ gì người
    # dùng đã quyết thì không đưa cho mô hình quyết lại. Tác tử không có ô nào
    # trong phiếu để tự đặt bộ lọc này.
    if source_systems:
        if not cat.column(table, "source_system"):
            raise CompileError(
                f"bảng '{table}' không có cột source_system nên không lọc "
                f"theo nguồn được")
        where = exp.and_(where, exp.In(
            this=exp.column("source_system"),
            expressions=[exp.Literal.string(x) for x in sorted(set(source_systems))]))

    # Bộ lọc trên cột SỐ ĐO mà phiếu cũng đang cộng dồn ⇒ HAVING, không phải WHERE.
    #
    # ĐÃ VẤP (đo 04/11/2026): mô hình hay viết `filters: failures > 0` kèm
    # `metrics: sum(failures) AS failures`. WHERE đó khiến ClickHouse báo
    # ILLEGAL_AGGREGATION vì bí danh `failures` che mất cột gốc; mỗi lần như vậy
    # tốn 1-3 lượt LLM sửa lại. Và kể cả khi chạy được, WHERE lọc từng PHÚT
    # chứ không lọc tổng theo nhóm (ra 30 thay vì 87 trong checklist) — sai ý
    # câu "IP có cả đăng nhập hỏng lẫn thành công". Ý định thật là HAVING.
    moved: list[Having] = []
    kept: list[Filter] = []
    _hop = {"gt", "gte", "lt", "lte", "eq"}
    for f in ir.filters:
        col = cat.column(table, f.field)
        # Trên bảng SỰ KIỆN thô, lọc từng dòng theo số đo là hợp lệ (vd. chỉ cộng
        # các sự kiện có source_bytes > 1000) nên KHÔNG đổi nghĩa. Chỉ chuyển khi
        # bảng đã đếm sẵn theo phút, hoặc khi bí danh trùng tên cột (WHERE sẽ lỗi).
        dem_san = table in PRE_AGGREGATED_TABLES
        m = next((m for m in ir.metrics if m.alias == f.field
                  or (dem_san and m.field == f.field
                      and m.agg in {"sum", "max", "min", "avg"})),
                 None)
        if (m is not None and f.op in _hop and col is not None
                and col.role == "measure"
                and isinstance(f.value, (int, float)) and not isinstance(f.value, bool)):
            moved.append(Having(metric_alias=m.alias, op=f.op, value=float(f.value)))
            notes.append(f"bộ lọc '{f.field} {f.op} {f.value}' trên số đo đã cộng "
                         f"dồn được chuyển thành HAVING {m.alias}")
        else:
            kept.append(f)

    for f in kept:
        if f.field == "tenant_id":
            raise CompileError(
                "không được lọc trên 'tenant_id': khách hàng được xác định từ "
                "phiên đăng nhập, không phải từ truy vấn")
        where = exp.and_(where, _filter_expr(f, cat, table))

    q = exp.select(*selects).from_(exp.table_(table, db="soc")).where(where)
    if group_by:
        q = q.group_by(*group_by)

    # ── HAVING: điều kiện của phiếu + k-anonymity BẮT BUỘC ──────────
    havings: list[exp.Expression] = []
    for h in [*ir.having, *moved]:
        cmp = {"gt": exp.GT, "gte": exp.GTE, "lt": exp.LT,
               "lte": exp.LTE, "eq": exp.EQ}[h.op]
        havings.append(cmp(this=exp.column(h.metric_alias),
                           expression=exp.Literal.number(h.value)))

    k_anon = has_identifier and needs_k_anonymity(table)
    if k_anon:
        # Luật này để MÔ HÌNH không dựng lại được từng cá thể. Chuyên viên SOC
        # xem dòng thô qua đường riêng (/api/events/search) thì không bị áp —
        # cùng dữ liệu, hai mức quyền, vì hai chủ thể khác nhau (mục 8C.3).
        havings.append(exp.GTE(this=exp.Count(this=exp.Star()),
                               expression=exp.Literal.number(k_anonymity_min)))
        notes.append(f"đã tự chèn HAVING count() >= {k_anonymity_min} vì có gom "
                     f"nhóm theo cột định danh")
    if havings:
        q = q.having(reduce(exp.and_, havings))

    if ir.order_by:
        q = q.order_by(exp.Ordered(this=exp.column(ir.order_by.key),
                                   desc=(ir.order_by.direction == "desc")))

    limit = min(ir.limit, max_limit)
    if limit < ir.limit:
        notes.append(f"đã hạ LIMIT từ {ir.limit} xuống {limit}")
    q = q.limit(limit)

    return CompiledQuery(
        sql=q.sql(dialect=DIALECT, pretty=True),
        projections=ir.output_columns,
        aggregate_aliases=agg_aliases,
        group_keys=[g.name for g in group_by],
        k_anon_applied=k_anon,
        resolved_window=(t0, t1),
        table=table,
        notes=notes,
    )
