"""Nhà cung cấp tương thích OpenAI.

Một lớp này phủ được: OpenAI, vLLM, Groq, OpenRouter, Ollama (endpoint /v1),
VÀ Gemini — Google có endpoint tương thích OpenAI tại
`https://generativelanguage.googleapis.com/v1beta/openai/`.

Đó là lý do chỉ cần hai thư viện cho cả thị trường: `openai` và `anthropic`.

Hai chế độ ép JSON, thử theo thứ tự:

    NATIVE_JSON_SCHEMA  response_format={"type":"json_schema", strict:True}
                        Giải mã bị ràng buộc bởi ngữ pháp -> ~100% hợp lệ ngay
                        lần đầu. Chỉ OpenAI và vLLM đời mới hỗ trợ.
    JSON_MODE           response_format={"type":"json_object"}
                        Chỉ ép "phải là JSON", không ép đúng mẫu -> mẫu phải
                        nằm trong prompt, và vòng lặp sửa lỗi có việc để làm.
"""

from __future__ import annotations

import logging
import time
from typing import Any

from pydantic import BaseModel

from app.llm.prompt_log import log_llm_turn
from app.llm.usage import record_usage
from app.llm.base import (BaseProvider, LLMResult, LLMUnavailable, Message,
                          StructuredMode, ToolCallResult, ToolInvocation,
                          ToolMode, ToolSpec)
from app.llm.json_schema import (inject_schema_into_system, to_plain_schema,
                                 to_strict_schema)

log = logging.getLogger("aes.llm")

