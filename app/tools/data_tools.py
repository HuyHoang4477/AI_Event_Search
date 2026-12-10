"""Năm công cụ Data Agent cần cho việc dựng phiếu truy vấn.

Schema đầy đủ đã có trong prompt; Data Agent chỉ cần tra giá trị thực tế,
kiểm tra mốc thời gian, tìm ví dụ và nộp phiếu. Phiếu được kiểm tra cú pháp
bằng EXPLAIN tự động trước khi chờ người duyệt.
"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field

from app.llm.base import ToolSpec
from app.query.ir import QueryIR
from app.tools.base import SimpleTool, ToolContext, ToolResult

# ══════════════════════════════════════════════════════════════════════
# Tham số — phẳng, không lồng nhau (trừ submit_query, bắt buộc lồng).
# Mô hình nhỏ điền JSON có khoá rõ ràng dễ hơn hẳn cấu trúc sâu.
# ══════════════════════════════════════════════════════════════════════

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

def _source_filter(ctx: ToolContext) -> str:
    sources = sorted(set((ctx.extra or {}).get("source_systems") or []))
    if not sources:
        return ""
    values = ", ".join("'" + x.replace(chr(92), chr(92) * 2).replace("'", chr(92) + "'") + "'"
                       for x in sources)
    return f" AND source_system IN ({values})"


def _distinct_values(a: DistinctValuesArgs, ctx: ToolContext) -> ToolResult:
    """Top giá trị kèm số đếm.

    Có hàng rào riêng vì đây là công cụ GẦN NHẤT với việc lộ dữ liệu: chỉ chạy
    trên cột đã khai báo sẵn danh sách giá trị hoặc vai trò `dimension`, và giá
    trị xuất hiện dưới ngưỡng k thì gộp thành "<khác>".
    """
    from app.config import settings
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
            f"cột định danh có thể chứa dữ liệu nhạy cảm; dùng schema trong prompt để kiểm tra mô tả thay thế.")

    # Đường tắt: cột đã khai báo sẵn danh sách giá trị thì khỏi hỏi cơ sở dữ liệu.
    if c.enum_values:
        vals = ", ".join(f"'{v}'" if v else "'' (nguồn không có khái niệm này)"
                         for v in c.enum_values)
        return ToolResult(ok=True,
                          content=f"{a.column} chỉ nhận: {vals}",
                          raw=list(c.enum_values))

    k = settings.k_anonymity_min
    sql = (f"SELECT {a.column} AS gia_tri, count() AS so_luong "
           f"FROM soc.{a.table} "
           f"WHERE tenant_id = '{ctx.tenant}'{_source_filter(ctx)} "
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
           f"WHERE tenant_id = '{ctx.tenant}'{_source_filter(ctx)}")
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


# ══════════════════════════════════════════════════════════════════════
# Đăng ký
# ══════════════════════════════════════════════════════════════════════

def build_data_registry(optional_tools: set[str] | None = None):
    from app.tools.base import ToolRegistry

    def tool(name, desc, schema, fn, terminal=False):
        return SimpleTool(
            spec=ToolSpec(name=name, description=desc, args_schema=schema,
                          returns_aggregate=True, terminal=terminal),
            fn=fn)

    optional = [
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

    ]
    terminal = [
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
    ]
    selected = optional if optional_tools is None else [
        t for t in optional if t.spec.name in optional_tools]
    reg = ToolRegistry(selected + terminal)
    reg.assert_read_only()
    return reg
