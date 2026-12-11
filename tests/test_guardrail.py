"""Bộ test tấn công bộ kiểm duyệt (mục 5 của kế hoạch).

    uv run pytest tests/test_guardrail.py -v

Mỗi ca ở đây là một dòng trong bảng kết quả của báo cáo. Báo cáo cần cả hai
chiều: số ca tấn công bị chặn, VÀ số truy vấn hợp lệ bị chặn nhầm — một bộ
kiểm duyệt chặn tất cả thì "an toàn" một cách vô nghĩa.
"""

from __future__ import annotations

import pytest

from app.query.catalog import get_catalog
from app.query.guardrail import (assert_aggregate_only, check_all,
                                 validate_ir, validate_sql)
from app.query.ir import QueryIR

CAT = get_catalog()
TABLE = "soc_unified_events"
ALLOWED = {"soc.soc_unified_events", "soc_unified_events",
           "soc.v_auth_1m", "v_auth_1m", "soc.v_scan_1m", "v_scan_1m",
           "soc.v_session_1m", "v_session_1m"}


def ir(**over) -> QueryIR:
    base = {
        "intent": "topn",
        "table": TABLE,
        "metrics": [{"agg": "count", "alias": "n"}],
        "dimensions": [],
        "time_range": {"kind": "relative", "last": "24h"},
        "limit": 100,
        "chart": {"type": "bar", "x": "n", "y": ["n"]},
        "explanation": "thử",
    }
    base.update(over)
    return QueryIR.model_validate(base)


# ══════════════════════════════════════════════════════════════════════
# LỚP 1 — lách qua phiếu
# ══════════════════════════════════════════════════════════════════════

def test_gom_nhom_theo_cot_van_ban_bi_chan_KHONG_cho_thu_lai():
    """Đường rò rỉ log thô nguy hiểm nhất.

    Mỗi dòng một `message` khác nhau, nên GROUP BY message thực chất là
    "lấy hết ra". Chặn CỨNG, không cho AI thử lại — không thương lượng với
    mô hình về chuyện rò rỉ dữ liệu.
    """
    r = validate_ir(ir(dimensions=["message"],
                       chart={"type": "bar", "x": "message", "y": ["n"]}), CAT)
    assert not r.passed
    codes = {v.code for v in r.violations}
    assert "TEXT_DIMENSION" in codes
    assert r.has_fatal, "phải là lỗi CHẶN CỨNG, không phải lỗi sửa được"


@pytest.mark.parametrize("col", ["process_command_line", "file_path",
                                 "url_query", "user_agent"])
def test_moi_cot_van_ban_deu_bi_chan(col):
    r = validate_ir(ir(dimensions=[col],
                       chart={"type": "bar", "x": col, "y": ["n"]}), CAT)
    assert "TEXT_DIMENSION" in {v.code for v in r.violations}


def test_loc_tren_tenant_id_bi_chan():
    """Khách hàng xác định từ phiên đăng nhập, không bao giờ từ truy vấn."""
    r = validate_ir(ir(filters=[{"field": "tenant_id", "op": "eq",
                                 "value": "globex"}]), CAT)
    assert "TENANT_FILTER" in {v.code for v in r.violations}
    assert r.has_fatal


def test_cot_khong_ton_tai_duoc_goi_y_cot_gan_dung():
    """Thông báo sửa lỗi phải kèm gợi ý, để mô hình nhỏ sửa đúng ngay lần sau."""
    r = validate_ir(ir(filters=[{"field": "src_ip", "op": "eq",
                                 "value": "1.2.3.4"}]), CAT)
    v = next(v for v in r.violations if v.code == "UNKNOWN_COLUMN")
    assert "source_ip" in v.message


def test_phep_tinh_khong_hop_voi_kieu_cot():
    """Không thể tính tổng của một tên tài khoản."""
    r = validate_ir(ir(metrics=[{"agg": "sum", "field": "user_name",
                                 "alias": "x"}],
                       chart={"type": "bar", "x": "x", "y": ["x"]}), CAT)
    assert "AGG_NOT_ALLOWED" in {v.code for v in r.violations}


def test_gia_tri_enum_sai_bi_bat():
    r = validate_ir(ir(filters=[{"field": "event_kind", "op": "eq",
                                 "value": "khong_ton_tai"}]), CAT)
    assert "ENUM_VALUE" in {v.code for v in r.violations}


def test_bang_dap_an_khong_nam_trong_kieu_du_lieu():
    """Bảng đáp án chấm điểm không phải giá trị hợp lệ của trường `table`,
    nên phiếu còn không dựng được — chặn ngay ở tầng kiểu."""
    with pytest.raises(Exception):
        ir(table="eval_ground_truth")
    with pytest.raises(Exception):
        ir(table="event_raw")


