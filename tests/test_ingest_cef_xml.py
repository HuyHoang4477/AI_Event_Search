"""T4: CEF, LEEF, Windows Event XML — dò -> YAML nháp -> ánh xạ ra cột chuẩn."""
import datetime as dt

import pytest
import yaml

from app.data import pipeline
from app.data.mapping import detect, engine, spec

CEF = ("Mar  7 03:05:12 fw01 CEF:0|Sec|Threat|1.0|100|Port scan|5|"
       "src=10.0.0.1 dst=10.0.0.2 spt=4444 dpt=80 msg=Scan from host\n"
       "Mar  7 03:05:13 fw01 CEF:0|Sec|Threat|1.0|101|Brute|7|"
       "src=10.0.0.5 dst=10.0.0.2 spt=4445 dpt=22 msg=Many failures\n")
LEEF = ("LEEF:1.0|Vendor|Prod|1.0|login_fail|devTime=1709780712000\tsrc=10.0.0.1\t"
        "dst=10.0.0.2\tusrName=bob\n"
        "LEEF:1.0|Vendor|Prod|1.0|login_ok|devTime=1709780713000\tsrc=10.0.0.3\t"
        "dst=10.0.0.2\tusrName=amy\n")
EVT = """<Events>
<Event xmlns="http://schemas.microsoft.com/win/2004/08/events/event"><System>
<Provider Name="Microsoft-Windows-Security-Auditing"/><EventID>4625</EventID>
<TimeCreated SystemTime="2026-03-07T03:05:12.1234567Z"/><Computer>DC-01</Computer></System>
<EventData><Data Name="TargetUserName">bob</Data><Data Name="IpAddress">203.0.113.45</Data>
</EventData></Event>
<Event xmlns="http://schemas.microsoft.com/win/2004/08/events/event"><System>
<EventID>4624</EventID><TimeCreated SystemTime="2026-03-07T03:06:12Z"/>
<Computer>DC-01</Computer></System><EventData><Data Name="TargetUserName">bob</Data>
<Data Name="IpAddress">203.0.113.45</Data></EventData></Event>
</Events>"""


def _run(text):
    det = detect.detect(text)
    y = detect.draft_yaml(det, "thu_t4").replace(
        '"TODO — mô tả nguồn log này"', "x").replace(
        'event_category: {const: "TODO"}', "event_category: {const: network}")
    rule = spec.MappingRule.model_validate(yaml.safe_load(y))
    rows, unp, st = pipeline.map_rows(rule, text.splitlines(), "acme", 2026)
    return det, rows, unp, st


def test_expand_kv_cef_gia_tri_co_dau_cach_va_thoat_nghia():
    d = engine.expand_kv("src=10.0.0.1 msg=Failed login for bob act=a\\=b spt=4444")
    assert d == {"src": "10.0.0.1", "msg": "Failed login for bob",
                 "act": "a=b", "spt": "4444"}


def test_expand_kv_leef_tach_bang_tab():
    assert engine.expand_kv("src=1.1.1.1\tusrName=bob", "\\t") == {
        "src": "1.1.1.1", "usrName": "bob"}


def test_cef_co_header_syslog():
    det, rows, unp, st = _run(CEF)
    assert det.pattern_name == "cef" and det.kv_fields == ["ext"]
    assert len(rows) == 2 and not unp and st.parse_rate == 1.0
    r = rows[0]
    assert r["source_ip"] == "10.0.0.1" and r["destination_port"] == 80
    assert r["rule_name"] == "Port scan" and r["observer_vendor"] == "Sec"
    assert r["timestamp"] == dt.datetime(2026, 3, 7, 3, 5, 12, tzinfo=dt.timezone.utc)
    assert "ext" not in r["extra_fields"] and "msg" not in r["extra_fields"]


def test_cef_khong_header_syslog_van_nhan_ra():
    text = ("CEF:0|Sec|Threat|1.0|100|Port scan|5|rt=1709780712000 src=10.0.0.1\n"
            "CEF:0|Sec|Threat|1.0|101|Brute|7|rt=1709780713000 src=10.0.0.5\n")
    det, rows, _, _ = _run(text)
    assert det.pattern_name == "cef" and len(rows) == 2
    assert rows[0]["timestamp"] == dt.datetime.fromtimestamp(1709780712, dt.timezone.utc)


def test_leef_va_epoch_ms():
    det, rows, _, _ = _run(LEEF)
    assert det.pattern_name == "leef" and det.kv_sep == "\\t"
    assert rows[0]["user_name"] == "bob" and rows[0]["event_code"] == "login_fail"
    assert rows[0]["timestamp"] == dt.datetime.fromtimestamp(1709780712, dt.timezone.utc)


def test_windows_event_xml_nhieu_dong_va_luat_4624_4625():
    det, rows, unp, _ = _run(EVT)
    assert det.format == "xml" and len(rows) == 2 and not unp
    assert [r["event_outcome"] for r in rows] == ["failure", "success"]
    assert rows[0]["user_name"] == "bob" and rows[0]["source_ip"] == "203.0.113.45"
    assert rows[0]["host_name"] == "DC-01"
    assert all(r["event_category"] == "authentication" for r in rows)


def test_xml_mau_bi_cat_giua_chung_chi_mat_su_kien_cuoi():
    cut = EVT[: EVT.rindex("<Event")] + "<Event><System><EventID>46"
    assert len(engine.xml_records(cut)) == 1


def test_xml_tu_choi_doctype_entity():
    evil = '<!DOCTYPE x [<!ENTITY a "aaaa">]><Event><System><EventID>1</EventID></System></Event>'
    with pytest.raises(engine.MappingError):
        engine.xml_records(evil)


def test_chon_truong_dien_nhieu_nhat_khi_nhieu_ung_vien_cho_mot_cot():
    # `rt` chỉ có ở 1/3 dòng, `syslog_ts` đủ 3/3 -> cột timestamp phải lấy syslog_ts.
    text = ("Mar  7 03:05:12 fw CEF:0|S|T|1|1|n|1|rt=1709780712000 src=1.1.1.1\n"
            "Mar  7 03:05:13 fw CEF:0|S|T|1|2|n|1|src=1.1.1.2\n"
            "Mar  7 03:05:14 fw CEF:0|S|T|1|3|n|1|src=1.1.1.3\n")
    y = detect.draft_yaml(detect.detect(text), "x")
    assert "timestamp: {from: syslog_ts" in y
