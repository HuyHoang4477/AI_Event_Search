"""Lớp trừu tượng nhà cung cấp LLM (mục 6 của kế hoạch).

Ba phương thức, hết:

    complete()          sinh văn bản tự do
    structured()        ép sinh JSON đúng một mẫu pydantic
    call_with_tools()   gọi công cụ

Vì sao TỰ VIẾT thay vì dùng LangChain — bốn lý do, đều bảo vệ được khi phản biện:

  1. Tuyên bố của đề tài là "thay được bất kỳ LLM nào". Nếu lớp trừu tượng CHÍNH
     LÀ LangChain thì đóng góp là "chúng tôi import LangChain". Nếu nó là ~200
     dòng của mình thì lớp trừu tượng chính là đóng góp, và vẽ được lên bảng.
  2. `with_structured_output()` của LangChain âm thầm đổi chiến lược theo nhà
     cung cấp (json_schema / function-calling / json_mode) và nuốt luôn chế độ
     lỗi. Toàn bộ câu chuyện an toàn phụ thuộc vào việc biết CHÍNH XÁC JSON
     được ép ra bằng cách nào — nên chế độ phải tường minh.
  3. Bốn package API thay đổi nhanh; một bản cập nhật gãy là mất một ngày.
  4. Chỉ cần 2 thư viện: `openai` phủ OpenAI, Ollama, vLLM, Groq VÀ Gemini
     (Google có endpoint tương thích OpenAI); `anthropic` phủ Claude.

Điểm thiết kế then chốt: `structured()` nằm TRÊN giao diện chung, nghĩa là NHÀ
CUNG CẤP tự chọn cách ép JSON. Code của Data Agent không có một dòng nào phụ
thuộc vào nhà cung cấp cụ thể.
"""

from __future__ import annotations

import json
import logging
import time
from enum import Enum
from typing import Any, Protocol, TypeVar, runtime_checkable

from pydantic import BaseModel, ConfigDict, ValidationError

T = TypeVar("T", bound=BaseModel)
log = logging.getLogger("aes.llm")


class StructuredMode(str, Enum):
    """Cách nhà cung cấp bị ép sinh JSON đúng mẫu.

    Ghi lại trên MỌI kết quả, để phần đánh giá báo cáo được độ tin cậy theo
    từng chế độ. Hàng "Ollama Qwen2.5-3B + PROMPT_AND_REPAIR" trong bảng đó là
    một kết quả nghiên cứu thật, không phải thông tin phụ.
    """

    NATIVE_JSON_SCHEMA = "native_json_schema"  # OpenAI response_format, strict
    TOOL_CALL = "tool_call"                    # Anthropic, ép gọi một công cụ
    JSON_MODE = "json_mode"                    # chỉ JSON, mẫu đặt trong prompt
    PROMPT_AND_REPAIR = "prompt_and_repair"    # không ràng buộc; parse rồi sửa


class ToolMode(str, Enum):
    NATIVE_TOOLS = "native_tools"
    JSON_EMULATED = "json_emulated"   # model nhỏ: dùng lại structured()


class Message(BaseModel):
    model_config = ConfigDict(extra="forbid")

    role: str          # system | user | assistant
    content: str


def system(text: str) -> Message:
    return Message(role="system", content=text)


def user(text: str) -> Message:
    return Message(role="user", content=text)


def assistant(text: str) -> Message:
    return Message(role="assistant", content=text)


class LLMResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    text: str
    model: str
    provider: str
    structured_mode: StructuredMode | None = None
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    latency_ms: int = 0
    attempts: int = 1


class StructuredResult(LLMResult):
    model_config = ConfigDict(extra="forbid")

    parsed: Any = None          # thể hiện của mẫu pydantic đã yêu cầu
    raw_json: dict[str, Any] = {}
    repair_log: list[str] = []  # các lỗi đã gửi lại cho model sửa


class ToolInvocation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str
    args: dict[str, Any]
    call_id: str = ""


class ToolCallResult(LLMResult):
    model_config = ConfigDict(extra="forbid")

    invocation: ToolInvocation | None = None   # None = model trả lời thẳng


class ToolSpec(BaseModel):
    """Định nghĩa một công cụ, render được sang định dạng của mọi nhà cung cấp."""

    model_config = ConfigDict(extra="forbid")

    name: str
    description: str
    args_schema: type[BaseModel]
    returns_aggregate: bool = True
    terminal: bool = False


# ── Lỗi ───────────────────────────────────────────────────────────────
class LLMError(RuntimeError):
    pass


class LLMUnavailable(LLMError):
    """Không gọi được nhà cung cấp. Frontend bắt mã này để chuyển sang chế độ
    thủ công — đúng kịch bản Demo 3 trong đề cương."""


class LLMStructuredError(LLMError):
    def __init__(self, msg: str, raw: str, attempts: int,
                 repair_log: list[str] | None = None):
        super().__init__(msg)
        self.raw = raw
        self.attempts = attempts
        self.repair_log = repair_log or []


# ── Giao diện chung ───────────────────────────────────────────────────
@runtime_checkable
class LLMProvider(Protocol):
    name: str
    model: str
    supported_modes: tuple[StructuredMode, ...]   # tốt nhất trước
    tool_mode: ToolMode

    def complete(self, messages: list[Message], *, temperature: float = 0.0,
                 max_tokens: int = 2048) -> LLMResult: ...

    def structured(self, messages: list[Message], schema: type[T], *,
                   temperature: float = 0.0, max_tokens: int = 2048,
                   max_attempts: int = 3) -> StructuredResult: ...

    def call_with_tools(self, messages: list[Message], tools: list[ToolSpec], *,
                        temperature: float = 0.0,
                        max_tokens: int = 2048) -> ToolCallResult: ...


