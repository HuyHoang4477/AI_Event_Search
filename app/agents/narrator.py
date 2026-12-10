"""Narrator — diễn giải số liệu tổng hợp thành lời cho người không chuyên.

Bảng và biểu đồ trả lời "bao nhiêu", nhưng người mới không biết bảng đó NGHĨA
LÀ GÌ. Bước này viết phần còn thiếu: câu trả lời bằng lời, vài ý chính, và các
câu hỏi gợi ý để cuộc điều tra đi tiếp.

Ranh giới bảo mật giữ nguyên: chỉ nhận `AggregateResult` đã kiểm chứng và đi
qua `to_llm_context()` như Security Agent. Không có công cụ, không thấy log thô.

Là phần cộng thêm: lỗi ở đây KHÔNG được làm hỏng lượt (xem `node_narrate`).
"""

from __future__ import annotations

import pathlib
import re
from dataclasses import dataclass, field
from typing import Annotated, Any

from pydantic import BaseModel, ConfigDict, Field

from app.llm.base import LLMProvider, system, user
from app.query.results import AggregateResult, to_llm_context

PROMPTS = pathlib.Path(__file__).resolve().parents[2] / "prompts"


class Narration(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # Trần CỨNG để câu trả lời luôn đọc lướt được. ĐÃ VẤP: trần 1500 ký tự cho
    # ra một đoạn 6 câu kể lại mọi con số — người dùng không đọc. Vượt trần thì
    # vòng sửa của structured() bắt mô hình viết ngắn lại.
    answer: str = Field(max_length=420,
                        description="tối đa 2 câu, dưới 45 từ; câu đầu là kết luận")
    key_points: list[Annotated[str, Field(max_length=160)]] = Field(
        default_factory=list, max_length=4,
        description="2–4 ý, mỗi ý dưới 15 từ, một con số đáng nói nhất")
    follow_ups: list[str] = Field(default_factory=list, max_length=3,
                                  description="câu hỏi tiếp theo người dùng có thể bấm")


@dataclass
class NarrationResult:
    narration: Narration
    unverified_numbers: list[str] = field(default_factory=list)


_NUM = re.compile(r"\d[\d.,]*\d|\d")


def _numbers(text: str) -> set[float]:
    out: set[float] = set()
    for m in _NUM.findall(text):
        t = m
        # "1.609" kiểu Việt = 1609; "1,609" kiểu Anh = 1609; "3.5" = 3.5.
        if re.fullmatch(r"\d{1,3}([.,]\d{3})+", t):
            t = re.sub(r"[.,]", "", t)
        else:
            t = t.replace(",", ".")
        try:
            out.add(float(t))
        except ValueError:
            continue
    return out


def check_numbers(n: Narration, grounding: str) -> list[str]:
    """Con số nào trong lời diễn giải không có trong dữ liệu đã đưa cho mô hình.

    Cùng tinh thần với `verify_evidence` của Security Agent: biến câu hỏi "AI có
    bịa số không?" thành một danh sách kiểm được. Số một chữ số bị bỏ qua vì
    thường là "2 lý do", "3 bước" chứ không phải số liệu.
    """
    known = _numbers(grounding)
    said = " ".join([n.answer, *n.key_points])
    bad = []
    for num in sorted(_numbers(said)):
        if num < 10:
            continue
        if not any(abs(num - k) <= max(1e-6, abs(k) * 1e-4) for k in known):
            bad.append(f"{num:g}")
    return bad


def _grounding_text(prompt: str, explanation: str, result_ctx: str,
                    sources: list[str] | None, window: str,
                    assessment: dict[str, Any] | None,
                    prior_turns: list[dict] | None,
                    profile: str = "") -> str:
    parts = [f"## CÂU HỎI CỦA NGƯỜI DÙNG\n{prompt}"]
    parts.append("## NGUỒN LOG ĐANG XÉT\n"
                 + (", ".join(sorted(sources)) if sources
                    else "tất cả nguồn (người dùng không chọn riêng)"))
    if profile:
        parts.append("## HỒ SƠ NGUỒN LOG (toàn bộ dữ liệu của nguồn, KHÔNG "
                     f"giới hạn theo khoảng thời gian bên dưới)\n{profile}")
    if window:
        parts.append(f"## KHOẢNG THỜI GIAN CỦA TRUY VẤN\n{window}")
    if explanation:
        parts.append(f"## TRUY VẤN ĐÃ CHẠY LÀM GÌ\n{explanation}")
    parts.append(f"## KẾT QUẢ TRUY VẤN (lát cắt theo câu hỏi)\n{result_ctx}")

    if assessment:
        if assessment.get("technique_id") in (None, "none"):
            parts.append("## KẾT LUẬN AN NINH\nKhông thấy dấu hiệu tấn công "
                         "trong khoảng này.")
        else:
            parts.append(
                "## KẾT LUẬN AN NINH\n"
                f"{assessment.get('summary') or assessment.get('technique_name', '')}"
                f" (mức {assessment.get('severity')}, "
                f"tin cậy {assessment.get('confidence')})")

    if prior_turns:
        lines = [f"- Lượt {t.get('turn')}: \"{t.get('prompt', '')[:120]}\""
                 for t in prior_turns[-3:]]
        parts.append("## CÁC CÂU ĐÃ HỎI TRƯỚC ĐÓ (đừng gợi ý lại)\n"
                     + "\n".join(lines))
    return "\n\n".join(parts)


def narrate(provider: LLMProvider, *, prompt: str,
            result: AggregateResult,
            explanation: str = "",
            sources: list[str] | None = None,
            window: str = "",
            assessment: dict[str, Any] | None = None,
            prior_turns: list[dict] | None = None,
            profile: str = "") -> NarrationResult:
    result_ctx = to_llm_context(result)
    body = _grounding_text(prompt, explanation, result_ctx, sources, window,
                           assessment, prior_turns, profile)
    sys_text = (PROMPTS / "narrator.system.md").read_text(encoding="utf-8")

    res = provider.structured([system(sys_text), user(body)], Narration,
                              # Mô hình suy luận (deepseek-flash...) tính cả
                              # phần "nghĩ" vào max_tokens: 1400 từng làm JSON
                              # bị cắt giữa chừng (finish_reason=length).
                              temperature=0.2, max_tokens=4096, max_attempts=2)
    n: Narration = res.parsed
    return NarrationResult(
        narration=n,
        # Đối chiếu với toàn bộ thứ mô hình đã được thấy, trừ chính câu hỏi gợi
        # ý của nó. Số trong câu hỏi người dùng cũng là số hợp lệ.
        unverified_numbers=check_numbers(n, body))
