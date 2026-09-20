"""Kiểm bộ công cụ và vòng lặp tác tử (mục 7 của kế hoạch).

    uv run pytest tests/test_tools.py -v

Phần lớn chạy KHÔNG cần ClickHouse. Những phép kiểm cần cơ sở dữ liệu được
đánh dấu `needs_ch` và tự bỏ qua khi không kết nối được.
"""

from __future__ import annotations

import datetime as dt
import json

import pytest

from app.config import Settings
from app.llm.base import ToolMode
from app.llm.fake import FakeProvider
from app.query.catalog import get_catalog, needs_k_anonymity
from app.tools.base import ToolContext, ToolRegistry, validate_args
from app.tools.data_tools import build_data_registry
from app.tools.loop import run_agent_loop

CAT = get_catalog()
NOW = dt.datetime(2026, 3, 7, 12, 33, tzinfo=dt.timezone.utc)
CTX = ToolContext(tenant="acme", catalog=CAT, now=NOW, ch_port=18456)


def ctx() -> ToolContext:
    return ToolContext(tenant="acme", catalog=CAT, now=NOW, ch_port=18456)


# ══════════════════════════════════════════════════════════════════════
# Bất biến của tập công cụ — đây là tuyên bố an toàn, không phải tiện ích
# ══════════════════════════════════════════════════════════════════════

def test_khong_co_cong_cu_chay_sql_tuy_y():
    """Khoảnh khắc ai đó thêm `run_sql` "cho tiện lúc gỡ lỗi", toàn bộ mục 5
    mất giá trị. Đây là thứ canh việc đó."""
    reg = build_data_registry()
    banned = {"run_sql", "execute_sql", "raw_query", "fetch_raw_events",
              "read_file", "write_file", "http_get", "web_search", "shell"}
    assert not (set(reg.names()) & banned)
    reg.assert_read_only()          # không được ném lỗi


def test_registry_phat_hien_cong_cu_bi_cam():
    from app.llm.base import ToolSpec
    from app.tools.base import SimpleTool, ToolResult
    from pydantic import BaseModel

    class Args(BaseModel):
        sql: str

    reg = ToolRegistry([SimpleTool(
        spec=ToolSpec(name="run_sql", description="chạy SQL", args_schema=Args),
        fn=lambda a, c: ToolResult(ok=True, content=""))])
    with pytest.raises(AssertionError, match="bị cấm"):
        reg.assert_read_only()


def test_du_8_cong_cu_va_2_cong_cu_ket_thuc():
    reg = build_data_registry()
    assert len(reg.names()) == 8, reg.names()
    assert reg.terminal_names() == {"submit_query", "ask_clarification"}


def test_so_cong_cu_khong_vuot_tran_cho_model_nho():
    """Trần 6–8 công cụ. Model 3B với 15 công cụ sẽ loạn."""
    assert len(build_data_registry().names()) <= 8


def test_moi_cong_cu_co_mo_ta_va_vi_du():
    """Mô tả viết cho AI đọc, nên phải có ví dụ gọi."""
    for spec in build_data_registry().specs():
        assert len(spec.description) > 40, spec.name
        if not spec.terminal:
            assert "Ví dụ" in spec.description or "ví dụ" in spec.description, \
                spec.name


# ══════════════════════════════════════════════════════════════════════
# Công cụ chạy không cần cơ sở dữ liệu
# ══════════════════════════════════════════════════════════════════════

def test_list_columns_loc_theo_vai_tro():
    reg = build_data_registry()
    t = reg.get("list_columns")
    args, err = validate_args(t, {"table": "soc_unified_events",
                                  "role": "measure"})
    assert args is not None, err
    r = t.run(args, ctx())
    assert r.ok and "measure" in r.content


def test_describe_column_goi_y_cot_gan_dung_khi_go_sai():
    reg = build_data_registry()
    t = reg.get("describe_column")
    args, _ = validate_args(t, {"column": "src_ip"})
    r = t.run(args, ctx())
    assert not r.ok
    assert "source_ip" in r.content


def test_describe_column_canh_bao_cot_van_ban():
    reg = build_data_registry()
    t = reg.get("describe_column")
    args, _ = validate_args(t, {"column": "message"})
    r = t.run(args, ctx())
    assert r.ok and "CHỈ lọc" in r.content


def test_get_distinct_values_tu_choi_cot_van_ban_va_dinh_danh():
    """Công cụ gần nhất với việc lộ dữ liệu, nên có hàng rào riêng."""
    reg = build_data_registry()
    t = reg.get("get_distinct_values")
    for col in ("message", "user_name", "source_ip", "process_command_line"):
        args, _ = validate_args(t, {"column": col})
        r = t.run(args, ctx())
        assert not r.ok, f"{col} phải bị từ chối"
        assert r.error_code == "COLUMN_NOT_ALLOWED"


