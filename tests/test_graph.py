"""Điều phối đa tác tử và ngữ cảnh chat đa lượt (mục 8 và 8B của kế hoạch).

    uv run pytest tests/test_graph.py -v

Trọng tâm không phải "luồng chạy được" mà là **luồng dừng đúng chỗ**: chốt chờ
người duyệt phải chặn thật, SQL sửa tay phải đi qua bộ kiểm duyệt, và ngữ cảnh
mang theo giữa các lượt phải có trần cứng.
"""

from __future__ import annotations

import json

import pytest

from app.agents import context as ctxmod
from app.agents.graph import GraphContext, approve, reject, run_graph
from app.agents.state import RunState, RunStatus
from app.config import Settings
from app.llm.fake import FakeProvider, json_response
from app.query.catalog import get_catalog

PORT = 18456
CAT = get_catalog()
CFG = Settings()


def _ch_available() -> bool:
    try:
        from app.query.executor import data_max_timestamp
        data_max_timestamp("acme", port=PORT)
        return True
    except Exception:  # noqa: BLE001
        return False


needs_ch = pytest.mark.skipif(not _ch_available(),
                              reason="cần ClickHouse ở cổng 18456")

IR = {
    "intent": "topn", "table": "v_auth_1m",
    "metrics": [{"agg": "sum", "field": "failures", "alias": "hong"},
                {"agg": "sum", "field": "successes", "alias": "duoc"}],
    "dimensions": ["source_ip", "host_name"],
    "time_range": {"kind": "relative", "last": "24h"},
    "having": [{"metric_alias": "hong", "op": "gte", "value": 20}],
    "order_by": {"key": "hong", "direction": "desc"}, "limit": 10,
    "chart": {"type": "bar", "x": "source_ip", "y": ["hong"]},
    "explanation": "Đếm lần đăng nhập hỏng theo IP nguồn",
}

ASSESSMENT = {
    "technique_id": "T1078", "technique_name": "Valid Accounts",
    "tactic": "Initial Access", "confidence": "high", "severity": "critical",
    "affected_entities": ["203.0.113.45", "jhall"],
    "evidence": [{"signal": "hong", "observed_value": 87, "threshold": 20,
                  "entity": "203.0.113.45", "source_probe": "T1110"}],
    "reasoning": "87 lần hỏng rồi 1 lần thành công trên cùng IP.",
    "recommended_actions": [{"action": "Khoá tài khoản jhall",
                             "mitre_mitigation_id": "M1027",
                             "priority": "immediate"}],
}


def _call(tool: str, **args) -> str:
    return json.dumps({"tool": tool, "args": args})


def _state(prompt: str = "IP nào đăng nhập hỏng nhiều nhất?",
           **kw) -> RunState:
    return RunState(session_id="11111111-1111-1111-1111-111111111111",
                    tenant_id="acme", user_id=1, prompt=prompt, **kw)


def _ctx(provider, **kw) -> GraphContext:
    from app.query.executor import data_max_timestamp
    return GraphContext(provider=provider, security_provider=provider,
                        catalog=CAT, cfg=CFG, ch_port=PORT,
                        now=data_max_timestamp("acme", port=PORT), **kw)


def _plan_script() -> list[str]:
    return [_call("submit_query", ir=IR)]


# ══════════════════════════════════════════════════════════════════════
# Chốt chờ người duyệt
# ══════════════════════════════════════════════════════════════════════

@needs_ch
def test_dung_lai_o_chot_cho_nguoi_duyet():
    """Vòng chạy KHÔNG được tự đi qua chốt duyệt.

    Đây là điều mà cả luận điểm 'human-in-the-loop' dựa vào: nếu lớp điều phối
    có thể tự quyết chạy tiếp thì câu 'chuyên viên luôn duyệt trước khi chạy'
    không bảo vệ được.
    """
    p = FakeProvider(_plan_script())
    s = run_graph(_state(), _ctx(p))

    assert s.status is RunStatus.AWAITING_APPROVAL
    assert s.result is None, "chưa duyệt mà đã chạy truy vấn"
    assert s.sql, "phải có SQL sẵn cho chuyên viên xem"
    assert [st.node for st in s.steps] == ["plan", "await_approval"]


