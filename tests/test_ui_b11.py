"""B11 — derive / multiline / fallback / ghép trường làm được TỪ GIAO DIỆN.

Đi đúng đường của trang /ingest: dò -> (derive, multiline) -> /preview-fields
-> bảng ánh xạ (concat_with, fallback) -> /build-yaml -> nạp. Kiểm rằng trường
người dùng THẤY ở bước xem trước chính là trường có giá trị lúc nạp.
"""

from __future__ import annotations

import datetime as dt
import json

import pytest
import yaml
from fastapi import HTTPException

from app.api import routes_mapping as rm
from app.data import pipeline
from app.data.mapping import detect, spec


class _U:
    tenant_id = "acme"


def _build(det_payload, fields, derive=(), **kw):
    req = rm.BuildRequest(
        source_key="nguon_b11",
        format=det_payload["format"] if det_payload["format"] in ("jsonl", "csv", "tsv", "xml") else "text",
        pattern_name=det_payload.get("pattern_name") or "mau_1",
        regex=(det_payload.get("pattern_regex") or "") if det_payload["format"] == "text" else "",
        delimiter=det_payload.get("delimiter"), kv_fields=det_payload.get("kv_fields") or [],
        kv_sep=det_payload.get("kv_sep"), multiline_start=det_payload.get("multiline_start"),
        derive=list(derive), fields=[rm.FieldMap(**f) for f in fields], **kw)
    y = rm.build_yaml(req, user=None)["yaml"]
    return spec.MappingRule.model_validate(yaml.safe_load(y)), y


def _preview(text, det_payload, derive=(), multiline=None):
    return rm.preview_fields(rm.PreviewRequest(
        sample_text=text,
        format=det_payload["format"] if det_payload["format"] in ("jsonl", "csv", "tsv", "xml") else "text",
        pattern_name=det_payload.get("pattern_name") or "mau_1",
        regex=(det_payload.get("pattern_regex") or "") if det_payload["format"] == "text" else "",
        kv_fields=det_payload.get("kv_fields") or [], kv_sep=det_payload.get("kv_sep"),
        multiline_start=multiline if multiline is not None else det_payload.get("multiline_start"),
        derive=list(derive)), user=_U())


FGT = open("datasets/raw/_v2_test/fortigate.log", encoding="utf-8").read()


def test_ghep_date_time_va_nguon_du_phong():
    det = detect.detection_payload(detect.detect(FGT))
    rule, y = _build(det, [
        {"source_field": "date", "target_column": "timestamp", "concat_with": ["time"],
         "parse": "%Y-%m-%d %H:%M:%S", "timezone": "Asia/Ho_Chi_Minh"},
        # traffic có srcip; dòng VPN không có srcip mà có remip
        {"source_field": "srcip", "target_column": "source_ip", "fallback": ["remip"]},
    ])
    assert "concat:" in y and "fallback:" in y
    rows, unparsed, _ = pipeline.map_rows(rule, FGT.splitlines(), "acme")
    assert not unparsed
    assert rows[0]["timestamp"] == dt.datetime(2026, 11, 21, 2, 0, 10, tzinfo=dt.timezone.utc)
    vpn = [r for r in rows if r["source_address"] == "198.51.100.77"]
    assert vpn, "dòng VPN phải lấy IP từ remip"


SYSMON = "\n".join(json.dumps(x) for x in [
    {"@timestamp": "2026-11-21T02:00:00Z", "winlog": {"event_data": {
        "Hashes": "MD5=AA11,SHA256=BBCC", "User": "CORP\\bob", "Image": "C:\\x\\cmd.exe"}}},
    {"@timestamp": "2026-11-21T02:00:01Z", "winlog": {"event_data": {
        "Hashes": "SHA256=DDEE", "User": "CORP\\eve", "Image": "C:\\x\\ps.exe"}}},
])


