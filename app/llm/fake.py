"""Nhà cung cấp giả — kịch bản định sẵn, dùng cho test.

Không phải đồ chơi. Nó làm được ba việc mà nhà cung cấp thật không làm được
trong test:

  1. Kiểm vòng lặp sửa lỗi một cách TẤT ĐỊNH: kịch bản "lần 1 trả JSON hỏng,
     lần 2 trả đúng" chạy lại bao nhiêu lần cũng ra kết quả ấy.
  2. Chạy toàn bộ bộ test trong CI mà không cần khoá API, không tốn tiền,
     không phụ thuộc mạng.
  3. Tái hiện đúng những kiểu hỏng của model nhỏ (bọc trong ```json, thêm lời
     dẫn, thiếu trường) để chắc chắn hệ thống chịu được.

Chính vì lớp trừu tượng tồn tại nên thứ này cắm vào được — đó cũng là một luận
cứ cho thiết kế, đáng nêu trong báo cáo.
"""

from __future__ import annotations

from typing import Any, Iterable

from pydantic import BaseModel

from app.llm.base import (BaseProvider, LLMResult, Message, StructuredMode,
                          ToolCallResult, ToolInvocation, ToolMode, ToolSpec)


class FakeProvider(BaseProvider):
    """Trả lần lượt các câu trả lời đã soạn sẵn."""

    name = "fake"
    supported_modes = (StructuredMode.PROMPT_AND_REPAIR,)
    tool_mode = ToolMode.JSON_EMULATED

    def __init__(self, responses: Iterable[str], model: str = "fake-1") -> None:
        self._responses = list(responses)
        self._i = 0
        self.model = model
        self.calls: list[list[Message]] = []   # để test soi lại prompt đã gửi

    @property
    def call_count(self) -> int:
        return self._i

    def _next(self) -> str:
        if self._i >= len(self._responses):
            raise AssertionError(
                f"FakeProvider hết câu trả lời sau {self._i} lần gọi — "
                f"kịch bản test thiếu, hoặc vòng lặp sửa lỗi gọi nhiều hơn dự kiến")
        out = self._responses[self._i]
        self._i += 1
        return out

    def complete(self, messages: list[Message], *, temperature: float = 0.0,
                 max_tokens: int = 2048) -> LLMResult:
        self.calls.append(list(messages))
        return LLMResult(text=self._next(), model=self.model,
                         provider=self.name)

    def _structured_once(self, messages: list[Message], schema: type[BaseModel],
                         mode: StructuredMode, temperature: float,
                         max_tokens: int) -> LLMResult:
        self.calls.append(list(messages))
        return LLMResult(text=self._next(), model=self.model,
                         provider=self.name, structured_mode=mode)

    def call_with_tools(self, messages: list[Message], tools: list[ToolSpec], *,
                        temperature: float = 0.0,
                        max_tokens: int = 2048) -> ToolCallResult:
        """Giả lập gọi công cụ bằng JSON `{"tool": ..., "args": {...}}`.

        Đúng cơ chế mà model nhỏ dùng thật (ToolMode.JSON_EMULATED): nó không
        cần biết cơ chế gọi công cụ của nhà cung cấp là gì, chỉ điền một JSON.
        """
        import json

        self.calls.append(list(messages))
        raw = self._next()
        try:
            obj = json.loads(raw)
        except (json.JSONDecodeError, ValueError):
            return ToolCallResult(text=raw, model=self.model, provider=self.name)

        if not isinstance(obj, dict) or "tool" not in obj:
            return ToolCallResult(text=raw, model=self.model, provider=self.name)

        return ToolCallResult(
            text=raw, model=self.model, provider=self.name,
            invocation=ToolInvocation(name=obj["tool"],
                                      args=obj.get("args", {}),
                                      call_id=obj.get("call_id", "")),
        )


def json_response(obj: Any, *, wrap_code_fence: bool = False,
                  preamble: str = "") -> str:
    """Soạn một câu trả lời JSON, tuỳ chọn thêm kiểu bẩn của model nhỏ."""
    import json

    body = json.dumps(obj, ensure_ascii=False, default=str)
    if wrap_code_fence:
        body = f"```json\n{body}\n```"
    return f"{preamble}\n{body}" if preamble else body