@needs_ch
def test_duyet_xong_thi_chay_het_luong():
    """ĐÃ VẤP: `awaiting_approval` nằm trong TERMINAL, mà `run_graph` kiểm
    `is_terminal` sau mỗi bước còn `node_revalidate_edit` không đổi trạng
    thái. Nên duyệt xong vòng chạy làm đúng một bước rồi thoát — lượt chạy nằm
    im, KHÔNG có lỗi nào. `approve()` phải rời trạng thái đó trước."""
    p = FakeProvider(_plan_script() + [
        json.dumps({"answer": "Bảng cho biết số lần đăng nhập theo địa chỉ IP."}),
        _call("submit_assessment", assessment=ASSESSMENT),
    ])
    g = _ctx(p)
    s = approve(run_graph(_state(), g), g, approved_by=1)

    assert s.status is RunStatus.DONE, s.error
    assert [st.node for st in s.steps] == [
        "plan", "await_approval", "revalidate_edit", "execute", "chart",
        "narrate", "security"]
    assert s.result and s.result["aggregate_only_verified"] is True
    assert s.assessment["technique_id"] == "T1078"


@needs_ch
def test_tu_choi_thi_khong_chay_gi_ca():
    p = FakeProvider(_plan_script())
    g = _ctx(p)
    s = reject(run_graph(_state(), g), g, reason="khoảng thời gian sai")

    assert s.status is RunStatus.REJECTED
    assert s.result is None
    assert s.reject_reason == "khoảng thời gian sai"


@needs_ch
def test_khong_duyet_duoc_luot_da_xong():
    """Chống duyệt lại hai lần (frontend bấm đúp, hoặc gửi lại yêu cầu)."""
    p = FakeProvider(_plan_script() + [
        json.dumps({"answer": "Bảng cho biết số lần đăng nhập theo địa chỉ IP."}),
        _call("submit_assessment", assessment=ASSESSMENT),
    ])
    g = _ctx(p)
    s = approve(run_graph(_state(), g), g, approved_by=1)

    with pytest.raises(ValueError, match="không phải đang chờ duyệt"):
        approve(s, g, approved_by=1)
    with pytest.raises(ValueError):
        reject(s, g)


# ══════════════════════════════════════════════════════════════════════
# SQL sửa tay — đầu vào THẬT SỰ không tin cậy (mục 4.7)
# ══════════════════════════════════════════════════════════════════════

@needs_ch
def test_sql_sua_tay_van_phai_qua_bo_kiem_duyet():
    """Đây là lý do tồn tại của bộ kiểm duyệt lớp 2.

    Không có đường sửa SQL thì nó chỉ đang kiểm câu do chính bộ dịch tin cậy
    vừa sinh ra — và hội đồng sẽ gọi đúng tên là thừa.
    """
    p = FakeProvider(_plan_script())
    g = _ctx(p)
    s = approve(run_graph(_state(), g), g, approved_by=1,
                edited_sql="SELECT * FROM soc.soc_unified_events LIMIT 100")

    assert s.status is RunStatus.FAILED
    assert s.result is None, "câu trả dòng thô KHÔNG được phép chạy"
    assert s.guardrail["passed"] is False
    assert s.guardrail["violations"]


@needs_ch
def test_sql_sua_tay_hop_le_thi_chay_duoc():
    """Đối chứng: không phải cấm sạch mọi câu sửa tay."""
    p = FakeProvider(_plan_script() + [
        json.dumps({"answer": "Bảng cho biết số lần đăng nhập theo địa chỉ IP."}),
        _call("submit_assessment", assessment=ASSESSMENT),
    ])
    g = _ctx(p)
    s0 = run_graph(_state(), g)
    edited = s0.sql.replace("LIMIT 10", "LIMIT 5")
    assert edited != s0.sql
    s = approve(s0, g, approved_by=1, edited_sql=edited)

    assert s.status is RunStatus.DONE, s.error
    assert s.guardrail["passed"] is True
    assert "LIMIT 5" in (s.edited_sql or "")


# ══════════════════════════════════════════════════════════════════════
# Vẽ biểu đồ và Security Agent
# ══════════════════════════════════════════════════════════════════════

@needs_ch
def test_ve_bieu_do_khong_goi_llm():
    """Không có AI trong đường vẽ nghĩa là không có biểu đồ bịa."""
    p = FakeProvider(_plan_script() + [
        json.dumps({"answer": "Bảng cho biết số lần đăng nhập theo địa chỉ IP."}),
        _call("submit_assessment", assessment=ASSESSMENT),
    ])
    g = _ctx(p)
    s = approve(run_graph(_state(), g), g, approved_by=1)

    assert p.call_count == 3, "mỗi bước lập phiếu, diễn giải và phân tích gọi AI một lần"
    assert s.chart["xKey"] == "source_ip"
    assert s.chart["yKeys"] == ["hong"]
    # Mọi khoá trong dữ liệu biểu đồ đều là cột CÓ THẬT trong kết quả.
    for point in s.chart["data"]:
        assert set(point) <= set(s.result["columns"])


