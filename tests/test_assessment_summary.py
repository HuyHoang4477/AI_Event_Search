"""Kết luận có câu trả lời ngắn cho người hỏi; công cụ khớp tên máy không phân biệt hoa/thường."""
from app.agents.assessment import SecurityAssessment
from app.tools.security_tools import _norm_entity

BASE = {"technique_id": "none", "technique_name": "", "tactic": "", "confidence": "low",
        "severity": "informational", "reasoning": "chi tiết"}


def test_summary_va_key_points_la_tuy_chon_de_ket_luan_cu_van_doc_duoc():
    a = SecurityAssessment.model_validate(BASE)
    assert a.summary == "" and a.key_points == []


def test_summary_va_key_points_duoc_luu():
    a = SecurityAssessment.model_validate({**BASE, "summary": "Không có gì bất thường.",
                                           "key_points": ["28 lần đăng nhập: 22 thành công."]})
    assert a.model_dump()["summary"] == "Không có gì bất thường." and len(a.key_points) == 1


def test_ten_may_va_tai_khoan_doi_ve_chu_thuong_ip_giu_nguyen():
    assert _norm_entity("host_name", " DESKTOP-6EJQ37V ") == "desktop-6ejq37v"
    assert _norm_entity("user_name", "Admin") == "admin"
    assert _norm_entity("source_ip", "10.0.0.1") == "10.0.0.1"
