"""Kiểm bộ máy ánh xạ YAML (mục 3B + 2H của kế hoạch).

    uv run pytest tests/test_mapping.py -v

Điều kiện dừng quan trọng nhất của Giai đoạn B: **thêm một nguồn log mới chỉ
cần thêm một file YAML, không sửa dòng Python nào.**
"""

from __future__ import annotations

import json
import pathlib

import pytest

from app.data.mapping import engine, spec
from app.data.schema import BY_NAME

REPO = pathlib.Path(__file__).resolve().parents[1]
MAPPINGS = REPO / "mappings" / "sources"
RAW = REPO / "datasets" / "raw"

ALL_RULES = sorted(MAPPINGS.glob("*.yaml"))


# ══════════════════════════════════════════════════════════════════════
# 1. Mọi file YAML phải đọc và kiểm tra được
# ══════════════════════════════════════════════════════════════════════

def test_co_it_nhat_ba_nguon():
    assert len(ALL_RULES) >= 3, f"mới có {len(ALL_RULES)} file trong {MAPPINGS}"


@pytest.mark.parametrize("path", ALL_RULES, ids=lambda p: p.stem)
def test_yaml_hop_le(path):
    rule = spec.load(path)
    assert rule.id == path.stem, "id trong file phải trùng tên file"


@pytest.mark.parametrize("path", ALL_RULES, ids=lambda p: p.stem)
def test_cot_dich_ton_tai_trong_bo_cot_chung(path):
    """Bắt lỗi gõ sai tên cột ngay lúc đọc file, thay vì để dữ liệu chảy vào rồi
    mới phát hiện thiếu."""
    rule = spec.load(path)
    unknown = sorted(set(rule.map) - set(BY_NAME))
    assert not unknown, f"cột không có trong app/data/schema.py: {unknown}"


@pytest.mark.parametrize("path", ALL_RULES, ids=lambda p: p.stem)
def test_event_id_khong_bam_collector(path):
    """event_id chỉ được băm từ NỘI DUNG sự kiện.

    Nếu băm cả collector_id thì cùng một dòng log đến qua hai đường (gửi thẳng
    và qua máy trung gian syslog) sẽ ra hai mã khác nhau và không khử trùng lặp
    được — mục 2H.5.
    """
    rule = spec.load(path)
    assert "collector_id" not in rule.event_id.fields


# ══════════════════════════════════════════════════════════════════════
# 2. Chạy thật trên dữ liệu mẫu
# ══════════════════════════════════════════════════════════════════════

def _run_ssh():
    rule = spec.load(MAPPINGS / "sshd_auth.yaml")
    lines = (RAW / "linux-auth/sample_auth.log").read_text(
        encoding="utf-8").splitlines()
    return rule, engine.run_text(rule, lines, year_hint=2026)


def _run_winsec():
    rule = spec.load(MAPPINGS / "winsec_logon.yaml")
    recs = [json.loads(x) for x in
            (RAW / "windows-security/sample_security.jsonl").read_text(
                encoding="utf-8").splitlines() if x.strip()]
    return rule, engine.run_records(rule, recs)


def _run_apache():
    rule = spec.load(MAPPINGS / "apache_access.yaml")
    lines = (RAW / "apache/sample_access.log").read_text(
        encoding="utf-8").splitlines()
    return rule, engine.run_text(rule, lines)


def test_ssh_boc_tach_het():
    _, (rows, unparsed, st) = _run_ssh()
    assert st.parse_rate == 1.0, f"còn {unparsed}"
    assert rows


def test_ssh_phan_biet_ly_do_that_bai():
    """Sai mật khẩu trên MỘT tài khoản = dò mật khẩu thường.
    User không tồn tại trên NHIỀU tài khoản = rải mật khẩu (T1110.003)."""
    _, (rows, _, _) = _run_ssh()
    reasons = {r["auth_failure_reason"] for r in rows
               if r["event_outcome"] == "failure"}
    assert reasons == {"bad_password", "unknown_user"}


def test_ssh_giu_nguyen_dong_log_goc():
    _, (rows, _, _) = _run_ssh()
    assert rows[0]["message"].startswith("Mar  7 03:12:41 mail sshd")


def test_jsonl_nhan_duoc_dong_chuoi_tu_duong_web():
    rule = spec.load(MAPPINGS / "winsec_logon.yaml")
    lines = (RAW / "windows-security/sample_security.jsonl").read_text(
        encoding="utf-8").splitlines()
    rows, unparsed, stats = engine.run_records(rule, lines)
    assert stats.parse_rate == 1.0
    assert not unparsed
    assert rows


def test_jsonl_nhan_duoc_bom_utf8_o_dong_dau():
    rule = spec.load(MAPPINGS / "winsec_logon.yaml")
    first = (RAW / "windows-security/sample_security.jsonl").read_text(
        encoding="utf-8").splitlines()[0]
    rows, unparsed, stats = engine.run_records(rule, ["\ufeff" + first])
    assert stats.parse_rate == 1.0
    assert not unparsed
    assert rows


def test_json_nhieu_dong_va_mang_json():
    rule = spec.load(MAPPINGS / "winsec_logon.yaml")
    first = json.loads(
        (RAW / "windows-security/sample_security.jsonl").read_text(
            encoding="utf-8").splitlines()[0])
    pretty = json.dumps([first, first], ensure_ascii=False, indent=2)
    rows, unparsed, stats = engine.run_records(rule, pretty.splitlines())
    assert stats.total == 2
    assert stats.parse_rate == 1.0
    assert not unparsed
    assert len(rows) == 2