@needs_ch
def test_security_agent_hong_khong_lam_hong_ca_luot():
    """Chuyên viên đã có số liệu và biểu đồ; phân tích là giá trị cộng thêm."""
    # Kịch bản hết câu trả lời ngay trước lượt của Security Agent.
    p = FakeProvider(_plan_script() + [
        json.dumps({"answer": "Bảng cho biết số lần đăng nhập theo địa chỉ IP."}),
    ])
    g = _ctx(p)
    s = approve(run_graph(_state(), g), g, approved_by=1)

    assert s.status is RunStatus.DONE, "lượt vẫn phải xong"
    assert s.result is not None, "số liệu vẫn phải còn"
    assert s.assessment is None
    assert any(st.node == "security" and not st.ok for st in s.steps)


# ══════════════════════════════════════════════════════════════════════
# Ngữ cảnh chat đa lượt (mục 8B) — chỗ dễ rò rỉ nhất
# ══════════════════════════════════════════════════════════════════════

def _fake_done_turn(i: int) -> RunState:
    s = _state(prompt=f"câu hỏi lượt {i} " + "x" * 200, turn_index=i)
    s.status = RunStatus.DONE
    s.ir = dict(IR)
    s.result = {
        "columns": ["source_ip", "host_name", "hong"],
        "rows": [[f"203.0.113.{i}", "mail", 87],
                 [f"198.51.100.{i}", "web", 24],
                 [f"192.0.2.{i}", "db", 12],
                 [f"10.0.0.{i}", "app", 9]],   # dòng thứ 4 phải bị cắt
        "row_count": 4, "aggregate_only_verified": True,
    }
    s.assessment = {"technique_id": "T1110", "confidence": "high",
                    "affected_entities": [f"203.0.113.{i}"]}
    return s


def test_ngu_canh_khong_phinh_qua_tran_sau_10_luot():
    """Không có trần thì đa lượt biến thành một ĐƯỜNG RÒ RỈ CHẬM: cứ mỗi lượt
    thêm một ít, sau 30 lượt thì mô hình đã nhìn thấy khá nhiều."""
    ctx: dict = {}
    for i in range(1, 11):
        ctx = ctxmod.update_context(ctx, _fake_done_turn(i), CFG)

    blob = json.dumps(ctx, ensure_ascii=False, default=str)
    assert len(blob) < CFG.chat_max_context_bytes, \
        f"ngữ cảnh phình tới {len(blob)} byte"
    assert len(ctx["turns"]) <= CFG.chat_max_turns_in_context
    assert all(len(t["top_rows"]) <= CFG.chat_max_rows_per_turn
               for t in ctx["turns"])
    for vals in ctx["entities"].values():
        assert len(vals) <= CFG.chat_max_entities_per_type


def test_ngu_canh_khong_bao_gio_chua_cot_van_ban():
    """`message` và `raw_source` là dòng log thô. Chúng không có đường nào vào
    ngữ cảnh, và test này canh đúng điều đó."""
    ctx: dict = {}
    for i in range(1, 11):
        ctx = ctxmod.update_context(ctx, _fake_done_turn(i), CFG)

    blob = json.dumps(ctx, ensure_ascii=False, default=str)
    assert "raw_source" not in blob
    assert '"message"' not in blob


def test_chi_giu_toi_da_2_dong_moi_luot():
    ctx = ctxmod.update_context({}, _fake_done_turn(1), CFG)
    rows = ctx["turns"][0]["top_rows"]
    assert len(rows) == 2, "các dòng vượt giới hạn phải bị cắt"
    assert ctx["turns"][0]["result_shape"]["row_count"] == 4, \
        "nhưng SỐ LƯỢNG thật vẫn phải nêu"


def test_giu_nguyen_phieu_de_luot_sau_thu_hep():
    """Đây là thứ cho phép 'chỉ xem trên máy mail thôi': lượt sau bắt đầu từ
    phiếu cũ, chỉ thêm một bộ lọc, thay vì dựng lại từ đầu."""
    ctx = ctxmod.update_context({}, _fake_done_turn(1), CFG)
    assert ctx["turns"][0]["ir"]["dimensions"] == ["source_ip", "host_name"]
    assert "Phiếu đã dùng" in ctxmod.render_for_prompt(ctx)


