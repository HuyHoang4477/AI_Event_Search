"""Khung công cụ cho tác tử (mục 7 của kế hoạch).

Quyết định nền tảng: **không có công cụ `run_sql`, `read_file`, `http_request`.**

Nếu tồn tại một công cụ chạy SQL tuỳ ý thì toàn bộ luận điểm an toàn ở mục 5
sụp đổ — quay về bài toán kiểm duyệt chuỗi. Thay vào đó, không gian hành động
của tác tử là **hữu hạn, có kiểu, và liệt kê được**. Đây là lập luận mạnh hơn
"chúng tôi kiểm tra SQL sinh ra": in được cả bảng công cụ vào báo cáo và nói
*đây là tất cả những gì tác tử làm được*.

Năm bất biến, mỗi cái có test canh:

  1. Mọi công cụ CHỈ ĐỌC, không ghi gì
  2. Kết quả đi qua `to_llm_context()` — tức đã kiểm chứng chỉ-tổng-hợp
  3. Chạy bằng tài khoản của khách hàng (row policy có hiệu lực)
  4. Tham số có kiểu pydantic; sai kiểu là tín hiệu SỬA, không phải ngoại lệ
  5. Có trần số lần gọi
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any, Callable, Protocol

from pydantic import BaseModel, ConfigDict, ValidationError

from app.llm.base import ToolSpec


@dataclass
class ToolContext:
    """Thứ mà công cụ được phép chạm tới.

    Cố tình hẹp: không có kết nối cơ sở dữ liệu tuỳ ý, không có filesystem,
    không có HTTP client. Công cụ nào cần nhiều hơn thế là dấu hiệu nó không
    nên tồn tại.
    """

    tenant: str
    catalog: Any                       # SchemaCatalog
    now: Any                           # datetime — "bây giờ" từ TimeAnchor
    ch_host: str | None = None
    ch_port: int | None = None
    extra: dict[str, Any] = field(default_factory=dict)


class ToolResult(BaseModel):
    model_config = ConfigDict(extra="forbid", arbitrary_types_allowed=True)

    ok: bool
    content: str                       # đã render, sẵn sàng vào prompt
    raw: Any = None                    # bản có cấu trúc, cho nhật ký và state
    error_code: str = ""

    @classmethod
    def fail(cls, code: str, msg: str) -> ToolResult:
        return cls(ok=False, content=msg, error_code=code)


class Tool(Protocol):
    spec: ToolSpec

    def run(self, args: BaseModel, ctx: ToolContext) -> ToolResult: ...


@dataclass
class SimpleTool:
    """Bọc một hàm thành công cụ."""

    spec: ToolSpec
    fn: Callable[[BaseModel, ToolContext], ToolResult]

    def run(self, args: BaseModel, ctx: ToolContext) -> ToolResult:
        return self.fn(args, ctx)


@dataclass
class ToolCallLog:
    seq: int
    tool_name: str
    args: dict[str, Any]
    ok: bool
    duration_ms: int
    error_code: str = ""


class ToolRegistry:
    def __init__(self, tools: list[Tool] | None = None) -> None:
        self._tools: dict[str, Tool] = {}
        for t in tools or []:
            self.add(t)

    def add(self, tool: Tool) -> None:
        name = tool.spec.name
        if name in self._tools:
            raise ValueError(f"công cụ '{name}' đã đăng ký")
        self._tools[name] = tool

    def get(self, name: str) -> Tool | None:
        return self._tools.get(name)

    def names(self) -> list[str]:
        return sorted(self._tools)

    def specs(self) -> list[ToolSpec]:
        return [t.spec for t in self._tools.values()]

    def terminal_names(self) -> set[str]:
        return {n for n, t in self._tools.items() if t.spec.terminal}

    def assert_read_only(self) -> None:
        """Bất biến #1, kiểm được bằng test CI.

        Khoảnh khắc ai đó thêm một công cụ `run_sql` "cho tiện lúc gỡ lỗi",
        toàn bộ mục 5 mất giá trị. Đây là thứ canh việc đó.
        """
        banned = {"run_sql", "execute_sql", "query", "raw_query",
                  "fetch_raw_events", "get_raw_logs", "read_file",
                  "write_file", "http_get", "http_request", "web_search",
                  "shell", "exec", "create_detection_rule", "delete",
                  "update", "insert"}
        found = sorted(set(self._tools) & banned)
        if found:
            raise AssertionError(
                f"công cụ bị cấm có mặt trong registry: {found}. "
                f"Xem mục 7.4 của kế hoạch — danh sách này là một phần của "
                f"luận điểm an toàn, không phải gợi ý.")

    def render_for_prompt(self) -> str:
        """Mô tả công cụ cho chế độ giả lập (model nhỏ không gọi tool được)."""
        out = []
        for name in self.names():
            t = self._tools[name]
            props = t.spec.args_schema.model_json_schema().get("properties", {})
            args = ", ".join(f"{k}: {v.get('type', '?')}" for k, v in props.items())
            mark = " [KẾT THÚC]" if t.spec.terminal else ""
            out.append(f"- {name}({args}){mark}\n    {t.spec.description}")
        return "\n".join(out)


def validate_args(tool: Tool, raw: dict[str, Any]) -> tuple[BaseModel | None, str]:
    """Kiểm tham số. Trả (đối tượng, thông báo lỗi).

    Lỗi tham số KHÔNG kết thúc vòng lặp — nó thành một lượt sửa, dùng lại đúng
    cơ chế của vòng sửa phiếu truy vấn. Một vòng lặp sửa lỗi cho cả hai.
    """
    from app.llm.base import format_validation_errors

    try:
        return tool.spec.args_schema.model_validate(raw), ""
    except ValidationError as e:
        return None, (f"Tham số cho '{tool.spec.name}' không hợp lệ:\n"
                      f"{format_validation_errors(e)}")


def timed_run(tool: Tool, args: BaseModel, ctx: ToolContext) -> tuple[ToolResult, int]:
    t0 = time.perf_counter()
    try:
        res = tool.run(args, ctx)
    except Exception as e:  # noqa: BLE001
        res = ToolResult.fail("TOOL_ERROR", f"{type(e).__name__}: {str(e)[:200]}")
    return res, int((time.perf_counter() - t0) * 1000)
