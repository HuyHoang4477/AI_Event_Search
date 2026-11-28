"""Kiểm phép phát hiện, tri thức MITRE và Security Agent (mục 9 của kế hoạch).

    uv run pytest tests/test_security_agent.py -v
"""

from __future__ import annotations

import datetime as dt
import json

import pytest

from app.agents.security_agent import (SecurityAssessment, analyse,
                                       verify_evidence)
from app.detect.probes import run_all, signatures
from app.llm.fake import FakeProvider, json_response
from app.rag import knowledge

PORT = 18456


def _call(tool: str, **args) -> str:
    """Soạn một lượt gọi công cụ cho nhà cung cấp giả.

    Security Agent nay chạy vòng lặp công cụ, nên kết luận được nộp qua
    `submit_assessment` chứ không phải trả thẳng ra như trước.
    """
    return json.dumps({"tool": tool, "args": args})


def _ch_available() -> bool:
    try:
        from app.query.executor import data_max_timestamp
        data_max_timestamp("acme", port=PORT)
        return True
    except Exception:  # noqa: BLE001
        return False


needs_ch = pytest.mark.skipif(not _ch_available(),
                              reason="cần ClickHouse ở cổng 18456")


# ══════════════════════════════════════════════════════════════════════
# Tri thức MITRE
# ══════════════════════════════════════════════════════════════════════

def test_co_du_lieu_mitre_da_loc():
    assert knowledge.available(), \
        "chạy: uv run python -m app.rag.ingest_mitre"
    assert len(knowledge.techniques()) >= 3


def test_truy_xuat_keo_theo_ca_nhanh_con():
    """Hỏi T1110 phải lấy luôn T1110.001..004.

    Ánh xạ tới nhánh con (rải mật khẩu) là kết quả ấn tượng hơn hẳn ánh xạ tới
    kỹ thuật cha.
    """
    got = {c["metadata"]["technique_id"] for c in knowledge.retrieve(["T1110"])}
    assert "T1110" in got
    assert any(t.startswith("T1110.") for t in got), got


def test_co_doan_huong_dan_phat_hien():
    """ĐÃ VẤP: MITRE bỏ trường x_mitre_detection, nội dung chuyển sang đối
    tượng x-mitre-analytic ở sâu hai tầng. Chỉ đọc một tầng thì ra 0 đoạn."""
    det = knowledge.retrieve(["T1110"], chunk_types=("detection",))
    assert det, "không có đoạn phát hiện nào — kiểm lại ingest_mitre.py"
    assert any("failed logon" in c["text"].lower()
               or "authentication" in c["text"].lower() for c in det)


def test_bien_phap_khac_phuc_co_ma_mitre():
    """Khuyến nghị phải có CĂN CỨ, không phải lời khuyên chung chung."""
    mits = knowledge.mitigations(["T1110", "T1078"])
    assert mits
    assert all(m["id"].startswith("M") for m in mits)
    assert any(m["id"] == "M1032" for m in mits), "thiếu xác thực đa yếu tố"


def test_khong_lo_ky_thuat_ngoai_pham_vi():
    """Chỉ ba kỹ thuật của đề tài, không kéo theo cả 600 kỹ thuật của MITRE."""
    for t in knowledge.techniques():
        assert t.split(".")[0] in {"T1046", "T1110", "T1078"}, t


# ══════════════════════════════════════════════════════════════════════
# Ngưỡng phát hiện
# ══════════════════════════════════════════════════════════════════════

def test_nguong_khai_bao_ngoai_code():
    """Để chỉnh được và TRÍCH DẪN được trong báo cáo."""
    s = signatures()
    assert set(s) == {"T1046", "T1110", "T1078"}
    for tid, cfg in s.items():
        assert "name" in cfg and "tactic" in cfg, tid


def test_co_nguong_rieng_cho_rai_mat_khau():
    """Rải mật khẩu cố ý 'chậm và thấp' — ÍT lần thử trên NHIỀU tài khoản.

    Đặt ngưỡng trên tổng số lần hỏng là SAI HÌNH DẠNG với chữ ký này. Đã vấp:
    ban đầu chỉ có một vế và nó bỏ sót hoàn toàn rải mật khẩu.
    """
    s = signatures()["T1110"]
    assert "spray_distinct_users" in s
    assert s["spray_distinct_users"] < s["min_failures"]


# ══════════════════════════════════════════════════════════════════════
# Kiểm tra chống bịa số — chạy không cần ClickHouse
# ══════════════════════════════════════════════════════════════════════