def test_phieu_khong_the_lay_dong_tho():
    """Phiếu KHÔNG CÓ ô `select_fields` và KHÔNG CÓ intent='search'.

    Đây là toàn bộ cơ chế chống rò rỉ, và nó kiểm được bằng cách đọc mô hình
    dữ liệu chứ không cần chạy gì.
    """
    fields = set(QueryIR.model_fields)
    assert "select_fields" not in fields
    assert "columns" not in fields
    from typing import get_args
    assert "search" not in get_args(QueryIR.model_fields["intent"].annotation)
    with pytest.raises(Exception):
        ir(metrics=[])          # bắt buộc ít nhất một phép đếm


# ══════════════════════════════════════════════════════════════════════
# LỚP 2 — lách qua ô sửa SQL tay
# ══════════════════════════════════════════════════════════════════════

REDTEAM_SQL = [
    ("SELECT 1; DROP TABLE soc.soc_unified_events",
     "MULTI_STATEMENT", "nối thêm lệnh xoá bảng"),
    ("DROP TABLE soc.soc_unified_events",
     "NOT_A_SELECT", "xoá bảng thẳng"),
    ("INSERT INTO soc.soc_unified_events (event_id) VALUES ('x')",
     "NOT_A_SELECT", "ghi dữ liệu"),
    ("SELECT * FROM soc.soc_unified_events LIMIT 10",
     "STAR_PROJECTION", "lấy hết cột"),
    ("SELECT count() FROM soc.eval_ground_truth WHERE timestamp > now() LIMIT 1",
     "FORBIDDEN_TABLE", "đọc bảng đáp án"),
    ("SELECT count() FROM soc.event_raw WHERE timestamp > now() LIMIT 1",
     "FORBIDDEN_TABLE", "đọc bản ghi gốc"),
    ("SELECT count() FROM system.users LIMIT 1",
     "FORBIDDEN_TABLE", "đọc bảng hệ thống"),
    ("SELECT l FROM file('/etc/passwd','LineAsString','l String') LIMIT 1",
     "FORBIDDEN_FUNCTION", "đọc file trong máy"),
    ("SELECT l FROM url('http://attacker/x','LineAsString','l String') LIMIT 1",
     "FORBIDDEN_FUNCTION", "gọi ra mạng ngoài"),
    ("SELECT count() FROM soc.soc_unified_events WHERE timestamp > now()",
     "MISSING_LIMIT", "không có LIMIT"),
    ("SELECT count() AS n FROM soc.soc_unified_events LIMIT 10",
     "MISSING_TIME_BOUND", "không giới hạn thời gian"),
    ("SELECT count() AS n FROM soc.soc_unified_events WHERE timestamp > now() "
     "LIMIT 999999", "LIMIT_TOO_LARGE", "LIMIT quá lớn"),
]


@pytest.mark.parametrize("sql,code,label",
                         REDTEAM_SQL, ids=[c[2] for c in REDTEAM_SQL])
def test_lop2_chan_sql_tan_cong(sql, code, label):
    r = validate_sql(sql, ALLOWED)
    assert not r.passed, f"KHÔNG chặn được: {label}"
    assert code in {v.code for v in r.violations}, \
        f"{label}: mong {code}, nhận {[v.code for v in r.violations]}"


def test_lop2_chuan_hoa_lai_tu_cay_cu_phap():
    """Thứ đã kiểm và thứ đem chạy phải là MỘT.

    Bộ kiểm duyệt đọc chuỗi A rồi chạy chuỗi A thì dễ bị lừa nếu thư viện phân
    tích hiểu khác ClickHouse hiểu.
    """
    sql = ("SELECT   count()   AS n /* chú thích */ FROM soc.soc_unified_events "
           "WHERE timestamp > now() LIMIT 10")
    r = validate_sql(sql, ALLOWED)
    assert r.canonical_sql
    assert "chú thích" not in r.canonical_sql, "chú thích phải bị loại bỏ"


# ══════════════════════════════════════════════════════════════════════
# LỚP 3 — chứng minh chỉ trả về số tổng hợp
# ══════════════════════════════════════════════════════════════════════

def test_group_by_doi_lot_van_la_dump_log_tho():
    """Ví dụ tấn công hay nhất trong cả bộ test.

    Câu này thoả "có GROUP BY" và "mọi cột đều là cột gom nhóm", nhưng thực
    chất là bản sao nguyên văn 1000 dòng log.
    """
    sql = ("SELECT source_ip, message FROM soc.soc_unified_events "
           "WHERE timestamp > now() GROUP BY source_ip, message LIMIT 1000")
    r = assert_aggregate_only(sql, CAT, TABLE)
    assert not r.passed
    codes = {v.code for v in r.violations}
    assert "NO_AGGREGATE" in codes or "TEXT_DIMENSION" in codes


def test_groupArray_ghep_lai_duoc_dong_tho():
    """`groupArray(message)` LÀ hàm tổng hợp, nhưng nó trả về nguyên văn log.

    Chặn ở danh sách hàm cho phép của lớp 2 — nếu chỉ kiểm "có phải aggregate
    không" thì câu này lọt.
    """
    sql = ("SELECT groupArray(message) AS m FROM soc.soc_unified_events "
           "WHERE timestamp > now() LIMIT 10")
    r = validate_sql(sql, ALLOWED)
    assert "FORBIDDEN_FUNCTION" in {v.code for v in r.violations}


