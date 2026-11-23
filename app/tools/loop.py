"""Vòng lặp gọi công cụ (mục 7.5 của kế hoạch).

Ba chi tiết quan trọng:

  - **Lỗi tham số không kết thúc vòng lặp.** Nó thành một lượt sửa, dùng lại
    đúng cơ chế của vòng sửa phiếu truy vấn. Một vòng lặp sửa lỗi cho cả hai.

  - **Cạn ngân sách không được im lặng thất bại.** Phải ép tác tử kết thúc bằng
    thông tin đang có, hoặc trả về lý do rõ ràng.

  - **Mọi lượt ghi vào nhật ký**, nên giao diện hiển thị được timeline
    "đang xem giá trị của event_outcome… đang thử số dòng… đã sinh truy vấn".
    Đó là màn hình "tác tử đang suy nghĩ" có nội dung thật, không phải vòng xoay.
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from typing import Any

from app.llm.base import (LLMProvider, Message, ToolInvocation, ToolMode,
                          assistant, user)
from app.tools.base import (ToolCallLog, ToolContext, ToolRegistry, ToolResult,
                            timed_run, validate_args)

log = logging.getLogger("aes.investigation")


@dataclass
class LoopOutcome:
    status: str                        # submitted | clarify | budget | failed | text
    tool_name: str = ""
    args: Any = None                   # đối tượng pydantic của công cụ kết thúc
    text: str = ""
    calls: list[ToolCallLog] = field(default_factory=list)
    messages: list[Message] = field(default_factory=list)
    llm_calls: int = 0


# Mẫu cho chế độ giả lập: model nhỏ không gọi công cụ được thì điền JSON.
EMULATED_INSTRUCTIONS = """\
Bạn có các công cụ sau:

{tools}

Mỗi lượt, trả về ĐÚNG MỘT object JSON, không kèm giải thích:

    {{"tool": "tên_công_cụ", "args": {{...}}}}

