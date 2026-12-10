"""Ghi log chi tiết từng lượt input gửi tới LLM để soi chính xác lượng token.

Chỉ bật khi `LLM_LOG_PROMPTS=true` hoặc `APP_ENV=development` (mặc định tắt ở
production). Ghi song song:
  1. Tóm tắt 1 dòng vào logger `aes.llm.prompt` (xem trực tiếp qua `docker compose logs -f backend`).
  2. Toàn bộ input nguyên văn (`messages`, `tools`, `response_format`, số ký tự,
     số token) vào `app/.debug_logs/llm_prompts.jsonl` (gitignored, mount sẵn ra
     host nên mở đọc ngay trong VS Code không cần restart Docker).
"""

from __future__ import annotations

import datetime as dt
import itertools
import json
import logging
import os
from pathlib import Path
from typing import Any

log = logging.getLogger("aes.llm.prompt")
_SEQ = itertools.count(1)
_DEFAULT_LOG_FILE = Path(__file__).resolve().parents[1] / ".debug_logs" / "llm_prompts.jsonl"


def _enabled() -> bool:
    flag = os.getenv("LLM_LOG_PROMPTS", "").strip().lower()
    if flag in {"1", "true", "yes", "on"}:
        return True
    if flag in {"0", "false", "no", "off"}:
        return False
    return os.getenv("APP_ENV", "development").strip().lower() == "development"


def log_llm_turn(
    *,
    provider: str,
    model: str,
    messages: list[dict[str, Any]],
    tools: list[dict[str, Any]] | None = None,
    extra_params: dict[str, Any] | None = None,
    prompt_tokens: int | None = None,
    completion_tokens: int | None = None,
    latency_ms: int = 0,
    error: str | None = None,
) -> None:
    """Ghi log 1 lượt gọi LLM (không bao giờ làm hỏng luồng chính nếu ghi file lỗi)."""
    if not _enabled():
        return

    seq = next(_SEQ)
    by_role: dict[str, int] = {}
    msg_entries: list[dict[str, Any]] = []
    total_msg_chars = 0
    for m in messages:
        role = str(m.get("role", "unknown"))
        content = m.get("content", "")
        content_str = content if isinstance(content, str) else json.dumps(content, ensure_ascii=False, default=str)
        chars = len(content_str)
        total_msg_chars += chars
        by_role[role] = by_role.get(role, 0) + chars
        msg_entries.append({"role": role, "chars": chars, "content": content_str})

    tools_list = tools or []
    tools_chars = len(json.dumps(tools_list, ensure_ascii=False, default=str)) if tools_list else 0
    tool_names = [
        (t.get("function", {}) or {}).get("name") or t.get("name") or "?"
        for t in tools_list
    ]

    role_summary = ", ".join(f"{r}={c}c" for r, c in by_role.items())
    log.info(
        "[LLM TURN #%d] provider=%s model=%s prompt_tokens=%s completion_tokens=%s ms=%d "
        "| msgs=%d (%s; total=%dc) | tools=%d (%dc: %s)%s",
        seq, provider, model, prompt_tokens, completion_tokens, latency_ms,
        len(msg_entries), role_summary, total_msg_chars,
        len(tools_list), tools_chars, ",".join(tool_names) or "none",
        f" | ERROR={error}" if error else "",
    )

    record = {
        "seq": seq,
        "ts_utc": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        "provider": provider,
        "model": model,
        "prompt_tokens": prompt_tokens,
        "completion_tokens": completion_tokens,
        "latency_ms": latency_ms,
        "error": error,
        "summary": {
            "message_count": len(msg_entries),
            "total_message_chars": total_msg_chars,
            "chars_by_role": by_role,
            "tools_count": len(tools_list),
            "tools_chars": tools_chars,
            "tool_names": tool_names,
        },
        "messages": msg_entries,
        "tools": tools_list,
        "extra_params": extra_params or {},
    }

    try:
        log_path = Path(os.getenv("LLM_PROMPT_LOG_FILE") or _DEFAULT_LOG_FILE)
        log_path.parent.mkdir(parents=True, exist_ok=True)
        with log_path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(record, ensure_ascii=False, default=str) + "\n")
    except Exception:  # noqa: BLE001
        log.debug("llm.prompt_log.write_failed", exc_info=True)