ASSESSMENT = {
    "technique_id": "T1078", "technique_name": "Valid Accounts",
    "tactic": "Initial Access", "confidence": "high", "severity": "critical",
    "affected_entities": ["203.0.113.45", "jhall"],
    "evidence": [{"signal": "so_lan_hong", "observed_value": 87,
                  "threshold": 20, "entity": "203.0.113.45",
                  "source_probe": "T1110"}],
    "attack_chain": [], "reasoning": "thử",
    "recommended_actions": [], "false_positive_considerations": "",
}


class _FakeProbe:
    def __init__(self, tid, values):
        self.technique_id = tid
        self.triggered = True
        self.result = type("R", (), {"rows": [values]})()


def test_gia_tri_dung_thi_kiem_chung_duoc():
    a = SecurityAssessment.model_validate(ASSESSMENT)
    rep = verify_evidence(a, [_FakeProbe("T1110", [87, 1, 3])])
    assert rep.unverified == 0
    assert rep.rate == 1.0
    assert a.confidence == "high"


def test_gia_tri_bia_thi_bi_phat_hien_va_ha_do_tin_cay():
    """Biến câu hỏi 'AI có bịa không?' từ khoát tay thành MỘT CON SỐ."""
    bad = json.loads(json.dumps(ASSESSMENT))
    bad["evidence"][0]["observed_value"] = 9999
    a = SecurityAssessment.model_validate(bad)
    rep = verify_evidence(a, [_FakeProbe("T1110", [87, 1, 3])])
    assert rep.unverified == 1
    assert a.confidence == "low", "phải hạ độ tin cậy"
    assert "HỆ THỐNG" in a.false_positive_considerations


def test_ket_luan_none_la_hop_le():
    """Một hệ thống chỉ biết kêu tấn công là hệ thống vô dụng trong SOC thật."""
    a = SecurityAssessment.model_validate(
        {**ASSESSMENT, "technique_id": "none", "technique_name": "none",
         "tactic": "", "confidence": "low", "severity": "informational",
         "evidence": []})
    assert a.technique_id == "none"


def test_khong_gan_duoc_ky_thuat_ngoai_pham_vi():
    with pytest.raises(Exception):
        SecurityAssessment.model_validate({**ASSESSMENT,
                                           "technique_id": "T1566"})


# ══════════════════════════════════════════════════════════════════════
# Chạy hết luồng (cần ClickHouse)
# ══════════════════════════════════════════════════════════════════════

@needs_ch
def test_ba_phep_kiem_deu_kich_hoat_tren_du_lieu_acme():
    from app.query.executor import data_max_timestamp

    now = data_max_timestamp("acme", port=PORT)
    probes = run_all("acme", now - dt.timedelta(days=2), now, port=PORT)
    triggered = {p.technique_id for p in probes if p.triggered}
    assert triggered == {"T1046", "T1110", "T1078"}, triggered


@needs_ch
def test_phat_hien_dung_chuoi_tan_cong():
    from app.query.executor import data_max_timestamp

    now = data_max_timestamp("acme", port=PORT)
    probes = {p.technique_id: p for p in
              run_all("acme", now - dt.timedelta(days=2), now, port=PORT)}

    t1110 = probes["T1110"].result.rows[0]
    assert 87 in t1110, "87 lần đăng nhập hỏng"
    t1078 = probes["T1078"].result.rows[0]
    assert any("jhall" in str(c) for c in t1078), "tài khoản bị chiếm là jhall"


@needs_ch
def test_bat_duoc_rai_mat_khau_du_so_lan_thu_it():
    """globex chỉ có 6 lần hỏng — dưới ngưỡng 20 — nhưng trên 4 tài khoản.

    Đây đúng là chữ ký rải mật khẩu, và ngưỡng theo TỔNG số lần hỏng sẽ bỏ sót.
    """
    from app.query.executor import data_max_timestamp

    now = data_max_timestamp("globex", port=PORT)
    probes = {p.technique_id: p for p in
              run_all("globex", now - dt.timedelta(days=2), now, port=PORT)}
    assert probes["T1110"].triggered, "phải bắt được rải mật khẩu"
    row = probes["T1110"].result.rows[0]
    assert 4 in row, "4 tài khoản khác nhau bị thử"


@needs_ch
def test_khach_hang_nay_khong_thay_tan_cong_cua_khach_hang_kia():
    from app.query.executor import data_max_timestamp

    now = data_max_timestamp("globex", port=PORT)
    probes = run_all("globex", now - dt.timedelta(days=2), now, port=PORT)
    for p in probes:
        if p.result:
            flat = " ".join(str(c) for row in p.result.rows for c in row)
            assert "203.0.113.45" not in flat, "lộ IP của acme"
            assert "jhall" not in flat