Gọi công cụ [KẾT THÚC] khi đã đủ thông tin."""


class _EmulatedChoice:
    """Mẫu pydantic dựng động cho chế độ giả lập."""

    @staticmethod
    def build(names: list[str]):
        from typing import Literal

        from pydantic import BaseModel, Field, create_model

        return create_model(
            "ToolChoice",
            tool=(Literal[tuple(names)], Field(description="tên công cụ")),
            args=(dict[str, Any], Field(default_factory=dict)),
            __base__=BaseModel,
        )


def _invoke_llm(provider: LLMProvider, messages: list[Message],
                registry: ToolRegistry) -> tuple[ToolInvocation | None, str]:
    """Xin tác tử một lượt gọi công cụ. Che đi khác biệt giữa hai chế độ."""
    # 8192 chứ không để mặc định 2048: mô hình suy luận (deepseek-flash...) tính
    # cả phần "nghĩ" vào max_tokens. Kết luận an ninh dài + phần nghĩ từng chạm
    # trần (kể cả 4096, khi phải tra log Windows), và lượt gọi trả về rỗng.
    if getattr(provider, "tool_mode", ToolMode.JSON_EMULATED) is ToolMode.NATIVE_TOOLS:
        res = provider.call_with_tools(messages, registry.specs(), max_tokens=8192)
        return res.invocation, res.text

    # Chế độ giả lập: dùng lại chính structured(). Model nhỏ không cần biết cơ
    # chế gọi công cụ của nhà cung cấp là gì — nó chỉ điền một JSON. Đúng lập
    # luận đã dùng cho phiếu truy vấn, áp lại một tầng cao hơn.
    schema = _EmulatedChoice.build(registry.names())
    res = provider.structured(messages, schema, max_tokens=8192, max_attempts=2)
    choice = res.parsed
    return ToolInvocation(name=choice.tool, args=choice.args or {}), res.text


def run_agent_loop(provider: LLMProvider, registry: ToolRegistry,
                   messages: list[Message], ctx: ToolContext, *,
                   max_tool_calls: int = 5) -> LoopOutcome:
    registry.assert_read_only()

    convo = list(messages)
    if getattr(provider, "tool_mode", None) is ToolMode.JSON_EMULATED:
        convo = convo + [user(EMULATED_INSTRUCTIONS.format(
            tools=registry.render_for_prompt()))]

    calls: list[ToolCallLog] = []
    llm_calls = 0
    terminal = registry.terminal_names()
    nudged = False

    for turn in range(1, max_tool_calls + 1):
        try:
            inv, raw_text = _invoke_llm(provider, convo, registry)
            llm_calls += 1
        except Exception as e:  # noqa: BLE001
            return LoopOutcome(status="failed", text=str(e)[:300],
                               calls=calls, messages=convo, llm_calls=llm_calls)

        if inv is None:
            log.info("investigation.agent_text turn=%d chars=%d nudged=%s",
                     turn, len(raw_text), nudged)
            # ĐÃ VẤP: sau vài lượt tra cứu, DeepSeek hay "kết luận bằng lời"
            # thay vì gọi submit_assessment — cả lượt phân tích bị vứt đi dù
            # nội dung đã có. Nhắc MỘT lần, kèm chính câu chữ nó vừa viết.
            if not nudged:
                nudged = True
                convo += [assistant(raw_text[:2000] or "(trống)"),
                          user("Bạn phải trả lời bằng cách GỌI CÔNG CỤ, không "
                               "viết chữ tự do. Nếu đã đủ thông tin, gọi ngay "
                               f"một công cụ kết thúc: {sorted(terminal)}, "
                               "đưa nội dung vừa viết vào tham số của nó.")]
                continue
            return LoopOutcome(status="text", text=raw_text, calls=calls,
                               messages=convo, llm_calls=llm_calls)

        tool = registry.get(inv.name)
        if tool is None:
            log.warning("investigation.tool_unknown name=%s turn=%d", inv.name,
                        turn)
            convo += [assistant(raw_text[:500]),
                      user(f"Không có công cụ '{inv.name}'. "
                           f"Các công cụ hợp lệ: {registry.names()}")]
            continue

        args, err = validate_args(tool, inv.args)
        if args is None:
            # Lỗi tham số = lượt sửa, không phải ngoại lệ thoát ra.
            calls.append(ToolCallLog(turn, inv.name, inv.args, False, 0,
                                     "BAD_ARGS"))
            log.warning("investigation.tool_invalid name=%s turn=%d err=%s",
                        inv.name, turn, (err or "")[:300].replace("\n", " "))
            convo += [assistant(raw_text[:500]), user(err)]
            continue

        if tool.spec.terminal:
            calls.append(ToolCallLog(turn, inv.name, inv.args, True, 0))
            log.info("investigation.tool_terminal name=%s turn=%d", inv.name,
                     turn)
            return LoopOutcome(
                status="submitted" if inv.name != "ask_clarification" else "clarify",
                tool_name=inv.name, args=args, calls=calls,
                messages=convo, llm_calls=llm_calls)

        res, ms = timed_run(tool, args, ctx)
        calls.append(ToolCallLog(turn, inv.name, inv.args, res.ok, ms,
                                 res.error_code))
        log.info("investigation.tool name=%s turn=%d ok=%s duration_ms=%d "
                 "error=%s", inv.name, turn, res.ok, ms, res.error_code or "-")
        convo += [assistant(raw_text[:500]),
                  user(f"Kết quả của {inv.name}:\n{res.content}")]

    # Cạn ngân sách. Ép một lượt cuối để lấy kết quả từ thông tin đang có, thay
    # vì bỏ cuộc im lặng.
    convo += [user(
        f"Đã dùng hết {max_tool_calls} lượt tìm hiểu. Hãy gọi ngay một trong "
        f"các công cụ kết thúc: {sorted(terminal)}. Nếu vẫn chưa đủ thông tin "
        f"thì dùng ask_clarification.")]
    try:
        inv, raw_text = _invoke_llm(provider, convo, registry)
        llm_calls += 1
    except Exception as e:  # noqa: BLE001
        return LoopOutcome(status="budget", text=str(e)[:300], calls=calls,
                           messages=convo, llm_calls=llm_calls)

    if inv is not None and inv.name in terminal:
        tool = registry.get(inv.name)
        args, err = validate_args(tool, inv.args)
        if args is not None:
            calls.append(ToolCallLog(max_tool_calls + 1, inv.name, inv.args,
                                     True, 0))
            return LoopOutcome(
                status="submitted" if inv.name != "ask_clarification" else "clarify",
                tool_name=inv.name, args=args, calls=calls,
                messages=convo, llm_calls=llm_calls)

    return LoopOutcome(status="budget",
                       text=f"không kết thúc được sau {max_tool_calls} lượt",
                       calls=calls, messages=convo, llm_calls=llm_calls)
