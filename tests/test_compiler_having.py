"""Bộ lọc trên số đo đã cộng dồn phải thành HAVING (lỗi ILLEGAL_AGGREGATION)."""
import datetime as dt

from app.query.catalog import get_catalog
from app.query.compiler import compile_ir
from app.query.ir import QueryIR

NOW = dt.datetime(2026, 3, 7, 12, 0, tzinfo=dt.timezone.utc)


def _ir(**over):
    base = {
        "intent": "topn", "table": "v_auth_1m",
        "metrics": [{"agg": "sum", "field": "failures", "alias": "failures"},
                    {"agg": "sum", "field": "successes", "alias": "successes"}],
        "dimensions": ["source_ip"],
        "time_range": {"kind": "relative", "last": "24h"},
        "filters": [{"field": "failures", "op": "gt", "value": 0},
                    {"field": "successes", "op": "gt", "value": 0}],
        "limit": 10,
        "explanation": "x",
        "chart": {"type": "table", "x": "source_ip", "y": ["failures", "successes"]},
    }
    base.update(over)
    return QueryIR.model_validate(base)


def test_loc_so_do_da_cong_don_thanh_having():
    c = compile_ir(_ir(), get_catalog(), NOW, tenant="acme")
    sql = c.sql.upper()
    assert "HAVING" in sql
    where = sql.split("WHERE")[1].split("GROUP BY")[0]
    assert "FAILURES >" not in where and "SUCCESSES >" not in where
    assert any("HAVING" in n for n in c.notes)


def test_loc_cot_khong_phai_so_do_van_la_where():
    c = compile_ir(_ir(filters=[{"field": "host_name", "op": "eq", "value": "mail"}]),
                   get_catalog(), NOW, tenant="acme")
    where = c.sql.upper().split("WHERE")[1].split("GROUP BY")[0]
    assert "HOST_NAME" in where


def test_bang_su_kien_tho_loc_tung_dong_khong_doi_nghia():
    """Trên soc_unified_events, lọc source_bytes theo từng dòng là hợp lệ."""
    ir = QueryIR.model_validate({
        "intent": "aggregate", "table": "soc_unified_events",
        "metrics": [{"agg": "sum", "field": "source_bytes", "alias": "tong_byte"}],
        "dimensions": [],
        "time_range": {"kind": "relative", "last": "24h"},
        "filters": [{"field": "source_bytes", "op": "gt", "value": 1000}],
        "limit": 10, "explanation": "x",
        "chart": {"type": "bar", "x": "tong_byte", "y": ["tong_byte"]},
    })
    c = compile_ir(ir, get_catalog(), NOW, tenant="acme")
    where = c.sql.upper().split("WHERE")[1]
    assert "SOURCE_BYTES >" in where.split("GROUP BY")[0].split("HAVING")[0]
    assert not any("HAVING" in n for n in c.notes)