def test_get_distinct_values_tra_ve_ngay_voi_cot_co_danh_sach_san():
    """Cột đã khai báo enum thì khỏi hỏi cơ sở dữ liệu."""
    reg = build_data_registry()
    t = reg.get("get_distinct_values")
    args, _ = validate_args(t, {"column": "event_outcome"})
    r = t.run(args, ctx())
    assert r.ok and "success" in r.content and "failure" in r.content


def test_tham_so_sai_kieu_tra_thong_bao_sua_chu_khong_nem_loi():
    reg = build_data_registry()
    t = reg.get("get_distinct_values")
    args, err = validate_args(t, {"column": "x", "limit": 999})   # limit <= 50
    assert args is None
    assert "limit" in err


# ══════════════════════════════════════════════════════════════════════
# Vòng lặp tác tử
# ══════════════════════════════════════════════════════════════════════

def _call(tool: str, **args) -> str:
    return json.dumps({"tool": tool, "args": args})


def test_goi_cong_cu_ket_thuc_thi_dung_ngay():
    reg = build_data_registry()
    p = FakeProvider([_call("ask_clarification", question="câu hỏi nào?")])
    out = run_agent_loop(p, reg, [], ctx(), max_tool_calls=5)
    assert out.status == "clarify"
    assert out.llm_calls == 1


def test_che_do_gia_lap_khong_the_phat_ra_ten_cong_cu_la():
    """Ở chế độ giả lập, tên công cụ bị ràng buộc bởi `Literal` trong mẫu JSON.

    Nghĩa là model KHÔNG THỂ phát ra `run_sql` — nó bị chặn ngay ở tầng kiểu,
    trước cả khi vòng lặp nhìn thấy. Mạnh hơn việc kiểm tên sau khi nhận.
    """
    reg = build_data_registry()
    p = FakeProvider([
        _call("run_sql", sql="SELECT 1"),          # không nằm trong Literal
        _call("ask_clarification", question="?"),
    ])
    out = run_agent_loop(p, reg, [], ctx(), max_tool_calls=5)
    assert out.status == "clarify"
    # Không có lượt gọi nào tên run_sql lọt vào nhật ký.
    assert "run_sql" not in {c.tool_name for c in out.calls}


def test_che_do_goi_cong_cu_that_thi_nhac_lai_danh_sach_khi_ten_la():
    """Chế độ NATIVE_TOOLS không có ràng buộc Literal, nên vòng lặp phải tự
    kiểm tên và nhắc lại danh sách hợp lệ."""
    from app.llm.base import ToolCallResult, ToolInvocation

    class NativeFake(FakeProvider):
        tool_mode = ToolMode.NATIVE_TOOLS

        def call_with_tools(self, messages, tools, **kw):
            import json as _json
            self.calls.append(list(messages))
            obj = _json.loads(self._next())
            return ToolCallResult(
                text="", model=self.model, provider=self.name,
                invocation=ToolInvocation(name=obj["tool"],
                                          args=obj.get("args", {})))

    reg = build_data_registry()
    p = NativeFake([
        _call("run_sql", sql="SELECT 1"),
        _call("ask_clarification", question="?"),
    ])
    out = run_agent_loop(p, reg, [], ctx(), max_tool_calls=5)
    assert out.status == "clarify"
    nhac = [m for m in out.messages if "Không có công cụ" in m.content]
    assert nhac and "list_columns" in nhac[0].content


def test_sai_tham_so_la_luot_sua_khong_phai_ngoai_le():
    reg = build_data_registry()
    p = FakeProvider([
        _call("describe_column", khong_ton_tai=1),   # thiếu 'column'
        _call("ask_clarification", question="?"),
    ])
    out = run_agent_loop(p, reg, [], ctx(), max_tool_calls=5)
    assert out.status == "clarify"
    assert any(c.error_code == "BAD_ARGS" for c in out.calls)


def test_can_ngan_sach_thi_ep_ket_thuc_chu_khong_bo_cuoc_im_lang():
    reg = build_data_registry()
    p = FakeProvider([_call("list_columns")] * 3
                     + [_call("ask_clarification", question="hết lượt rồi")])
    out = run_agent_loop(p, reg, [], ctx(), max_tool_calls=3)
    assert out.status == "clarify", out.status
    ep = [m for m in out.messages if "Đã dùng hết" in m.content]
    assert ep, "phải có lượt ép kết thúc"


def test_khong_ket_thuc_duoc_thi_bao_ro_ly_do():
    reg = build_data_registry()
    p = FakeProvider([_call("list_columns")] * 5)
    out = run_agent_loop(p, reg, [], ctx(), max_tool_calls=3)
    assert out.status == "budget"
    assert "không kết thúc được" in out.text


