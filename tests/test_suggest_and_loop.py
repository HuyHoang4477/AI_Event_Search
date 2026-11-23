"""Câu gợi ý theo nội dung nguồn; vòng lặp công cụ nhắc lại khi mô hình viết chữ."""
import datetime as dt
import json

from app.agents.source_profile import SourceProfile, suggest_questions
from app.llm.base import ToolMode
from app.llm.fake import FakeProvider
from app.query.catalog import get_catalog
from app.query.results import AggregateResult
from app.tools.base import ToolContext
from app.tools.data_tools import build_data_registry
from app.tools.loop import run_agent_loop
from app.llm.base import system, user

T0 = dt.datetime(2026, 3, 7, 3, 0)
OV_COLS = ["source_system", "so_su_kien", "tu_luc", "den_luc", "so_may", "so_cong_dich"]
FT_COLS = ["source_system", "dang_nhap", "dang_nhap_that_bai", "ket_noi_bi_chan",
           "truy_cap_web", "loi_http", "co_tien_trinh", "co_ten_luat", "canh_bao"]


def _agg(cols, rows):
    return AggregateResult(columns=cols, rows=rows, row_count=len(rows),
                           provenance="signal_probe", aggregate_only_verified=True)


def _profile(src, ft, hours=0.2, may=1, cong=3):
    return SourceProfile(
        overview=_agg(OV_COLS, [[src, 12, T0, T0 + dt.timedelta(hours=hours), may, cong]]),
        features=_agg(FT_COLS, [[src, *ft]]))


def test_log_tuong_lua_duoc_goi_y_ve_ket_noi_bi_chan_khong_ve_dang_nhap():
    q = suggest_questions(_profile("firewall_cef", [0, 0, 12, 0, 0, 0, 12, 0]))
    assert q[0] == "Bộ log này ghi lại những gì?"
    assert "IP nào bị tường lửa chặn nhiều nhất?" in q
    assert not any("đăng nhập" in x for x in q)
    assert q[-1].endswith("từng phút"), "log trải 12 phút thì vẽ theo phút"


def test_log_web_duoc_goi_y_ve_duong_dan_va_loi_http():
    q = suggest_questions(_profile("apache_access", [0, 0, 0, 437, 389, 0, 0, 0], hours=8))
    assert "Đường dẫn web nào bị truy cập nhiều nhất?" in q
    assert "IP nào gây nhiều lỗi HTTP (4xx/5xx) nhất?" in q
    assert not any("chặn" in x for x in q)
    assert q[-1].endswith("từng giờ")


def test_log_dang_nhap_duoc_goi_y_ve_that_bai():
    q = suggest_questions(_profile("sshd_auth", [133, 90, 0, 0, 0, 133, 0, 0], hours=9))
    assert "Tài khoản nào đăng nhập thất bại nhiều nhất?" in q
    assert not any("Tiến trình" in x for x in q)


def test_khong_co_du_lieu_thi_khong_goi_y():
    assert suggest_questions(SourceProfile()) == []


def test_mo_hinh_viet_chu_thay_vi_goi_cong_cu_thi_duoc_nhac_mot_lan():
    p = FakeProvider(["Tôi nghĩ cần hỏi lại người dùng.",
                      json.dumps({"tool": "ask_clarification",
                                  "args": {"question": "Bạn muốn xem khoảng nào?"}})])
    p.tool_mode = ToolMode.NATIVE_TOOLS
    ctx = ToolContext(tenant="acme", catalog=get_catalog(), now=T0)
    out = run_agent_loop(p, build_data_registry(), [system("x"), user("y")], ctx)
    assert out.status == "clarify"
    assert "GỌI CÔNG CỤ" in p.calls[1][-1].content


def test_viet_chu_hai_lan_lien_thi_dung():
    p = FakeProvider(["chữ", "vẫn chữ"])
    p.tool_mode = ToolMode.NATIVE_TOOLS
    ctx = ToolContext(tenant="acme", catalog=get_catalog(), now=T0)
    out = run_agent_loop(p, build_data_registry(), [system("x"), user("y")], ctx)
    assert out.status == "text" and p.call_count == 2
