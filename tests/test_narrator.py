"""Bước narrate: lời diễn giải cho người không chuyên, bám số liệu, không làm hỏng lượt."""
import json

import pytest

from app.agents.graph import GraphContext, node_narrate
from app.agents.narrator import Narration, check_numbers, narrate
from app.agents.state import RunState, RunStatus
from app.llm.fake import FakeProvider
from app.query.results import AggregateResult, PrivacyViolation

RESULT = AggregateResult(
    columns=["event_category", "event_action", "event_count"],
    rows=[["network", "blocked", 12]], row_count=1,
    provenance="compiled_ir", aggregate_only_verified=True)

GOOD = {"answer": "Đây là log tường lửa; trong khoảng này nó đã chặn 12 kết nối.",
        "key_points": ["12 sự kiện, tất cả đều bị chặn."],
        "follow_ups": ["IP nào bị chặn nhiều nhất?"]}


def _state() -> RunState:
    s = RunState(session_id="11111111-1111-1111-1111-111111111111",
                 tenant_id="acme", prompt="bộ log này là gì")
    s.result = {"columns": RESULT.columns, "rows": RESULT.rows, "row_count": 1}
    s.ir = {"explanation": "Đếm sự kiện theo nhóm và hành động."}
    return s


def test_narrate_tra_loi_co_cau_truc_va_goi_y_hoi_tiep():
    p = FakeProvider([json.dumps(GOOD)])
    r = narrate(p, prompt="bộ log này là gì", result=RESULT,
                sources=["firewall_cef"])
    assert r.narration.follow_ups == ["IP nào bị chặn nhiều nhất?"]
    assert r.unverified_numbers == []
    # Mô hình phải được thấy nguồn log và số liệu, không chỉ câu hỏi.
    sent = "\n".join(m.content for m in p.calls[0])
    assert "firewall_cef" in sent and "blocked" in sent


def test_so_bia_bi_bat():
    n = Narration(answer="Có 12 sự kiện, trong đó 47 bị chặn.")
    assert check_numbers(n, "event_count 12") == ["47"]


def test_so_dinh_dang_viet_va_so_mot_chu_so_khong_bi_bat_nham():
    n = Narration(answer="Có 1.609 sự kiện từ 2 máy.")
    assert check_numbers(n, "so luong 1609") == []


def test_pham_vi_nguon_lay_tu_phieu_khi_nguoi_dung_khong_chon():
    from app.agents.graph import _scope
    s = _state()
    s.ir = {"filters": [{"field": "source_system", "op": "eq", "value": "winsec_logon"}]}
    assert _scope(s, GraphContext(provider=None)) == ["winsec_logon"]
    assert _scope(s, GraphContext(provider=None, source_systems=["a"])) == ["a"]
    s.ir = {"filters": []}
    assert _scope(s, GraphContext(provider=None)) is None


def test_ket_qua_chua_kiem_chung_khong_vao_prompt():
    bad = RESULT.model_copy(update={"aggregate_only_verified": False})
    with pytest.raises(PrivacyViolation):
        narrate(FakeProvider([json.dumps(GOOD)]), prompt="x", result=bad)


def test_node_narrate_luu_loi_dien_giai_roi_moi_toi_security(monkeypatch):
    """Câu trả lời đi TRƯỚC phân tích an ninh: người hỏi không phải chờ nó."""
    from app.agents import source_profile

    monkeypatch.setattr(source_profile, "build_profile", lambda *a, **kw: source_profile.SourceProfile())
    g = GraphContext(provider=FakeProvider([json.dumps(GOOD)]))
    s = node_narrate(_state(), g)
    assert s.next == "security" and not s.is_terminal
    assert s.answer["answer"].startswith("Đây là log tường lửa")
    assert s.answer["unverified_numbers"] == []
    assert s.public()["answer"] == s.answer


def test_node_narrate_hong_khong_lam_hong_luot(monkeypatch):
    from app.agents import source_profile

    monkeypatch.setattr(source_profile, "build_profile", lambda *a, **kw: source_profile.SourceProfile())
    g = GraphContext(provider=FakeProvider([]))   # hết kịch bản -> lỗi
    s = node_narrate(_state(), g)
    assert s.status is not RunStatus.FAILED and s.next == "security"
    assert s.answer is None and s.result is not None
    assert any(st.node == "narrate" and not st.ok for st in s.steps)