def test_rut_thuc_the_de_phan_giai_ip_do():
    ctx = ctxmod.update_context({}, _fake_done_turn(1), CFG)
    assert "203.0.113.1" in ctx["entities"]["source_ip"]
    assert "mail" in ctx["entities"]["host_name"]

    used = ctxmod.summarize_context_used(ctx, "IP 203.0.113.1 còn làm gì khác?")
    assert used["entities_referenced"] == ["203.0.113.1"], \
        "chuyên viên phải THẤY hệ thống hiểu 'IP đó' là IP nào"
    assert used["based_on_turn"] == 1


def test_khoang_thoi_gian_dinh_theo_phien():
    """Hỏi '24 giờ qua' ở lượt 1 thì lượt 2 nói 'IP đó' vẫn xét cùng khoảng."""
    ctx = ctxmod.update_context({}, _fake_done_turn(1), CFG)
    assert ctx["time_window"] == {"kind": "relative", "last": "24h"}


def test_ket_luan_tich_tu_qua_cac_luot():
    """Nhờ vậy câu chuyện 3 giai đoạn dựng DẦN qua cuộc hội thoại."""
    ctx: dict = {}
    for i in (1, 2, 3):
        ctx = ctxmod.update_context(ctx, _fake_done_turn(i), CFG)
    assert [f["turn"] for f in ctx["findings"]] == [1, 2, 3]
    assert "KẾT LUẬN CÁC LƯỢT TRƯỚC" in ctxmod.render_for_prompt(ctx)


def test_luot_chua_xong_khong_dua_gi_vao_ngu_canh():
    """Lượt đang chờ duyệt chưa có kết quả nên chưa có gì để mang sang."""
    s = _state(turn_index=1)
    s.status = RunStatus.AWAITING_APPROVAL
    s.ir = dict(IR)
    ctx = ctxmod.update_context({}, s, CFG)
    assert ctx["turns"][0]["top_rows"] == []
    assert ctx["turns"][0]["result_shape"] is None


# ══════════════════════════════════════════════════════════════════════
# Ngữ cảnh phải THẬT SỰ tới được mô hình
# ══════════════════════════════════════════════════════════════════════

@needs_ch
def test_ngu_canh_luot_truoc_di_vao_prompt():
    """ĐÃ VẤP — lỗi tệ nhất trong cả dự án vì tính năng TRÔNG NHƯ đang chạy.

    `render_for_prompt()` được viết đầy đủ nhưng KHÔNG AI GỌI. Ngữ cảnh vẫn
    được lưu vào PostgreSQL, vẫn hiện lên giao diện dạng "dựa trên lượt 1 ·
    203.0.113.45" — nhưng chưa hề đi vào prompt. Nên khi người dùng hỏi "IP đó
    còn làm gì khác?", mô hình thật sự không biết "đó" là IP nào, và badge
    trên màn hình đang nói dối.

    Không có lỗi nào được báo. Chỉ phát hiện ra khi có người hỏi lượt thứ hai
    rồi thấy câu trả lời vô nghĩa.
    """
    from app.agents.data_agent import plan

    ctx = ctxmod.update_context({}, _fake_done_turn(1), CFG)
    p = FakeProvider([_call("ask_clarification", question="x")])
    plan("IP đó còn làm gì khác?", p, tenant="acme", now=_ctx(p).now,
         cat=CAT, cfg=CFG, ch_port=PORT,
         extra={"session_context": ctx})

    prompt_da_gui = " ".join(m.content for m in p.calls[0])
    assert "203.0.113.1" in prompt_da_gui, \
        "thực thể của lượt trước KHÔNG tới được mô hình"
    assert "CÁC LƯỢT TRƯỚC" in prompt_da_gui
    assert "Phiếu đã dùng" in prompt_da_gui, \
        "phiếu lượt trước phải có, để lượt này 'thu hẹp' được thay vì dựng lại"


@needs_ch
def test_luot_dau_khong_co_khoi_ngu_canh_thua():
    """Lượt đầu thì không có gì để mang theo — đừng nhét khối rỗng vào prompt."""
    from app.agents.data_agent import plan

    p = FakeProvider([_call("ask_clarification", question="x")])
    plan("câu hỏi đầu tiên", p, tenant="acme", now=_ctx(p).now, cat=CAT,
         cfg=CFG, ch_port=PORT, extra={"session_context": {}})

    prompt_da_gui = " ".join(m.content for m in p.calls[0])
    assert "CÁC LƯỢT TRƯỚC" not in prompt_da_gui