@needs_ch
def test_khong_kich_hoat_thi_KHONG_goi_llm():
    """Không tạo cơ hội cho tác tử bịa kết luận từ dữ liệu trống."""
    from app.query.executor import data_max_timestamp

    now = data_max_timestamp("acme", port=PORT)
    old = now - dt.timedelta(days=400)
    p = FakeProvider([])
    r = analyse(p, tenant="acme", t0=old, t1=old + dt.timedelta(days=1),
                ch_port=PORT)
    assert r.status == "none"
    assert p.call_count == 0


@needs_ch
def test_security_agent_ra_ket_luan_day_du():
    from app.query.executor import data_max_timestamp

    now = data_max_timestamp("acme", port=PORT)
    full = {**ASSESSMENT,
            "evidence": [
                {"signal": "so_lan_hong", "observed_value": 87, "threshold": 20,
                 "entity": "203.0.113.45", "source_probe": "T1110"},
                {"signal": "duong_dan_khac_nhau", "observed_value": 412,
                 "threshold": 50, "entity": "203.0.113.45",
                 "source_probe": "T1046"}],
            "attack_chain": [
                {"step": 1, "technique": "T1046", "time": "03:05",
                 "detail": "quét 412 đường dẫn"},
                {"step": 2, "technique": "T1110", "time": "03:12",
                 "detail": "87 lần hỏng"},
                {"step": 3, "technique": "T1078", "time": "03:14",
                 "detail": "thành công"}],
            "recommended_actions": [
                {"action": "Khoá tài khoản jhall",
                 "mitre_mitigation_id": "M1027", "priority": "immediate"}]}

    p = FakeProvider([_call("submit_assessment", assessment=full)])
    r = analyse(p, tenant="acme", t0=now - dt.timedelta(days=2), t1=now,
                ch_port=PORT)
    assert r.status == "ok"
    assert r.assessment.technique_id == "T1078"
    assert len(r.assessment.attack_chain) == 3, "phải dựng được chuỗi 3 giai đoạn"
    assert r.evidence_report.unverified == 0
    assert r.knowledge_chunks > 0, "phải truy xuất được tri thức MITRE"


# ══════════════════════════════════════════════════════════════════════
# Công cụ của Security Agent (mục 7.3)
# ══════════════════════════════════════════════════════════════════════

def _sec_ctx(tenant: str = "acme"):
    from app.query.executor import data_max_timestamp
    from app.tools.base import ToolContext
    return ToolContext(tenant=tenant, catalog=None,
                       now=data_max_timestamp(tenant, port=PORT),
                       ch_port=PORT)


def _sec_run(name: str, tenant: str = "acme", **kw):
    from app.tools.base import validate_args
    from app.tools.security_tools import build_security_registry
    t = build_security_registry().get(name)
    args, err = validate_args(t, kw)
    assert args is not None, err
    return t.run(args, _sec_ctx(tenant))


def test_khong_co_cong_cu_chay_sql_tuy_y():
    """Bất biến #1 — danh sách công cụ CHÍNH LÀ hàng rào an toàn.

    Khoảnh khắc ai đó thêm `run_sql` "cho tiện lúc gỡ lỗi", toàn bộ mục 5 mất
    giá trị. Đây là thứ canh việc đó, ở cả hai tác tử.
    """
    from app.tools.security_tools import build_security_registry
    reg = build_security_registry()
    reg.assert_read_only()                      # ném AssertionError nếu hỏng
    assert reg.terminal_names() == {"submit_assessment"}
    assert set(reg.names()) == {
        "correlate_entity", "check_baseline", "run_probe",
        "search_attack_knowledge", "get_technique_details",
        "submit_assessment"}


@needs_ch
def test_correlate_entity_dung_duoc_chuoi_tan_cong():
    """Công cụ đáng giá nhất của tác tử an ninh.

    Không có nó, ba giai đoạn là ba cảnh báo rời rạc. Có nó, MỘT bảng cho thấy
    cả câu chuyện: rà quét web -> dò mật khẩu -> đăng nhập thành công.
    """
    r = _sec_run("correlate_entity", entity_type="source_ip",
                 entity_value="203.0.113.45", lookback_minutes=720,
                 bucket_minutes=10)
    assert r.ok
    assert r.raw["row_count"] >= 2, \
        "phải thấy ÍT NHẤT hai giai đoạn khác nhau về thời gian"
    txt = r.content
    assert "su_kien_web" in txt and "dang_nhap_hong" in txt
    assert "87" in txt, "giai đoạn dò mật khẩu phải hiện ra"
    assert "412" in txt, "giai đoạn rà quét web phải hiện ra"