def test_derive_tren_giao_dien_hien_truong_moi_va_nap_dung():
    det = detect.detection_payload(detect.detect(SYSMON))
    steps = [{"from": "winlog.event_data.", "unprefix": True},
             {"from": "Hashes", "kv": {"pair_sep": ","}, "prefix": "hash."},
             {"from": "User", "regex": r"^(?P<dom>[^\\]+)\\"}]
    pv = _preview(SYSMON, det, steps)
    names = {f["name"] for f in pv["fields"]}
    assert {"hash.SHA256", "dom", "Image", "User"} <= names
    # Trường nguồn đã được tách thì không gợi ý ánh xạ nguyên khối.
    hashes = next(f for f in pv["fields"] if f["name"] == "winlog.event_data.Hashes")
    assert hashes["suggested_column"] is None

    rule, _ = _build(pv, [
        {"source_field": "@timestamp", "target_column": "timestamp", "parse": "iso8601"},
        {"source_field": "hash.SHA256", "target_column": "file_hash_sha256"},
        {"source_field": "dom", "target_column": "user_domain"},
        {"source_field": "User", "target_column": "user_name", "transform": ["strip_domain"]},
    ], derive=steps)
    rows, unparsed, _ = pipeline.map_rows(rule, SYSMON.splitlines(), "acme")
    assert not unparsed
    assert [r["file_hash_sha256"] for r in rows] == ["BBCC", "DDEE"]
    assert rows[0]["user_domain"] == "CORP" and rows[1]["user_name"] == "eve"


JAVA = open("datasets/raw/_v2_test/app_java.log", encoding="utf-8").read()


def test_multiline_dat_tren_giao_dien():
    det = detect.detection_payload(detect.detect(JAVA))
    # Người dùng xoá multiline -> mỗi dòng stack trace thành dòng rác
    pv_tat = _preview(JAVA, det, multiline="")
    assert pv_tat["match_rate"] < 1.0
    pv = _preview(JAVA, det, [{"from": "msg", "kv": {}}])
    assert pv["match_rate"] == 1.0 and {"user", "ip"} <= {f["name"] for f in pv["fields"]}
    rule, _ = _build(pv, [
        {"source_field": "ts", "target_column": "timestamp", "parse": "auto"},
        {"source_field": "user", "target_column": "user_name"},
        {"source_field": "ip", "target_column": "source_ip"},
    ], derive=[{"from": "msg", "kv": {}}])
    rows, unparsed, _ = pipeline.map_rows(rule, JAVA.splitlines(), "acme")
    assert len(rows) == 3 and not unparsed
    assert rows[1]["user_name"] == "admin" and rows[1]["source_ip"] == "185.220.101.3"


def test_derive_dieu_kien_when():
    text = "\n".join(json.dumps(x) for x in [
        {"ts": "2026-11-21T02:00:00Z", "EventID": "4688", "ProcessId": "0x10"},
        {"ts": "2026-11-21T02:00:01Z", "EventID": "4624", "ProcessId": "0x20"}])
    det = detect.detection_payload(detect.detect(text))
    steps = [{"from": "ProcessId", "when": "EventID == 4688", "regex": r"^(?P<parent_pid>\S+)$"}]
    rule, _ = _build(det, [
        {"source_field": "ts", "target_column": "timestamp", "parse": "iso8601"},
        {"source_field": "parent_pid", "target_column": "process_parent_pid"}], derive=steps)
    rows, _, _ = pipeline.map_rows(rule, text.splitlines(), "acme")
    assert rows[0]["process_parent_pid"] == 16 and rows[1]["process_parent_pid"] is None


@pytest.mark.parametrize("bad", [
    {"from": "x", "regex": "(sai"},
    {"from": "x", "regex": r"user=(\S+)"},          # không có nhóm tên
    {"from": "x"},                                  # không có phép nào
    {"from": "x", "kv": {}, "json": True},          # hai phép
])
def test_derive_sai_la_loi_400_ro_rang(bad):
    det = detect.detection_payload(detect.detect(SYSMON))
    with pytest.raises(HTTPException) as e:
        _build(det, [{"source_field": "@timestamp", "target_column": "timestamp",
                      "parse": "iso8601"}], derive=[bad])
    assert e.value.status_code == 400 and "bước derive 1" in e.value.detail
    with pytest.raises(HTTPException) as e:
        _preview(SYSMON, det, [bad])
    assert e.value.status_code == 400