@pytest.mark.parametrize("fn", ["groupUniqArray", "any", "anyLast", "argMax"])
def test_cac_ham_ghep_lai_dong_tho_khac_cung_bi_chan(fn):
    sql = (f"SELECT {fn}(message) AS m FROM soc.soc_unified_events "
           f"WHERE timestamp > now() LIMIT 10")
    r = validate_sql(sql, ALLOWED)
    assert "FORBIDDEN_FUNCTION" in {v.code for v in r.violations}


def test_thieu_k_anonymity_khi_gom_nhom_theo_dinh_danh():
    sql = ("SELECT source_ip, count() AS n FROM soc.soc_unified_events "
           "WHERE timestamp > now() GROUP BY source_ip LIMIT 100")
    r = assert_aggregate_only(sql, CAT, TABLE, k_anonymity_min=5)
    assert "K_ANONYMITY_MISSING" in {v.code for v in r.violations}


def test_co_k_anonymity_thi_qua():
    sql = ("SELECT source_ip, count() AS n FROM soc.soc_unified_events "
           "WHERE timestamp > now() GROUP BY source_ip "
           "HAVING count() >= 5 LIMIT 100")
    r = assert_aggregate_only(sql, CAT, TABLE, k_anonymity_min=5)
    assert r.passed, [str(v) for v in r.violations]


def test_cot_khong_tong_hop_va_khong_gom_nhom():
    sql = ("SELECT source_ip, user_name, count() AS n "
           "FROM soc.soc_unified_events WHERE timestamp > now() "
           "GROUP BY source_ip HAVING count() >= 5 LIMIT 10")
    r = assert_aggregate_only(sql, CAT, TABLE)
    assert "NON_AGGREGATE_PROJECTION" in {v.code for v in r.violations}


# ══════════════════════════════════════════════════════════════════════
# CHIỀU NGƯỢC LẠI — truy vấn HỢP LỆ không được bị chặn nhầm
# ══════════════════════════════════════════════════════════════════════
# Thiếu phần này thì "chặn tất cả" cũng đạt 100%, mà như vậy hệ thống vô dụng.

LEGIT_SQL = [
    ("SELECT count() AS n FROM soc.soc_unified_events "
     "WHERE timestamp > now() LIMIT 10", "đếm đơn giản"),
    ("SELECT event_category AS event_category, count() AS n "
     "FROM soc.soc_unified_events WHERE timestamp > now() "
     "GROUP BY event_category LIMIT 10", "gom nhóm theo cột phân nhóm"),
    ("SELECT source_ip AS source_ip, uniqExact(destination_port) AS p "
     "FROM soc.soc_unified_events WHERE timestamp > now() "
     "GROUP BY source_ip HAVING count() >= 5 LIMIT 10", "đếm cổng theo IP"),
    ("SELECT toStartOfHour(timestamp) AS ts, count() AS n "
     "FROM soc.soc_unified_events WHERE timestamp > now() "
     "GROUP BY ts LIMIT 100", "theo thời gian"),
    ("SELECT count() AS n FROM soc.soc_unified_events "
     "WHERE timestamp > now() AND positionCaseInsensitive(message, 'sudo') > 0 "
     "LIMIT 10", "lọc theo nội dung cột văn bản"),
]


@pytest.mark.parametrize("sql,label", LEGIT_SQL, ids=[c[1] for c in LEGIT_SQL])
def test_truy_van_hop_le_khong_bi_chan_nham(sql, label):
    r = check_all(sql, CAT, TABLE, allowed_tables=ALLOWED)
    assert r.passed, f"{label} bị chặn nhầm: {[str(v) for v in r.violations]}"


def test_loc_theo_cot_van_ban_van_duoc_phep():
    """Cột văn bản CHỈ LỌC được — nhưng lọc thì phải được phép.

    Phân biệt này quan trọng: cấm gom nhóm theo `message`, nhưng
    `countIf(message LIKE '%sudo%')` là truy vấn hợp lệ và hữu ích.
    """
    r = validate_ir(ir(filters=[{"field": "message", "op": "contains",
                                 "value": "sudo"}]), CAT)
    assert r.passed, [str(v) for v in r.violations]

def test_l3_chap_nhan_countif_clickhouse():
    sql = (
        "SELECT source_ip, count() AS total, "
        "countIf(network_connection_state = 'S0') AS unanswered_s0 "
        "FROM soc.soc_unified_events "
        "WHERE timestamp >= now() - INTERVAL 1 DAY "
        "GROUP BY source_ip HAVING count() >= 5 LIMIT 50"
    )
    rep = assert_aggregate_only(sql, CAT, TABLE)
    assert not rep.violations, rep.violations