@needs_ch
def test_gold_session_giu_du_moi_nguon():
    """ĐÃ VẤP — hồi quy cho một lỗi làm hỏng dữ liệu, âm thầm.

    `gold_session_1m` từng phân vùng theo (khách hàng, tháng) mà không có
    source_system, trong khi `load.py` nạp lại một nguồn bằng cách XOÁ PHÂN
    VÙNG. Hệ quả: nạp apache xoá sạch dữ liệu ssh — chỉ nguồn nạp SAU CÙNG còn
    lại. 584 sự kiện mà bảng còn 4 dòng, và không có lỗi nào được báo.

    Nếu test này hỏng, `correlate_entity` sẽ lặng lẽ trả về dữ liệu thiếu và
    tác tử sẽ kết luận sai trên một chuỗi tấn công bị cắt cụt.
    """
    from app.query.executor import run_aggregate
    r = run_aggregate(
        "SELECT uniq(source_system) FROM soc.v_session_1m", "acme",
        verified=True, port=PORT)
    assert r.rows[0][0] >= 3, \
        "bảng nối chuỗi phải giữ được NHIỀU nguồn cùng lúc, không chỉ nguồn cuối"


@needs_ch
def test_correlate_entity_theo_tai_khoan():
    """'Tài khoản này đã làm gì' là câu hỏi về xác thực -> hỏi v_auth_1m."""
    r = _sec_run("correlate_entity", entity_type="user_name",
                 entity_value="jhall", lookback_minutes=720)
    assert r.ok and r.raw["row_count"] >= 1
    assert "so_lan_hong" in r.content


@needs_ch
def test_correlate_entity_khong_vuot_duoc_sang_khach_hang_khac():
    """Công cụ chạy bằng tài khoản của khách hàng, nên ROW POLICY có hiệu lực."""
    r = _sec_run("correlate_entity", tenant="globex", entity_type="source_ip",
                 entity_value="203.0.113.45", lookback_minutes=720)
    assert r.ok
    assert r.raw["row_count"] == 0, "globex không được thấy IP của acme"


@needs_ch
def test_check_baseline_cho_phep_noi_binh_thuong():
    """Cơ chế DUY NHẤT để tác tử kết luận 'không có gì bất thường'.

    Một hệ thống chỉ biết kêu tấn công là một hệ thống vô dụng trong SOC thật.
    """
    r = _sec_run("check_baseline", entity_type="host_name",
                 entity_value="mail", metric="auth_failures")
    assert r.ok
    assert r.raw["peak"] > 0, "máy mail phải có lịch sử"
    assert "nan" not in r.content.lower(), \
        "ĐÃ VẤP: avgIf trên 0 dòng trả NaN và lọt ra tận prompt"


@needs_ch
def test_check_baseline_khong_bia_khi_chua_co_nen():
    """Không có lịch sử thì phải NÓI là không có, không được đoán."""
    r = _sec_run("check_baseline", entity_type="host_name",
                 entity_value="may-khong-ton-tai")
    assert r.ok
    assert "CHƯA CÓ NỀN" in r.content
    assert "nan" not in r.content.lower()


@needs_ch
def test_run_probe_bao_ro_khi_khong_kich_hoat():
    r = _sec_run("run_probe", technique_id="T1110", lookback_minutes=1440)
    assert r.ok and r.raw["triggered"] is True
    r2 = _sec_run("run_probe", tenant="globex", technique_id="T1046",
                  lookback_minutes=60)
    assert r2.ok and r2.raw["triggered"] is False


def test_tra_ky_thuat_ngoai_pham_vi_bi_tu_choi():
    """Tác tử không được gán một mã kỹ thuật ngoài ba mã của đề tài."""
    from app.tools.base import ToolContext, validate_args
    from app.tools.security_tools import build_security_registry

    tool = build_security_registry().get("get_technique_details")
    args, error = validate_args(tool, {"technique_id": "T1055"})
    assert args is not None, error
    context = ToolContext(tenant="acme", catalog=None, now=dt.datetime(2026, 3, 7, tzinfo=dt.timezone.utc))
    r = tool.run(args, context)
    assert not r.ok
    assert r.error_code == "NOT_IN_SCOPE"


def test_thoat_chuoi_chan_ca_gach_cheo_nguoc():
    r"""Lỗ hổng cũ trong `services/ingestion/main.py`: nhân đôi dấu nháy nhưng
    bỏ qua gạch chéo ngược, mà ClickHouse coi `\` là ký tự thoát."""
    from app.tools.security_tools import _esc
    assert _esc("a'b") == "a''b"
    assert _esc("CORP" + chr(92) + "alice") == "CORP" + chr(92) * 2 + "alice"