def test_nhieu_mau_regex_cho_cung_mot_nguon():
    """Apache combined và common trong cùng một file — mục 2H.4."""
    _, (_, _, st) = _run_apache()
    assert st.pattern_hits.get("apache_combined", 0) > 0
    assert st.pattern_hits.get("apache_common", 0) > 0


def test_winsec_bam_duoc_ten_khoi_tien_to_mien():
    r"""TargetUserName 'GLOBEX\svc_backup' -> user_name 'svc_backup'."""
    _, (rows, _, _) = _run_winsec()
    users = {r["user_name"] for r in rows if r["event_outcome"] == "success"}
    assert "svc_backup" in users
    assert "alice" in users
    assert not any(chr(92) in u for u in users), "còn sót dấu gạch chéo ngược"


def test_ip_thieu_ra_null_khong_phai_0_0_0_0():
    """Bản vá cho lỗi ở services/ingestion/sysmon_loader.py:37-47.

    Nếu lấy "0.0.0.0" làm mặc định thì nó sẽ thành IP tấn công nhiều nhất
    trong mọi bảng thống kê.
    """
    _, (rows, _, _) = _run_winsec()
    local = [r for r in rows if r["logon_type"] == "2"]
    assert local, "thiếu mẫu đăng nhập tại chỗ"
    assert all(r["source_ip"] is None for r in local)


def test_winsec_phan_biet_do_va_rai_mat_khau():
    """SubStatus là cột duy nhất phân biệt T1110 với T1110.003."""
    _, (rows, _, _) = _run_winsec()
    fails = [r for r in rows if r["event_outcome"] == "failure"]
    bad = {r["user_name"] for r in fails
           if r["auth_failure_reason"] == "bad_password"}
    unknown = {r["user_name"] for r in fails
               if r["auth_failure_reason"] == "unknown_user"}
    assert len(bad) == 1, "dò mật khẩu: đúng một tài khoản"
    assert len(unknown) >= 3, "rải mật khẩu: nhiều tài khoản"


# ══════════════════════════════════════════════════════════════════════
# 3. Bất biến của bộ máy
# ══════════════════════════════════════════════════════════════════════

@pytest.mark.parametrize("runner", [_run_ssh, _run_winsec, _run_apache],
                         ids=["ssh", "winsec", "apache"])
def test_event_id_on_dinh_giua_hai_lan_chay(runner):
    """Chạy lại cùng dữ liệu phải ra cùng event_id.

    Đây là phép kiểm đáng lẽ đã bắt được lỗi `row_number() OVER ()` không tất
    định trong sql/normalize_unsw_nb15.sql (lỗi #8 của kế hoạch).
    """
    _, (a, _, _) = runner()
    _, (b, _, _) = runner()
    assert [x["event_id"] for x in a] == [x["event_id"] for x in b]
    assert len({x["event_id"] for x in a}) == len(a), "event_id bị trùng"


@pytest.mark.parametrize("runner", [_run_ssh, _run_winsec, _run_apache],
                         ids=["ssh", "winsec", "apache"])
def test_moi_ban_ghi_co_timestamp(runner):
    _, (rows, _, _) = runner()
    assert all(r["timestamp"] is not None for r in rows)


@pytest.mark.parametrize("runner", [_run_ssh, _run_winsec, _run_apache],
                         ids=["ssh", "winsec", "apache"])
def test_truong_ao_khong_lot_vao_extra_fields(runner):
    """_raw, _line, _pattern là trường nội bộ, không được lưu thành dữ liệu."""
    _, (rows, _, _) = runner()
    for r in rows:
        leaked = [k for k in r["extra_fields"] if "_raw" in k or "_line" in k]
        assert not leaked, leaked


def test_ba_nguon_cho_ra_cung_mot_bo_cot():
    """Điểm mấu chốt: log Linux, Windows và web đổ vào CÙNG các cột.

    Nhờ vậy một câu SQL chạy được trên cả ba — đó là toàn bộ lý do có bộ cột
    chung.
    """
    _, (ssh, _, _) = _run_ssh()
    _, (win, _, _) = _run_winsec()
    _, (web, _, _) = _run_apache()
    assert set(ssh[0]) == set(win[0]) == set(web[0]), \
        "ba nguồn phải ra cùng tập cột"


def test_dong_khong_khop_duoc_giu_lai_khong_vut_im_lang():
    rule = spec.load(MAPPINGS / "sshd_auth.yaml")
    rows, unparsed, st = engine.run_text(
        rule, ["dòng rác không phải log sshd", "lại một dòng rác nữa"],
        year_hint=2026)
    assert rows == []
    assert len(unparsed) == 2, "phải giữ lại để soi"
    assert st.parse_rate == 0.0


# ══════════════════════════════════════════════════════════════════════
# 4. An toàn: điều kiện là cấu trúc, không phải chuỗi biểu thức
# ══════════════════════════════════════════════════════════════════════

def test_dieu_kien_khong_chay_ma_tuy_y():
    """Quy tắc ánh xạ có thể do AI đề xuất rồi người duyệt. Nếu `when` là chuỗi
    biểu thức thì phải eval(), tức chạy mã tuỳ ý từ file người dùng tải lên.
    Dùng cấu trúc thì không có gì để chạy."""
    from app.data.mapping.spec import Condition

    with pytest.raises(Exception):
        Condition.model_validate({"field": "x", "op": "eq"})       # thiếu value
    with pytest.raises(Exception):
        Condition.model_validate({"field": "x", "op": "exec"})     # op lạ
    with pytest.raises(Exception):
        Condition.model_validate(
            {"field": "x", "op": "empty", "value": "y"})           # thừa value
