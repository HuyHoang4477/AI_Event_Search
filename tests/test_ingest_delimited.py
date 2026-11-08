"""CSV/TSV/Zeek: dò -> YAML nháp -> ánh xạ (trước đây báo `parse_line không dùng
được cho format 'csv'`)."""
import datetime as dt
import pathlib

import yaml

from app.data import pipeline
from app.data.mapping import detect, engine, spec

RAW = pathlib.Path(__file__).resolve().parents[1] / "datasets" / "raw"


def _rule(text: str):
    det = detect.detect(text)
    y = detect.draft_yaml(det, "thu_nghiem")
    y = y.replace('"TODO — mô tả nguồn log này"', "x").replace(
        'event_category: {const: "TODO"}', "event_category: {const: authentication}")
    return det, spec.MappingRule.model_validate(yaml.safe_load(y))


def _run(text: str):
    det, rule = _rule(text)
    rows, unparsed, st = pipeline.map_rows(rule, text.splitlines(), "acme", 2026)
    return det, rows, unparsed, st


CSV = ("ts,src_ip,dst_ip,user,action\n"
       "2026-03-07T03:05:12Z,10.0.0.1,10.0.0.2,bob,login\n"
       "2026-03-07T03:05:13Z,10.0.0.3,10.0.0.2,amy,logout\n")


def test_csv_don_gian():
    det, rows, unp, st = _run(CSV)
    assert det.format == "csv" and det.delimiter == ","
    assert len(rows) == 2 and not unp and st.parse_rate == 1.0
    assert rows[0]["source_ip"] == "10.0.0.1" and rows[0]["user_name"] == "bob"
    assert rows[0]["timestamp"] == dt.datetime(2026, 3, 7, 3, 5, 12, tzinfo=dt.timezone.utc)


def test_csv_ngoac_kep_chua_dau_phay_la_mot_cot():
    text = ('ts,src_ip,msg,user\n'
            '2026-03-07T03:05:12Z,10.0.0.1,"failed login, bad password",bob\n'
            '2026-03-07T03:05:13Z,10.0.0.3,"ok, fine",amy\n')
    det, rows, unp, _ = _run(text)
    assert det.format == "csv" and len(rows) == 2 and not unp
    assert rows[0]["message"] == "failed login, bad password"


def test_csv_dau_cham_phay_va_bom():
    text = "﻿ts;src_ip;user\n2026-03-07T03:05:12Z;10.0.0.1;bob\n2026-03-07T03:05:13Z;10.0.0.3;amy\n"
    det, rows, _, _ = _run(text)
    assert det.delimiter == ";" and len(rows) == 2
    assert rows[1]["user_name"] == "amy"        # BOM không dính vào tên cột đầu


def test_tsv():
    text = CSV.replace(",", "\t")
    det, rows, _, _ = _run(text)
    assert det.format == "tsv" and len(rows) == 2


def test_dong_sai_so_cot_vao_danh_sach_khong_boc_duoc_khong_mat_im_lang():
    text = CSV + "2026-03-07T03:05:14Z,10.0.0.9,onlythree\n"
    _, rows, unp, st = _run(text)
    assert len(rows) == 2 and len(unp) == 1
    assert st.total == 3 and abs(st.parse_rate - 2 / 3) < 1e-9
    assert "onlythree" in unp[0][1]


def test_zeek_conn_log_doc_tu_fields_va_epoch_thap_phan():
    text = (RAW / "zeek" / "conn.log").read_text()
    det, rows, unp, _ = _run(text)
    assert det.format == "tsv" and len(rows) >= 2 and not unp
    r = rows[0]
    assert r["source_ip"] == "10.0.0.20" and r["destination_port"] == 53
    assert r["timestamp"] == dt.datetime.fromtimestamp(1754902800, dt.timezone.utc)


def test_log_text_quen_thuoc_khong_bi_nhan_nham_la_csv():
    for rel in ("linux-auth/sample_auth.log", "apache/sample_access.log",
                "_customer_upload/firewall.log"):
        d = detect.detect((RAW / rel).read_text())
        assert d.format == "text", rel


def test_cef_khong_bi_nhan_nham_thanh_csv():
    cef = ("CEF:0|Security|Threat|1.0|100|Port scan|5|src=10.0.0.1 dst=10.0.0.2\n"
           "CEF:0|Security|Threat|1.0|101|Brute|7|src=10.0.0.5 dst=10.0.0.2\n")
    assert detect.detect(cef).format == "text"


def test_jsonl_van_la_jsonl():
    assert detect.detect('{"a":1,"b":2}\n{"a":3,"b":4}\n').format == "jsonl"


def test_uid_cua_zeek_khong_bi_doan_la_ten_nguoi_dung():
    assert detect.guess_column("uid") is None