class OpenAICompatProvider(BaseProvider):
    name = "openai_compat"
    tool_mode = ToolMode.NATIVE_TOOLS

    def __init__(self, model: str, api_key: str | None = None,
                 base_url: str | None = None,
                 strict_schema: bool = True, timeout: float = 60.0) -> None:
        try:
            from openai import OpenAI
        except ImportError as e:  # pragma: no cover
            raise LLMUnavailable(
                "chưa cài thư viện 'openai' — chạy: uv add openai") from e

        self.model = model
        # Giữ lại để kiểm chứng được prompt đang đi TỚI ĐÂU. Không có nó thì
        # câu "mô hình chạy trên máy, dữ liệu không rời khỏi hệ thống" chỉ
        # kiểm được bằng cách đọc cấu hình, chứ không hỏi thẳng hệ thống được.
        self.base_url = base_url
        # Giữ kết nối sống lâu (mặc định httpx chỉ 5 giây): mở lại kết nối tới
        # nhà cung cấp tốn 8+ giây khi DNS chậm (xem app/llm/netcache.py).
        import httpx
        from app.llm import netcache
        netcache.install()
        from urllib.parse import urlparse
        netcache.allow(urlparse(base_url or "").hostname)
        self._client = OpenAI(
            api_key=api_key or "unused", base_url=base_url, timeout=timeout,
            http_client=httpx.Client(
                timeout=timeout,
                limits=httpx.Limits(max_connections=50,
                                    max_keepalive_connections=20,
                                    keepalive_expiry=120.0)))
        # Endpoint tương thích (Gemini, một số bản vLLM) thường KHÔNG hỗ trợ
        # chế độ strict, nên cho phép hạ xuống JSON_MODE ngay từ cấu hình.
        self.supported_modes = (
            (StructuredMode.NATIVE_JSON_SCHEMA, StructuredMode.JSON_MODE)
            if strict_schema else (StructuredMode.JSON_MODE,)
        )

    def _chat(self, messages: list[Message], temperature: float,
              max_tokens: int, **kw) -> tuple[Any, int]:
        t0 = time.perf_counter()
        dumped = [m.model_dump() for m in messages]
        tools_arg = kw.get("tools")
        extra_arg = {k: v for k, v in kw.items() if k != "tools"}
        try:
            r = self._client.chat.completions.create(
                model=self.model,
                messages=dumped,
                temperature=temperature, max_tokens=max_tokens, **kw)
        except Exception as e:  # noqa: BLE001
            ms = int((time.perf_counter() - t0) * 1000)
            record_usage(None, None)
            log_llm_turn(
                provider=self.name, model=self.model, messages=dumped,
                tools=tools_arg, extra_params=extra_arg,
                latency_ms=ms, error=f"{type(e).__name__}: {str(e)[:200]}",
            )
            raise LLMUnavailable(f"{type(e).__name__}: {str(e)[:200]}") from None
        ms = int((time.perf_counter() - t0) * 1000)
        usage = getattr(r, "usage", None)
        p_tok = getattr(usage, "prompt_tokens", None)
        c_tok = getattr(usage, "completion_tokens", None)
        record_usage(p_tok, c_tok)
        log_llm_turn(
            provider=self.name, model=self.model, messages=dumped,
            tools=tools_arg, extra_params=extra_arg,
            prompt_tokens=p_tok, completion_tokens=c_tok, latency_ms=ms,
        )
        return r, ms

    def _result(self, r: Any, ms: int, mode: StructuredMode | None,
                text: str | None = None) -> LLMResult:
        u = getattr(r, "usage", None)
        if getattr(r.choices[0], "finish_reason", None) == "length":
            # Câu trả lời bị CẮT vì chạm max_tokens. Với mô hình suy luận, phần
            # "nghĩ" cũng tính vào trần — JSON cụt trông y như mô hình sai mẫu.
            log.warning("llm.truncated provider=%s model=%s completion_tokens=%s",
                        self.name, self.model, getattr(u, "completion_tokens", None))
        return LLMResult(
            text=text if text is not None else (r.choices[0].message.content or ""),
            model=self.model, provider=self.name, structured_mode=mode,
            prompt_tokens=getattr(u, "prompt_tokens", None),
            completion_tokens=getattr(u, "completion_tokens", None),
            latency_ms=ms,
        )

    def complete(self, messages: list[Message], *, temperature: float = 0.0,
                 max_tokens: int = 2048) -> LLMResult:
        r, ms = self._chat(messages, temperature, max_tokens)
        return self._result(r, ms, None)

    def _structured_once(self, messages: list[Message], schema: type[BaseModel],
                         mode: StructuredMode, temperature: float,
                         max_tokens: int) -> LLMResult:
        kw: dict[str, Any] = {}
        msgs = messages

        if mode is StructuredMode.NATIVE_JSON_SCHEMA:
            kw["response_format"] = {
                "type": "json_schema",
                "json_schema": {"name": schema.__name__, "strict": True,
                                "schema": to_strict_schema(schema)},
            }
        elif mode is StructuredMode.JSON_MODE:
            kw["response_format"] = {"type": "json_object"}
            msgs = inject_schema_into_system(messages, schema)

        try:
            r, ms = self._chat(msgs, temperature, max_tokens, **kw)
        except LLMUnavailable:
            # Endpoint không nhận chế độ strict -> hạ xuống JSON_MODE và nhớ
            # lại, để lần sau khỏi phí một vòng gọi.
            if mode is StructuredMode.NATIVE_JSON_SCHEMA:
                self.supported_modes = (StructuredMode.JSON_MODE,)
                return self._structured_once(messages, schema,
                                             StructuredMode.JSON_MODE,
                                             temperature, max_tokens)
            raise
        return self._result(r, ms, mode)

    def call_with_tools(self, messages: list[Message], tools: list[ToolSpec], *,
                        temperature: float = 0.0,
                        max_tokens: int = 2048) -> ToolCallResult:
        import json

        payload = [{
            "type": "function",
            "function": {"name": t.name, "description": t.description,
                         "parameters": to_plain_schema(t.args_schema)},
        } for t in tools]

        r, ms = self._chat(messages, temperature, max_tokens, tools=payload)
        msg = r.choices[0].message
        calls = getattr(msg, "tool_calls", None)
        if not calls:
            return ToolCallResult(**self._result(r, ms, None).model_dump())

        c = calls[0]
        try:
            args = json.loads(c.function.arguments or "{}")
        except (json.JSONDecodeError, ValueError):
            args = {}
        base = self._result(r, ms, None, text=c.function.arguments or "")
        return ToolCallResult(
            **base.model_dump(),
            invocation=ToolInvocation(name=c.function.name, args=args,
                                      call_id=c.id or ""))