def test_moi_luot_deu_duoc_ghi_lai():
    """Nhật ký này nuôi màn hình 'tác tử đang suy nghĩ' của giao diện."""
    reg = build_data_registry()
    p = FakeProvider([_call("list_columns"),
                      _call("describe_column", column="source_ip"),
                      _call("ask_clarification", question="?")])
    out = run_agent_loop(p, reg, [], ctx(), max_tool_calls=5)
    assert [c.tool_name for c in out.calls] == [
        "list_columns", "describe_column", "ask_clarification"]
    assert all(c.seq > 0 for c in out.calls)


def test_che_do_gia_lap_them_huong_dan_vao_prompt():
    """Model nhỏ không gọi công cụ được thì phải mô tả công cụ trong prompt."""
    reg = build_data_registry()
    p = FakeProvider([_call("ask_clarification", question="?")])
    assert p.tool_mode is ToolMode.JSON_EMULATED
    out = run_agent_loop(p, reg, [], ctx(), max_tool_calls=3)
    huong_dan = [m for m in out.messages if "công cụ" in m.content]
    assert huong_dan
    assert "preview_query" in huong_dan[0].content


# ══════════════════════════════════════════════════════════════════════
# Luật k-anonymity nằm ở MỘT chỗ
# ══════════════════════════════════════════════════════════════════════

def test_k_anonymity_chi_ap_cho_bang_su_kien_goc():
    """Bảng đếm sẵn đã là số liệu tổng hợp — mỗi dòng là 'IP này, phút này,
    N lần thử'. Đòi count() >= 5 ở đó sẽ GIẤU MẤT tấn công thật.

    Đã vấp: bộ dịch không chèn HAVING còn lớp 3 lại đòi có, nên truy vấn trên
    bảng đếm sẵn bị khoá chết. Luật phải nằm ở một chỗ."""
    assert needs_k_anonymity("soc_unified_events")
    assert not needs_k_anonymity("v_auth_1m")
    assert not needs_k_anonymity("v_scan_1m")
    assert not needs_k_anonymity("v_session_1m")


# ══════════════════════════════════════════════════════════════════════
# Data Agent chạy hết luồng (cần ClickHouse)
# ══════════════════════════════════════════════════════════════════════

def _ch_available() -> bool:
    try:
        from app.query.executor import data_max_timestamp
        data_max_timestamp("acme", port=18456)
        return True
    except Exception:  # noqa: BLE001
        return False


needs_ch = pytest.mark.skipif(not _ch_available(),
                              reason="cần ClickHouse ở cổng 18456")

GOOD_IR = {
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


@needs_ch
def test_data_agent_dung_cong_cu_roi_nop_phieu():
    from app.agents.data_agent import plan

    p = FakeProvider([
        _call("get_time_bounds", table="soc_unified_events"),
        _call("preview_query", ir=GOOD_IR),
        _call("submit_query", ir=GOOD_IR),
    ])
    r = plan("IP nào đăng nhập hỏng nhiều nhất?", p, tenant="acme", now=NOW,
             cat=CAT, cfg=Settings(), ch_port=18456)
    assert r.status == "ready", r.error
    assert [c.tool_name for c in r.tool_calls] == [
        "get_time_bounds", "preview_query", "submit_query"]
    assert "tenant_id = 'acme'" in r.sql, "bộ dịch phải tự chèn bộ lọc khách hàng"
    assert "bucket BETWEEN" in r.sql, "bộ dịch phải tự chèn ràng buộc thời gian"
    assert all(c["verdict"] == "pass" for c in r.guardrail.checks)


@needs_ch
def test_data_agent_chan_cung_khi_gom_nhom_theo_cot_van_ban():
    from app.agents.data_agent import plan

    bad = {**GOOD_IR, "table": "soc_unified_events", "dimensions": ["message"],
           "metrics": [{"agg": "count", "alias": "n"}], "having": [],
           "order_by": {"key": "n", "direction": "desc"},
           "chart": {"type": "bar", "x": "message", "y": ["n"]}}
    p = FakeProvider([_call("submit_query", ir=bad)])
    r = plan("cho tôi xem cột message", p, tenant="acme", now=NOW, cat=CAT,
             cfg=Settings(), ch_port=18456)
    assert r.status == "failed"
    assert "TEXT_DIMENSION" in r.error


@needs_ch
def test_preview_query_bao_khi_khong_co_dong_nao():
    """Công cụ đáng giá nhất: tác tử tự biết bộ lọc sai trước khi nộp."""
    reg = build_data_registry()
    t = reg.get("preview_query")
    ir = {**GOOD_IR,
          "filters": [{"field": "source_ip", "op": "eq", "value": "1.2.3.4"}]}
    args, err = validate_args(t, {"ir": ir})
    assert args is not None, err
    r = t.run(args, ctx())
    assert r.ok
    assert "0 dòng" in r.content and "CẢNH BÁO" in r.content
