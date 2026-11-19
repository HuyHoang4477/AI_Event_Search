"""Hình dạng của một kết luận an ninh.

Tách riêng khỏi `security_agent.py` vì **hai bên cùng cần nó**: tác tử dùng nó
làm mẫu trả về, còn công cụ `submit_assessment` dùng nó làm kiểu tham số. Để
chung một chỗ thì thành vòng lặp import.

Việc `submit_assessment` nhận thẳng kiểu này chứ không nhận `dict` là một quyết
định có chủ đích: kết luận sai cấu trúc sẽ bị bắt ngay tại khâu kiểm tham số
công cụ, và trở thành **một lượt sửa** — dùng lại đúng cơ chế đã có cho phiếu
truy vấn. Một vòng lặp sửa lỗi cho cả ba loại sai (tham số công cụ, phiếu truy
vấn, kết luận an ninh), không phải ba cơ chế riêng.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

# Phạm vi đề tài: ba kỹ thuật và các nhánh con, cộng "none".
#
# Dùng Literal chứ không phải str là một hàng rào: tác tử KHÔNG THỂ gán một mã
# kỹ thuật ngoài phạm vi, vì mã đó không nằm trong ngôn ngữ nó được phép nói.
# Cùng lập luận với phiếu truy vấn không có ô `select_fields`.
IN_SCOPE = ("T1046", "T1110", "T1110.001", "T1110.003",
            "T1078", "T1078.002", "T1078.003", "none")


class Evidence(BaseModel):
    model_config = ConfigDict(extra="forbid")

    signal: str = Field(description="tên cột số liệu, ví dụ 'so_lan_hong'")
    observed_value: float = Field(description="giá trị CHÉP NGUYÊN từ bảng")
    threshold: float | None = None
    entity: str = Field(description="IP, máy, hoặc tài khoản liên quan")
    source_probe: str = Field(description="mã kỹ thuật của phép kiểm tra")


class ChainStep(BaseModel):
    model_config = ConfigDict(extra="forbid")

    step: int
    technique: str
    time: str
    detail: str


class RecommendedAction(BaseModel):
    model_config = ConfigDict(extra="forbid")

    action: str
    mitre_mitigation_id: str | None = None
    priority: Literal["immediate", "short_term", "long_term"]


class SecurityAssessment(BaseModel):
    """Kết luận của Security Agent."""

    model_config = ConfigDict(extra="forbid")

    # Câu trả lời cho NGƯỜI HỎI — đọc trước tiên, không cần biết MITRE. Có giá trị
    # mặc định để kết luận cũ (đã lưu) và mô hình quên điền vẫn hiển thị được.
    summary: str = Field(default="", max_length=600,
                         description="1–2 câu trả lời thẳng câu hỏi, lời thường, không mã kỹ thuật")
    key_points: list[str] = Field(default_factory=list, max_length=6,
                                  description="tối đa 5 ý ngắn, mỗi ý một câu")
    technique_id: Literal[IN_SCOPE]
    technique_name: str
    tactic: str
    confidence: Literal["low", "medium", "high"]
    severity: Literal["informational", "low", "medium", "high", "critical"]
    affected_entities: list[str] = Field(default_factory=list, max_length=10)
    evidence: list[Evidence] = Field(default_factory=list, max_length=8)
    attack_chain: list[ChainStep] = Field(default_factory=list, max_length=5)
    reasoning: str = Field(max_length=1500)
    recommended_actions: list[RecommendedAction] = Field(default_factory=list,
                                                         max_length=6)
    false_positive_considerations: str = ""