class AnthropicProvider(BaseProvider):
    """Claude. Ép JSON bằng cách BẮT gọi một công cụ có `input_schema` đúng mẫu.

    Đây là ví dụ rõ nhất cho việc vì sao chế độ phải tường minh: cùng một lời
    gọi `structured()`, nhà cung cấp này làm bằng cơ chế khác hẳn OpenAI, và
    phần đánh giá cần biết chính xác cơ chế nào đã được dùng.
    """

    name = "anthropic"
    supported_modes = (StructuredMode.TOOL_CALL,)
    tool_mode = ToolMode.NATIVE_TOOLS

    def __init__(self, model: str, api_key: str | None = None,
                 timeout: float = 60.0) -> None:
        try:
            from anthropic import Anthropic
        except ImportError as e:  # pragma: no cover
            raise LLMUnavailable(
                "chưa cài thư viện 'anthropic' — chạy: uv add anthropic") from e

        self.model = model
        self._client = Anthropic(api_key=api_key, timeout=timeout)

    @staticmethod
    def _split(messages: list[Message]) -> tuple[str, list[dict]]:
        sys_text = "\n\n".join(m.content for m in messages if m.role == "system")
        turns = [{"role": m.role, "content": m.content}
                 for m in messages if m.role != "system"]
        return sys_text, turns

    def _send(self, messages: list[Message], temperature: float,
              max_tokens: int, **kw) -> tuple[Any, int]:
        sys_text, turns = self._split(messages)
        dumped = [m.model_dump() for m in messages]
        tools_arg = kw.get("tools")
        extra_arg = {k: v for k, v in kw.items() if k != "tools"}
        t0 = time.perf_counter()
        try:
            r = self._client.messages.create(
                model=self.model, system=sys_text or None, messages=turns,
                temperature=temperature, max_tokens=max_tokens, **kw)
        except Exception as e:  # noqa: BLE001
            ms = int((time.perf_counter() - t0) * 1000)
            record_usage(None, None)
            log_llm_turn(
                provider=self.name, model=self.model, messages=dumped,
                tools=tools_arg, extra_params=extra_arg,
                latency_ms=ms, error=f"{type(e).__name__}: {str(e)[:200]}",
            )
            raise LLMUnavailable(f"{type(e).__name__}: {str(e)[:200]}") from None
        ms = int((time.perf_counter() - t0) * 1000)
        p_tok, c_tok = self._usage(r)
        record_usage(p_tok, c_tok)
        log_llm_turn(
            provider=self.name, model=self.model, messages=dumped,
            tools=tools_arg, extra_params=extra_arg,
            prompt_tokens=p_tok, completion_tokens=c_tok, latency_ms=ms,
        )
        return r, ms

    def _usage(self, r: Any) -> tuple[int | None, int | None]:
        u = getattr(r, "usage", None)
        prompt = getattr(u, "input_tokens", None)
        if prompt is not None:
            prompt += (getattr(u, "cache_read_input_tokens", 0) or 0)
            prompt += (getattr(u, "cache_creation_input_tokens", 0) or 0)
        return prompt, getattr(u, "output_tokens", None)

    def complete(self, messages: list[Message], *, temperature: float = 0.0,
                 max_tokens: int = 2048) -> LLMResult:
        r, ms = self._send(messages, temperature, max_tokens)
        text = "".join(b.text for b in r.content if getattr(b, "type", "") == "text")
        p, c = self._usage(r)
        return LLMResult(text=text, model=self.model, provider=self.name,
                         prompt_tokens=p, completion_tokens=c, latency_ms=ms)

    def _structured_once(self, messages: list[Message], schema: type[BaseModel],
                         mode: StructuredMode, temperature: float,
                         max_tokens: int) -> LLMResult:
        import json
        import re

        tool_name = "emit_" + re.sub(r"(?<!^)(?=[A-Z])", "_",
                                     schema.__name__).lower()
        tool = {"name": tool_name,
                "description": (schema.__doc__ or "Trả về kết quả có cấu trúc.")[:900],
                "input_schema": to_plain_schema(schema)}

        r, ms = self._send(messages, temperature, max_tokens,
                           tools=[tool],
                           tool_choice={"type": "tool", "name": tool_name})
        block = next((b for b in r.content if getattr(b, "type", "") == "tool_use"),
                     None)
        text = (json.dumps(block.input, ensure_ascii=False) if block
                else "".join(b.text for b in r.content
                             if getattr(b, "type", "") == "text"))
        p, c = self._usage(r)
        return LLMResult(text=text, model=self.model, provider=self.name,
                         structured_mode=mode, prompt_tokens=p,
                         completion_tokens=c, latency_ms=ms)

    def call_with_tools(self, messages: list[Message], tools: list[ToolSpec], *,
                        temperature: float = 0.0,
                        max_tokens: int = 2048) -> ToolCallResult:
        import json

        payload = [{"name": t.name, "description": t.description[:900],
                    "input_schema": to_plain_schema(t.args_schema)}
                   for t in tools]
        r, ms = self._send(messages, temperature, max_tokens, tools=payload)
        block = next((b for b in r.content if getattr(b, "type", "") == "tool_use"),
                     None)
        p, c = self._usage(r)
        if block is None:
            text = "".join(b.text for b in r.content
                           if getattr(b, "type", "") == "text")
            return ToolCallResult(text=text, model=self.model,
                                  provider=self.name, prompt_tokens=p,
                                  completion_tokens=c, latency_ms=ms)
        return ToolCallResult(
            text=json.dumps(block.input, ensure_ascii=False),
            model=self.model, provider=self.name, prompt_tokens=p,
            completion_tokens=c, latency_ms=ms,
            invocation=ToolInvocation(name=block.name, args=block.input,
                                      call_id=getattr(block, "id", "")))
