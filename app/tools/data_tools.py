"""Tám công cụ của Data Agent (mục 7.2 của kế hoạch).

    list_columns         liệt kê cột theo nhóm — khỏi nhồi cả 50 cột vào prompt
    describe_column      chi tiết một cột, kèm giá trị mẫu
    get_distinct_values  top giá trị KÈM SỐ ĐẾM — xoá lỗi sai hoa thường
    get_time_bounds      sự kiện cũ nhất/mới nhất — sửa vấn đề "bây giờ"
    search_examples      tìm câu hỏi mẫu gần giống (RAG)
    preview_query        CHẠY THỬ: phiếu này ra bao nhiêu dòng?
    submit_query      ⏹ nộp phiếu
    ask_clarification ⏹ hỏi lại khi câu hỏi mơ hồ

`preview_query` là công cụ đáng giá nhất. Nó dịch phiếu ra SQL rồi chỉ chạy
`SELECT count()`. Ra 0 dòng thì tác tử biết lọc sai và tự sửa; ra 4 triệu dòng
thì biết cần thu hẹp. Biến tác tử từ "sinh rồi cầu may" thành **tự kiểm chứng**
— mà không lộ gì, chỉ một con số đếm.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.llm.base import ToolSpec
from app.query.ir import QueryIR
from app.tools.base import SimpleTool, ToolContext, ToolResult

# ══════════════════════════════════════════════════════════════════════
# Tham số — phẳng, không lồng nhau (trừ submit_query, bắt buộc lồng).
# Mô hình nhỏ điền JSON có khoá rõ ràng dễ hơn hẳn cấu trúc sâu.
# ══════════════════════════════════════════════════════════════════════

class ListColumnsArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    table: str = Field(default="soc_unified_events")
    role: Literal["time", "identifier", "dimension", "measure", "text", "all"] = "all"


class DescribeColumnArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    table: str = Field(default="soc_unified_events")
    column: str


class DistinctValuesArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    table: str = Field(default="soc_unified_events")
    column: str
    limit: int = Field(default=20, ge=1, le=50)


class TimeBoundsArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    table: str = Field(default="soc_unified_events")


class SearchExamplesArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    query: str
    k: int = Field(default=3, ge=1, le=5)


class PreviewQueryArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    ir: QueryIR


class SubmitQueryArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    ir: QueryIR


class ClarifyArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    question: str = Field(max_length=400)
    suggestions: list[str] = Field(default_factory=list, max_length=4)


# ══════════════════════════════════════════════════════════════════════
# Cài đặt
# ══════════════════════════════════════════════════════════════════════

def _list_columns(a: ListColumnsArgs, ctx: ToolContext) -> ToolResult:
    cat = ctx.catalog
    if not cat.has_table(a.table):
        return ToolResult.fail("UNKNOWN_TABLE",
                               f"không có bảng '{a.table}'")
    cols = cat.columns_of(a.table)
    if a.role != "all":
        cols = [c for c in cols if c.role == a.role]
    if not cols:
        return ToolResult(ok=True, content=f"(không có cột vai trò '{a.role}')")

    lines = []
    for c in sorted(cols, key=lambda x: (x.role, x.name)):
        note = ""
        if c.role == "text":
            note = "  [CHỈ LỌC, không gom nhóm được]"
        elif c.role == "identifier":
            note = "  [gom nhóm được, nhưng cần HAVING count() >= 5]"
        lines.append(f"{c.name:32} {c.role:11}{note}")
    return ToolResult(ok=True,
                      content=f"{len(cols)} cột trong {a.table}:\n"
                              + "\n".join(lines),
                      raw=[c.name for c in cols])


def _describe_column(a: DescribeColumnArgs, ctx: ToolContext) -> ToolResult:
    cat = ctx.catalog
    c = cat.column(a.table, a.column)
    if c is None:
        near = cat.nearest(a.table, a.column)
        return ToolResult.fail(
            "UNKNOWN_COLUMN",
            f"không có cột '{a.column}' trong {a.table}"
            + (f". Gần giống: {near}" if near else ""))

    out = [f"cột        : {c.name}",
           f"bảng       : {c.table}",
           f"kiểu       : {c.ch_type or '(cột tổng hợp)'}",
           f"vai trò    : {c.role}",
           f"mô tả      : {c.description}",
           f"phép tính  : {list(c.allowed_aggs) or '(không)'}",
           f"phép lọc   : {list(c.filter_ops) or '(không)'}"]
    if c.enum_values:
        out.append(f"chỉ nhận   : {list(c.enum_values)}")
    if c.examples:
        out.append(f"ví dụ      : {list(c.examples)}")
    if c.role == "text":
        out.append("LƯU Ý      : cột văn bản — CHỈ lọc được, không gom nhóm được")
    return ToolResult(ok=True, content="\n".join(out), raw=c.name)


def _distinct_values(a: DistinctValuesArgs, ctx: ToolContext) -> ToolResult:
    """Top giá trị kèm số đếm.

    Có hàng rào riêng vì đây là công cụ GẦN NHẤT với việc lộ dữ liệu: chỉ chạy
    trên cột đã khai báo sẵn danh sách giá trị hoặc vai trò `dimension`, và giá
    trị xuất hiện dưới ngưỡng k thì gộp thành "<khác>".
    """
    from app.config import settings
    from app.query.compiler import time_column
    from app.query.executor import QueryError, run_aggregate

    cat = ctx.catalog
    c = cat.column(a.table, a.column)
    if c is None:
        near = cat.nearest(a.table, a.column)
        return ToolResult.fail("UNKNOWN_COLUMN",
                               f"không có cột '{a.column}'"
                               + (f". Gần giống: {near}" if near else ""))
    if c.role in {"text", "identifier"}:
        return ToolResult.fail(
            "COLUMN_NOT_ALLOWED",
            f"không liệt kê giá trị của cột vai trò '{c.role}'. Cột văn bản và "
            f"cột định danh có thể chứa dữ liệu nhạy cảm; dùng "
            f"describe_column để xem mô tả thay thế.")

    # Đường tắt: cột đã khai báo sẵn danh sách giá trị thì khỏi hỏi cơ sở dữ liệu.
    if c.enum_values:
        vals = ", ".join(f"'{v}'" if v else "'' (nguồn không có khái niệm này)"
                         for v in c.enum_values)
        return ToolResult(ok=True,
                          content=f"{a.column} chỉ nhận: {vals}",
                          raw=list(c.enum_values))

    k = settings.k_anonymity_min
    tcol = time_column(a.table)
    sql = (f"SELECT {a.column} AS gia_tri, count() AS so_luong "
           f"FROM soc.{a.table} "
           f"WHERE tenant_id = '{ctx.tenant}' "
           f"GROUP BY {a.column} HAVING count() >= {k} "
           f"ORDER BY so_luong DESC LIMIT {a.limit}")
    try:
        r = run_aggregate(sql, ctx.tenant, verified=True,
                          provenance="signal_probe",
                          host=ctx.ch_host, port=ctx.ch_port)
    except QueryError as e:
        return ToolResult.fail("QUERY_ERROR", str(e))

    if not r.rows:
        return ToolResult(ok=True,
                          content=f"(không giá trị nào của {a.column} xuất hiện "
                                  f"đủ {k} lần)")
    lines = [f"{str(v):40} {n}" for v, n in r.rows]
    return ToolResult(ok=True,
                      content=f"Giá trị của {a.column} (xuất hiện >= {k} lần):\n"
                              + "\n".join(lines),
                      raw=[row[0] for row in r.rows])


def _time_bounds(a: TimeBoundsArgs, ctx: ToolContext) -> ToolResult:
    """Sự kiện cũ nhất và mới nhất.

    Sửa thẳng vấn đề "bây giờ là bao giờ" (mục 4.4): dữ liệu là log lịch sử,
    nên tác tử cần biết khoảng thời gian nào thực sự có dữ liệu.
    """
    from app.query.compiler import time_column
    from app.query.executor import QueryError, run_aggregate

    tcol = time_column(a.table)
    sql = (f"SELECT min({tcol}) AS cu_nhat, max({tcol}) AS moi_nhat, "
           f"count() AS tong_su_kien FROM soc.{a.table} "
           f"WHERE tenant_id = '{ctx.tenant}'")
    try:
        r = run_aggregate(sql, ctx.tenant, verified=True,
                          provenance="signal_probe",
                          host=ctx.ch_host, port=ctx.ch_port)
    except QueryError as e:
        return ToolResult.fail("QUERY_ERROR", str(e))
    if not r.rows or r.rows[0][0] is None:
        return ToolResult(ok=True, content=f"(bảng {a.table} chưa có dữ liệu)")

    lo, hi, n = r.rows[0]
    return ToolResult(
        ok=True,
        content=(f"Bảng {a.table} có {n} sự kiện.\n"
                 f"Cũ nhất  : {lo}\n"
                 f"Mới nhất : {hi}\n"
                 f'LƯU Ý: "bây giờ" của hệ thống được neo vào sự kiện MỚI NHẤT '
                 f"({ctx.now:%Y-%m-%d %H:%M} UTC), không phải giờ thực. Nên "
                 f'"24 giờ qua" nghĩa là 24 giờ tính từ mốc đó.'),
        raw={"min": str(lo), "max": str(hi), "count": n})


def _search_examples(a: SearchExamplesArgs, ctx: ToolContext) -> ToolResult:
    """Tìm câu hỏi mẫu gần giống, kèm phiếu truy vấn tương ứng.

    Kho chỉ chứa 25 câu ĐƯỢC ĐÁNH DẤU trong bộ 60 câu chuẩn; 35 câu còn lại
    giữ kín để chấm điểm (xem `app/rag/ingest_examples.py`). Nếu nạp cả 60 thì
    lúc chấm, tác tử tra ra chính câu đang bị hỏi kèm đáp án.

    `ctx.extra["example_retriever"]` cho phép test cắm bộ tra giả vào.
    """
    retriever = ctx.extra.get("example_retriever")
    if retriever is None:
        from app.rag import examples as ex_mod
        if not ex_mod.available():
            return ToolResult(
                ok=True,
                content="(chưa nạp kho ví dụ mẫu — hãy tự dựng phiếu). "
                        "Chạy: uv run python -m app.rag.ingest_examples")
        retriever = ex_mod.search
    try:
        hits = retriever(a.query, a.k)
    except Exception as e:  # noqa: BLE001
        return ToolResult.fail("RAG_ERROR", str(e)[:200])
    if not hits:
        return ToolResult(ok=True, content="(không tìm thấy ví dụ gần giống)")
    return ToolResult(ok=True,
                      content="\n\n".join(hits), raw=hits)


def _preview_query(a: PreviewQueryArgs, ctx: ToolContext) -> ToolResult:
    """Chạy thử: phiếu này sẽ ra bao nhiêu dòng?

    Dịch phiếu ra SQL rồi chỉ chạy `SELECT count()`. Không lộ gì — chỉ một con
    số — nhưng đủ để tác tử biết filter sai (0 dòng) hay quá rộng (4 triệu dòng)
    TRƯỚC khi làm phiền người duyệt.
    """
    from app.config import settings
    from app.query.compiler import CompileError, compile_ir
    from app.query.executor import QueryError, run_aggregate
    from app.query.guardrail import validate_ir

    ir = a.ir
    rep = validate_ir(ir, ctx.catalog, max_limit=settings.max_limit)
    if not rep.passed:
        return ToolResult.fail("GUARDRAIL", rep.repair_message()
                               or "; ".join(str(v) for v in rep.violations))
    try:
        c = compile_ir(ir, ctx.catalog, ctx.now, tenant=ctx.tenant,
                       k_anonymity_min=settings.k_anonymity_min,
                       max_limit=settings.max_limit)
    except CompileError as e:
        return ToolResult.fail("COMPILE_ERROR", str(e))

    count_sql = (f"SELECT count() AS so_dong FROM ({c.sql.rstrip().rstrip(';')})")
    try:
        r = run_aggregate(count_sql, ctx.tenant, verified=True,
                          provenance="signal_probe",
                          host=ctx.ch_host, port=ctx.ch_port)
    except QueryError as e:
        return ToolResult.fail("QUERY_ERROR", str(e))

    n = r.rows[0][0] if r.rows else 0
    t0, t1 = c.resolved_window
    msg = [f"Phiếu này sẽ trả về {n} dòng.",
           f"Khoảng thời gian đã giải nghĩa: {t0:%Y-%m-%d %H:%M} -> "
           f"{t1:%Y-%m-%d %H:%M} UTC",
           f"Cột kết quả: {c.projections}"]
    if n == 0:
        msg.append("CẢNH BÁO: không có dòng nào. Bộ lọc có thể quá hẹp, hoặc "
                   "khoảng thời gian không có dữ liệu — thử get_time_bounds.")
    if c.notes:
        msg.append("Ghi chú: " + "; ".join(c.notes))
    return ToolResult(ok=True, content="\n".join(msg),
                      raw={"row_count": n, "sql": c.sql})


# ══════════════════════════════════════════════════════════════════════
# Đăng ký
# ══════════════════════════════════════════════════════════════════════

def build_data_registry():
    from app.tools.base import ToolRegistry

    def tool(name, desc, schema, fn, terminal=False):
        return SimpleTool(
            spec=ToolSpec(name=name, description=desc, args_schema=schema,
                          returns_aggregate=True, terminal=terminal),
            fn=fn)

    reg = ToolRegistry([
        tool("list_columns",
             "Liệt kê các cột của một bảng, lọc theo vai trò. Dùng khi chưa "
             "rõ bảng có những cột nào. Ví dụ: "
             '{"table": "v_auth_1m", "role": "measure"}',
             ListColumnsArgs, _list_columns),

        tool("describe_column",
             "Xem chi tiết MỘT cột: kiểu, vai trò, phép tính và phép lọc được "
             "phép, giá trị ví dụ. Ví dụ: "
             '{"table": "soc_unified_events", "column": "event_outcome"}',
             DescribeColumnArgs, _describe_column),

        tool("get_distinct_values",
             "Liệt kê các giá trị thực tế của một cột kèm số lần xuất hiện. "
             "Dùng TRƯỚC khi lọc theo giá trị, để không viết sai hoa thường. "
             'Ví dụ: {"column": "event_category"}',
             DistinctValuesArgs, _distinct_values),

        tool("get_time_bounds",
             "Cho biết sự kiện cũ nhất và mới nhất trong bảng. Dùng khi câu "
             'hỏi nhắc tới thời gian. Ví dụ: {"table": "soc_unified_events"}',
             TimeBoundsArgs, _time_bounds),

        tool("search_examples",
             "Tìm các câu hỏi mẫu gần giống kèm phiếu truy vấn tương ứng. "
             'Ví dụ: {"query": "dò mật khẩu ssh"}',
             SearchExamplesArgs, _search_examples),

        tool("preview_query",
             "CHẠY THỬ một phiếu truy vấn và cho biết nó sẽ trả về bao nhiêu "
             "dòng, KHÔNG hiển thị dữ liệu. Dùng để tự kiểm tra trước khi nộp: "
             "ra 0 dòng nghĩa là bộ lọc sai. "
             'Ví dụ: {"ir": {"intent": "topn", "table": "v_auth_1m", ...}}',
             PreviewQueryArgs, _preview_query),

        tool("submit_query",
             "Nộp phiếu truy vấn cuối cùng. Gọi khi đã chắc chắn.",
             SubmitQueryArgs,
             lambda a, c: ToolResult(ok=True, content="đã nộp", raw=a.ir),
             terminal=True),

        tool("ask_clarification",
             "Hỏi lại người dùng khi câu hỏi quá mơ hồ để dựng thành một truy "
             'vấn cụ thể. Ví dụ: {"question": "Anh muốn xem loại sự kiện nào?", '
             '"suggestions": ["đăng nhập", "mạng", "tiến trình"]}',
             ClarifyArgs,
             lambda a, c: ToolResult(ok=True, content="đã hỏi lại", raw=a),
             terminal=True),
    ])
    reg.assert_read_only()
    return reg
