"""Trạng thái một lượt điều tra (mục 6.2 của kế hoạch).

Toàn bộ chuyển thành JSON được, nên lưu vào PostgreSQL và khôi phục lại được.
Đó là điều kiện để chốt chờ người duyệt sống qua việc khởi động lại server —
đúng thứ mà checkpointer của LangGraph làm, chỉ khác là ta sở hữu nó.
"""

from __future__ import annotations

import datetime as dt
import uuid
from enum import Enum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.llm.usage import TokenUsage


class RunStatus(str, Enum):
    PLANNING = "planning"
    AWAITING_APPROVAL = "awaiting_approval"
    EXECUTING = "executing"
    ANALYZING = "analyzing"
    DONE = "done"
    FAILED = "failed"
    REJECTED = "rejected"
    NEEDS_CLARIFICATION = "needs_clarification"


# Trạng thái mà vòng chạy DỪNG lại ở đó.
TERMINAL = {RunStatus.DONE, RunStatus.FAILED, RunStatus.REJECTED,
            RunStatus.NEEDS_CLARIFICATION, RunStatus.AWAITING_APPROVAL}


class StepLog(BaseModel):
    model_config = ConfigDict(extra="forbid")

    seq: int
    node: str
    ok: bool
    duration_ms: int = 0
    detail: str = ""


class ToolCallEntry(BaseModel):
    model_config = ConfigDict(extra="forbid")

    seq: int
    agent: str                       # data | security
    tool_name: str
    args: dict[str, Any] = Field(default_factory=dict)
    ok: bool = True
    duration_ms: int = 0
    error_code: str = ""


class RunState(BaseModel):
    """Trạng thái đầy đủ của một lượt hỏi."""

    model_config = ConfigDict(extra="forbid")

    run_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    session_id: str
    tenant_id: str
    user_id: int | None = None

    # Chat đa lượt
    turn_index: int = 1
    parent_run_id: str | None = None
    # Dataset được chuyên viên chọn cho chính lượt này; [] nghĩa là tất cả.
    source_systems: list[str] = Field(default_factory=list)

    prompt: str
    language: str = "vi"
    status: RunStatus = RunStatus.PLANNING
    next: str | None = "plan"

    # Data Agent
    ir: dict[str, Any] | None = None
    sql: str = ""
    guardrail: dict[str, Any] | None = None
    plan_attempts: int = 0
    clarification_question: str = ""
    clarification_suggestions: list[str] = Field(default_factory=list)

    # Chốt người duyệt
    approved_by: int | None = None
    approved_at: dt.datetime | None = None
    edited_sql: str = ""
    reject_reason: str = ""

    # Kết quả — CHỈ số liệu tổng hợp
    result: dict[str, Any] | None = None
    chart: dict[str, Any] | None = None
    assessment: dict[str, Any] | None = None
    evidence_verification: dict[str, Any] | None = None
    # Lời diễn giải cho người không chuyên: answer, key_points, follow_ups,
    # unverified_numbers. Do bước `narrate` sinh; có thể None nếu bước đó hỏng.
    answer: dict[str, Any] | None = None

    # Ngữ cảnh mang theo từ các lượt trước (mục 8B.2)
    context_used: dict[str, Any] | None = None

    # Vận hành
    llm_provider: str = ""
    llm_model: str = ""
    llm_calls: int = 0
    token_usage: TokenUsage | None = Field(default_factory=TokenUsage)
    error: str = ""
    steps: list[StepLog] = Field(default_factory=list)
    tool_calls: list[ToolCallEntry] = Field(default_factory=list)
    created_at: dt.datetime = Field(
        default_factory=lambda: dt.datetime.now(dt.timezone.utc))
    updated_at: dt.datetime = Field(
        default_factory=lambda: dt.datetime.now(dt.timezone.utc))

    # ── tiện ích ────────────────────────────────────────────────────
    def log(self, node: str, ok: bool, ms: int, detail: str = "") -> None:
        self.steps.append(StepLog(seq=len(self.steps) + 1, node=node, ok=ok,
                                  duration_ms=ms, detail=detail[:300]))
        self.updated_at = dt.datetime.now(dt.timezone.utc)

    def fail(self, msg: str) -> None:
        self.status = RunStatus.FAILED
        self.error = msg[:1000]
        self.next = None

    @property
    def is_terminal(self) -> bool:
        return self.status in TERMINAL

    def public(self) -> dict[str, Any]:
        """Hình dạng trả về qua API.

        Cố tình KHÔNG có trường nào chứa dòng log thô: `result` đã qua bộ kiểm
        duyệt lớp 3, `assessment` chỉ chứa số đã kiểm chứng.
        """
        return {
            "run_id": self.run_id,
            "session_id": self.session_id,
            "turn_index": self.turn_index,
            "parent_run_id": self.parent_run_id,
            "source_systems": self.source_systems,
            "status": self.status.value,
            "prompt": self.prompt,
            "plan": {"ir": self.ir} if self.ir else None,
            "sql": self.edited_sql or self.sql,
            "guardrail": self.guardrail,
            # Ai duyệt, lúc nào, và nếu từ chối thì vì sao. Giao diện hiện cả
            # ba; thiếu chúng thì một lượt bị từ chối trông y hệt một lượt
            # chưa chạy.
            "approved_by": self.approved_by,
            "approved_at": (self.approved_at.isoformat()
                            if self.approved_at else None),
            "reject_reason": self.reject_reason,
            "result": self.result,
            "chart": self.chart,
            "assessment": self.assessment,
            "evidence_verification": self.evidence_verification,
            "answer": self.answer,
            "context_used": self.context_used,
            "clarification": (
                {"question": self.clarification_question,
                 "suggestions": self.clarification_suggestions}
                if self.status is RunStatus.NEEDS_CLARIFICATION else None),
            "error": self.error,
            "steps": [s.model_dump() for s in self.steps],
            "tool_calls": [t.model_dump() for t in self.tool_calls],
            "llm": {"provider": self.llm_provider, "model": self.llm_model,
                    "calls": self.llm_calls,
                    "usage": self.token_usage.public() if self.token_usage else None},
            "created_at": self.created_at.isoformat(),
            "updated_at": self.updated_at.isoformat(),
        }