# ── Bóc JSON khỏi văn bản ─────────────────────────────────────────────
def extract_json_object(text: str) -> dict[str, Any] | None:
    """Lấy object JSON đầu tiên trong văn bản.

    Model nhỏ hay bọc JSON trong ```json ... ``` hoặc thêm lời dẫn kiểu "Đây là
    truy vấn của bạn:". Đếm ngoặc thay vì dùng regex, để chuỗi có chứa ngoặc
    không làm lệch.
    """
    if not text:
        return None

    t = text.strip()
    if t.startswith("```"):
        t = t.split("```")[1] if "```" in t[3:] else t[3:]
        if t.lstrip().lower().startswith("json"):
            t = t.lstrip()[4:]
        t = t.strip()

    try:
        obj = json.loads(t)
        return obj if isinstance(obj, dict) else None
    except (json.JSONDecodeError, ValueError):
        pass

    start = t.find("{")
    if start < 0:
        return None
    depth, in_str, esc = 0, False, False
    for i in range(start, len(t)):
        ch = t[i]
        if in_str:
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == '"':
                in_str = False
            continue
        if ch == '"':
            in_str = True
        elif ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                try:
                    obj = json.loads(t[start:i + 1])
                    return obj if isinstance(obj, dict) else None
                except (json.JSONDecodeError, ValueError):
                    return None
    return None


def format_validation_errors(exc: ValidationError, limit: int = 6) -> str:
    """Rút gọn lỗi pydantic thành thông báo sửa.

    Giữ đường dẫn trường và lý do, bỏ mô tả kiểu dài dòng — prompt sửa càng
    ngắn và đúng trọng tâm thì mô hình nhỏ càng dễ sửa đúng.
    """
    lines = []
    for e in exc.errors()[:limit]:
        loc = ".".join(str(x) for x in e["loc"]) or "(gốc)"
        lines.append(f"  - {loc}: {e['msg']}")
    return "\n".join(lines)


REPAIR_TEMPLATE = """Kết quả vừa rồi không hợp lệ:
{errors}

Hãy sửa và trả về LẠI TOÀN BỘ object JSON, không kèm giải thích, không bọc
trong khối mã."""


class BaseProvider:
    """Vòng lặp sửa lỗi dùng chung. Mỗi nhà cung cấp chỉ cài `_structured_once`.

    Đây là chỗ mà lớp trừu tượng trả công: thêm một nhà cung cấp mới chỉ cần
    viết một phương thức, không phải viết lại logic thử-lại.
    """

    name: str = "base"
    model: str = ""
    supported_modes: tuple[StructuredMode, ...] = (StructuredMode.PROMPT_AND_REPAIR,)
    tool_mode: ToolMode = ToolMode.JSON_EMULATED

    def _structured_once(self, messages: list[Message], schema: type[T],
                         mode: StructuredMode, temperature: float,
                         max_tokens: int) -> LLMResult:
        raise NotImplementedError

    def structured(self, messages: list[Message], schema: type[T], *,
                   temperature: float = 0.0, max_tokens: int = 2048,
                   max_attempts: int = 3) -> StructuredResult:
        mode = self.supported_modes[0]
        convo = list(messages)
        repair_log: list[str] = []
        res: LLMResult | None = None
        t0 = time.perf_counter()
        log.info("llm.structured.start provider=%s model=%s schema=%s "
                 "mode=%s messages=%d input_chars=%d max_attempts=%d",
                 self.name, self.model, schema.__name__, mode.value,
                 len(convo), sum(len(m.content) for m in convo), max_attempts)

        for attempt in range(1, max_attempts + 1):
            log.debug("llm.structured.attempt provider=%s model=%s attempt=%d",
                      self.name, self.model, attempt)
            res = self._structured_once(convo, schema, mode, temperature,
                                        max_tokens)
            data = extract_json_object(res.text)

            if data is None:
                err = "Đầu ra không phải một object JSON hợp lệ."
            else:
                try:
                    parsed = schema.model_validate(data)
                    return StructuredResult(
                        **res.model_dump(),
                        parsed=parsed, raw_json=data,
                        repair_log=repair_log,
                    ).model_copy(update={
                        "attempts": attempt,
                        "latency_ms": int((time.perf_counter() - t0) * 1000),
                    })
                except ValidationError as e:
                    err = format_validation_errors(e)

            log.warning("llm.structured.invalid provider=%s model=%s attempt=%d "
                        "reason=%s response_chars=%d", self.name, self.model,
                        attempt, err, len(res.text))
            repair_log.append(err)
            if attempt < max_attempts:
                convo = convo + [
                    assistant(res.text[:2000]),
                    user(REPAIR_TEMPLATE.format(errors=err)),
                ]

        log.error("llm.structured.failed provider=%s model=%s attempts=%d "
                  "latency_ms=%d", self.name, self.model, max_attempts,
                  int((time.perf_counter() - t0) * 1000))
        raise LLMStructuredError(
            f"không sinh được JSON hợp lệ sau {max_attempts} lần thử",
            raw=res.text if res else "", attempts=max_attempts,
            repair_log=repair_log)
