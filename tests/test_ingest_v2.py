"""Nâng cấp module nạp dữ liệu v2 — docs/plan_ingestion_v2.md.

Mỗi nhóm test ứng với một bước B0..B4. Log mẫu viết theo đúng định dạng thật
của từng hãng (FortiGate, rsyslog, Sysmon, CloudTrail, log4j).
"""

from __future__ import annotations

import datetime as dt
import json

import pytest

from app.data.mapping import detect, engine, spec


def _rule(**kw) -> spec.MappingRule:
    base = {"id": "t", "parse": {"format": "jsonl"},
            "map": {"timestamp": {"from": "ts", "parse": "iso8601"}},
            "event_id": {"fields": ["timestamp"]}}
    base.update(kw)
    return spec.MappingRule.model_validate(base)


def _ts(**extra):
    return {"timestamp": {"from": "ts", "parse": "iso8601"}, **extra}


# ══════════════════════════════════════════════════════════════════════
# B0 — JSON lồng nhau phải được trải phẳng LÚC NẠP, không chỉ lúc dò
# ══════════════════════════════════════════════════════════════════════
SURICATA = {"ts": "2026-03-07T03:05:12Z", "src_ip": "203.0.113.45",
            "alert": {"signature": "ET SCAN WPScan", "severity": 2},
            "http": {"hostname": "acme.vn", "headers": [{"n": "a"}]}}


def test_truong_long_nhau_anh_xa_duoc_khi_nap():
    r = _rule(map=_ts(rule_name={"from": "alert.signature"},
                      url_domain={"from": "http.hostname"}))
    rows, _, _ = engine.run_records(r, [SURICATA])
    assert rows[0]["rule_name"] == "ET SCAN WPScan"
    assert rows[0]["url_domain"] == "acme.vn"


def test_extra_fields_la_json_hop_le_khong_phai_repr_python():
    rows, _, _ = engine.run_records(_rule(), [SURICATA])
    ex = rows[0]["extra_fields"]
    assert ex["alert.severity"] == "2"
    assert json.loads(ex["http.headers"]) == [{"n": "a"}]
    assert not any(v.startswith("{'") for v in ex.values())


def test_buoc_do_va_buoc_nap_cung_ten_truong():
    det = detect.detect(json.dumps(SURICATA))
    ten_do = {f.name for f in det.fields}
    rows, _, _ = engine.run_records(_rule(extra_fields={"mode": "rest"}), [SURICATA])
    ten_nap = set(rows[0]["extra_fields"]) | {"ts"}
    assert ten_do == ten_nap


def test_long_sau_hon_3_cap():
    rec = {"ts": "2026-01-01T00:00:00Z",
           "requestParameters": {"a": {"b": {"c": {"d": "sau"}}}}}
    r = _rule(map=_ts(file_path={"from": "requestParameters.a.b.c.d"}))
    rows, _, _ = engine.run_records(r, [rec])
    assert rows[0]["file_path"] == "sau"


# ══════════════════════════════════════════════════════════════════════
# B1 — IP: IPv4-mapped về IPv4, IPv6 không mất
# B12 — cột IP là IPv6: IPv6 nằm ngay ở source_ip (trước đây NULL), kể cả khi
# mẫu cũ còn ghi `type: ipv4`.
# ══════════════════════════════════════════════════════════════════════
@pytest.mark.parametrize("raw,v4,addr", [
    ("10.0.0.5", "10.0.0.5", "10.0.0.5"),
    ("::ffff:10.0.0.6", "10.0.0.6", "10.0.0.6"),
    ("2001:DB8::1", "2001:db8::1", "2001:db8::1"),
    ("[2001:db8::2]", "2001:db8::2", "2001:db8::2"),
    ("fe80::1%eth0", "fe80::1", "fe80::1"),
    ("khong-phai-ip", None, ""),
])
def test_ip(raw, v4, addr):
    r = _rule(map=_ts(source_ip={"from": "ip", "type": "ipv4"}))
    rows, _, st = engine.run_records(r, [{"ts": "2026-01-01T00:00:00Z", "ip": raw}])
    assert rows[0]["source_ip"] == v4
    assert rows[0]["source_address"] == addr


def test_ipv6_khong_dem_la_loi_ep_kieu():
    r = _rule(map=_ts(destination_ip={"from": "ip", "type": "ipv4"}))
    _, _, st = engine.run_records(r, [{"ts": "2026-01-01T00:00:00Z", "ip": "::1"}])
    assert st.cast_failures == {}
    assert st.ipv6 == {"destination_ip": 1}


# ══════════════════════════════════════════════════════════════════════
# B2 — giờ: strptime, múi giờ, auto, sửa năm syslog
# ══════════════════════════════════════════════════════════════════════
def _one_ts(value, **spec_kw):
    r = _rule(map={"timestamp": {"from": "ts", **spec_kw}})
    rows, unparsed, _ = engine.run_records(r, [{"ts": value}], year_hint=2026)
    if not rows:
        # Không đọc được giờ -> bản ghi vào "không bóc được", không nạp.
        assert unparsed and "không đọc được thời gian" in unparsed[0][1]
        return None
    return rows[0]["timestamp"]


def test_strptime_va_mui_gio_vn():
    t = _one_ts("2026-11-21 10:00:00", parse="%Y-%m-%d %H:%M:%S",
                timezone="Asia/Ho_Chi_Minh")
    assert t == dt.datetime(2026, 11, 21, 3, 0, tzinfo=dt.timezone.utc)


def test_mui_gio_khong_de_len_gio_da_co_mui():
    t = _one_ts("2026-11-21T10:00:00+07:00", parse="iso8601", timezone="+09:00")
    assert t.hour == 3


@pytest.mark.parametrize("value", [
    "Nov 21 2026 10:00:00",          # Cisco ASA
    "2026/11/21 10:00:00",
    "21-Nov-2026 10:00:00",
    "11/21/2026 10:00:00 AM",
    "2026-11-21T10:00:00,000",       # log4j
])
def test_auto_doc_duoc_dang_pho_bien(value):
    t = _one_ts(value, parse="auto")
    assert t == dt.datetime(2026, 11, 21, 10, 0, tzinfo=dt.timezone.utc)


def test_auto_tu_choi_ngay_thang_mo_ho():
    # 01/02/2026: 1/2 hay 2/1? Đoán sai thì không ai biết -> phải khai strptime.
    assert _one_ts("01/02/2026 10:00:00", parse="auto") is None


def test_syslog_thang_12_khong_nhay_sang_tuong_lai():
    from app.data.mapping.timeparse import parse_time
    now = dt.datetime.now(dt.timezone.utc)
    future = now + dt.timedelta(days=40)
    t = parse_time(future.strftime("%b %d %H:%M:%S"), "syslog_bsd", now.year)
    assert t is not None and t <= now + dt.timedelta(days=1)


def test_parse_sai_bao_loi_luc_doc_quy_tac():
    with pytest.raises(Exception, match="định dạng giờ"):
        _rule(map={"timestamp": {"from": "ts", "parse": "kieu_la"}})
    with pytest.raises(Exception, match="múi giờ"):
        _rule(map={"timestamp": {"from": "ts", "parse": "iso8601",
                                 "timezone": "Sao/Hoa"}})


def test_do_dinh_dang_de_xuat_strptime_va_ban_nhap_doc_lai_duoc():
    text = "\n".join(json.dumps({"ts": f"2026/11/21 10:00:0{i}", "user": "a"})
                     for i in range(5))
    det = detect.detect(text)
    y = detect.draft_yaml(det, "nguon_x")
    assert '"%Y/%m/%d %H:%M:%S"' in y
    import yaml
    spec.MappingRule.model_validate(yaml.safe_load(y.replace('"TODO"', '"network"')))


# ══════════════════════════════════════════════════════════════════════
# B3 — derive
# ══════════════════════════════════════════════════════════════════════
def test_derive_kv_tach_hashes_sysmon():
    r = _rule(derive=[{"from": "Hashes", "kv": {"pair_sep": ","},
                       "prefix": "hash."}],
              map=_ts(file_hash_sha256={"from": "hash.SHA256"}))
    rec = {"ts": "2026-01-01T00:00:00Z",
           "Hashes": "SHA1=AA,MD5=BB,SHA256=CC,IMPHASH=DD"}
    rows, _, _ = engine.run_records(r, [rec])
    assert rows[0]["file_hash_sha256"] == "CC"
    ex = rows[0]["extra_fields"]
    assert ex["hash.MD5"] == "BB" and "Hashes" not in ex


def test_derive_regex_va_json():
    r = _rule(derive=[{"from": "msg", "regex": r"user=(?P<msg_user>\S+)"},
                      {"from": "detail", "json": True, "prefix": "d."}],
              map=_ts(user_name={"from": "msg_user"},
                      process_name={"from": "d.proc.name"}))
    rec = {"ts": "2026-01-01T00:00:00Z", "msg": "login failed user=bob",
           "detail": json.dumps({"proc": {"name": "sshd"}})}
    rows, _, _ = engine.run_records(r, [rec])
    assert rows[0]["user_name"] == "bob"
    assert rows[0]["process_name"] == "sshd"


def test_derive_khong_de_truong_da_co():
    r = _rule(derive=[{"from": "msg", "kv": {}}],
              map=_ts(user_name={"from": "user"}))
    rec = {"ts": "2026-01-01T00:00:00Z", "user": "goc", "msg": "user=gia"}
    rows, _, _ = engine.run_records(r, [rec])
    assert rows[0]["user_name"] == "goc"


def test_derive_hong_thi_giu_truong_nguon_trong_extra():
    r = _rule(derive=[{"from": "msg", "regex": r"user=(?P<u>\S+)"}])
    rows, _, _ = engine.run_records(
        r, [{"ts": "2026-01-01T00:00:00Z", "msg": "khong co gi"}])
    assert rows[0]["extra_fields"]["msg"] == "khong co gi"


def test_derive_regex_phai_co_nhom_ten():
    with pytest.raises(Exception, match="nhóm có tên"):
        _rule(derive=[{"from": "msg", "regex": r"user=(\S+)"}])


# ══════════════════════════════════════════════════════════════════════
# B4 — mẫu text mới, kv_line, multiline
# ══════════════════════════════════════════════════════════════════════
FORTIGATE = [
    'date=2026-11-21 time=10:00:0%d devname="FGT 60F" devid=FGT60F logid="0000000013" '
    'type="traffic" subtype="forward" level="notice" srcip=10.0.0.%d srcport=5000%d '
    'dstip=8.8.8.8 dstport=53 proto=17 action="accept" msg="allowed by policy"' % (i, i, i)
    for i in range(5)
]


def test_fortigate_kv_line_do_va_nap_khop_nhau():
    det = detect.detect("\n".join(FORTIGATE))
    assert det.pattern_name == "kv_line"
    names = {f.name for f in det.fields}
    assert {"srcip", "dstport", "devname", "msg"} <= names
    devname = next(f for f in det.fields if f.name == "devname")
    assert devname.samples[0] == "FGT 60F"

    r = spec.MappingRule.model_validate({
        "id": "fgt",
        "parse": {"format": "text",
                  "patterns": [{"name": "kv_line", "regex": det.pattern_regex}],
                  "kv_fields": det.kv_fields, "kv_sep": det.kv_sep},
        "map": {"timestamp": {"concat": ["date", "' '", "time"],
                              "parse": "%Y-%m-%d %H:%M:%S", "timezone": "+07:00"},
                "source_ip": {"from": "srcip", "type": "ipv4"},
                "observer_host": {"from": "devname"},
                "event_action": {"from": "action"}},
        "event_id": {"fields": ["timestamp", "source_ip"]}})
    rows, unparsed, st = engine.run_text(r, FORTIGATE)
    assert not unparsed and st.parse_rate == 1.0
    assert rows[0]["observer_host"] == "FGT 60F"
    assert rows[0]["event_action"] == "accept"
    assert rows[0]["timestamp"].hour == 3


def test_syslog_rfc5424():
    lines = ['<34>1 2026-11-21T10:00:0%dZ mail su 123 ID47 '
             '[exampleSDID@32473 iut="3"] su root failed for lonvick' % i
             for i in range(3)]
    det = detect.detect("\n".join(lines))
    assert det.pattern_name == "syslog_rfc5424"
    f = {x.name: x for x in det.fields}
    assert f["host"].samples[0] == "mail" and f["program"].samples[0] == "su"
    assert f["msg"].samples[0].startswith("su root failed")


def test_syslog_iso_va_msg_co_kv_sinh_derive():
    lines = ["2026-11-21T10:00:0%d+07:00 web01 sshd[99]: pam_unix(sshd:auth): "
             "authentication failure; logname= uid=0 rhost=203.0.113.%d user=root"
             % (i, i) for i in range(3)]
    det = detect.detect("\n".join(lines))
    assert det.pattern_name == "syslog_iso"
    assert det.derive_kv_from == "msg"
    y = detect.draft_yaml(det, "ssh_iso")
    assert "derive:" in y

    import yaml
    data = yaml.safe_load(y.replace('"TODO"', '"endpoint"'))
    data["map"]["source_ip"] = {"from": "rhost", "type": "ipv4"}
    r = spec.MappingRule.model_validate(data)
    rows, unparsed, _ = engine.run_text(r, lines)
    assert not unparsed
    assert rows[1]["source_ip"] == "203.0.113.1"


def test_syslog_co_pri_dau_dong():
    lines = ["<38>Nov 21 10:00:0%d host1 sshd[1]: Accepted password for a" % i
             for i in range(3)]
    assert detect.detect("\n".join(lines)).pattern_name == "syslog_bsd"


JAVA = """2026-11-21 10:00:00,001 ERROR [main] App - boom
java.lang.NullPointerException: x
\tat com.acme.A.run(A.java:10)
\tat com.acme.Main.main(Main.java:5)
2026-11-21 10:00:01,002 INFO [main] App - ok
""".splitlines()


def test_multiline_gop_stack_trace():
    r = spec.MappingRule.model_validate({
        "id": "java",
        "parse": {"format": "text",
                  "multiline": {"start": r"^\d{4}-\d{2}-\d{2} "},
                  "patterns": [{"name": "log4j", "regex":
                                r"^(?P<ts>\S+ \S+) (?P<level>\w+) \[(?P<th>[^\]]+)\] (?P<msg>.*)$"}]},
        "map": {"timestamp": {"from": "ts", "parse": "auto"},
                "rule_severity": {"from": "level"},
                "message": {"from": "msg"}},
        "event_id": {"fields": ["timestamp"]}})
    rows, unparsed, st = engine.run_text(r, JAVA)
    assert len(rows) == 2 and not unparsed
    assert "Main.java:5" in rows[0]["message"]
    assert rows[1]["rule_severity"] == "INFO"


# ══════════════════════════════════════════════════════════════════════
# B5 — đường web: phân tích -> build-yaml -> nạp phải khớp với bước dò
# ══════════════════════════════════════════════════════════════════════
def _web_yaml(det, source_key, mapping):
    """Làm đúng việc giao diện làm: gửi kết quả dò + bảng ánh xạ lên build-yaml."""
    from app.api import routes_mapping as rm

    req = rm.BuildRequest(
        source_key=source_key,
        format=det.format if det.format in ("jsonl", "csv", "tsv", "xml") else "text",
        pattern_name=det.pattern_name or "mau_1",
        regex=det.pattern_regex or "" if det.format == "text" else "",
        delimiter=det.delimiter, kv_fields=det.kv_fields, kv_sep=det.kv_sep,
        derive_kv_from=det.derive_kv_from,
        fields=[rm.FieldMap(source_field=s, target_column=t, **kw)
                for s, (t, kw) in mapping.items()])
    y = rm.build_yaml(req, user=None)["yaml"]
    import yaml
    return spec.MappingRule.model_validate(yaml.safe_load(y))


def _run(rule, text):
    from app.data import pipeline
    rows, unparsed, st = pipeline.map_rows(rule, text.splitlines(), "acme")
    return rows, unparsed


def test_web_cef_bung_truong_mo_rong():
    text = open("datasets/raw/_samples/sample_cef.log", encoding="utf-8").read()
    det = detect.detect(text)
    rule = _web_yaml(det, "cef_web", {
        "syslog_ts": ("timestamp", {"parse": det.fields[0].samples and
                                    detect.guess_time_format(det.fields[0].samples)}),
        "src": ("source_ip", {"cast": "ipv4"}),
        "dpt": ("destination_port", {"cast": "uint16"})})
    rows, unparsed = _run(rule, text)
    assert rows and not unparsed
    assert all(r["source_ip"] for r in rows)
    assert any(r["destination_port"] for r in rows)


def test_web_csv_khong_con_bi_gui_thanh_text():
    text = open("datasets/raw/_samples/sample_auth_events.csv", encoding="utf-8").read()
    det = detect.detect(text)
    assert det.format == "csv"
    ts = next(f for f in det.fields if f.suggested_column == "timestamp")
    rule = _web_yaml(det, "csv_web", {
        ts.name: ("timestamp", {"parse": detect.guess_time_format(ts.samples)})})
    assert rule.parse.format == "csv"
    rows, _ = _run(rule, text)
    assert len(rows) >= 10 and all(r["timestamp"] for r in rows)


def test_web_xml_windows():
    text = open("datasets/raw/_samples/sample_windows_events.xml", encoding="utf-8").read()
    det = detect.detect(text)
    rule = _web_yaml(det, "xml_web", {
        "TimeCreated.SystemTime": ("timestamp", {"parse": "iso8601"}),
        "TargetUserName": ("user_name", {}),
        "IpAddress": ("source_ip", {"cast": "ipv4"})})
    assert rule.parse.format == "xml"
    from app.data import pipeline
    rows, _, _ = pipeline.map_rows(rule, text.splitlines(), "acme")
    assert rows and all(r["user_name"] for r in rows)


def test_web_fortigate_mui_gio_strptime():
    det = detect.detect("\n".join(FORTIGATE))
    rule = _web_yaml(det, "fgt_web", {
        "time": ("timestamp", {"parse": "%H:%M:%S", "timezone": "Asia/Ho_Chi_Minh"}),
        "srcip": ("source_ip", {"cast": "ipv4"}),
        "devname": ("observer_host", {})})
    rows, unparsed = _run(rule, "\n".join(FORTIGATE))
    assert not unparsed and rows[0]["observer_host"] == "FGT 60F"
    assert rows[0]["source_ip"] == "10.0.0.0"


def test_web_strptime_sai_la_loi_400_khong_phai_500():
    from fastapi import HTTPException

    from app.api import routes_mapping as rm
    req = rm.BuildRequest(source_key="x_sai", format="jsonl", fields=[
        rm.FieldMap(source_field="ts", target_column="timestamp", parse="kieu_la")])
    with pytest.raises(HTTPException) as e:
        rm.build_yaml(req, user=None)
    assert e.value.status_code == 400


def test_cot_co_kieu_tu_ep_khi_yaml_khong_khai_type():
    # YAML sinh từ giao diện không có `type:` — trước đây chuỗi đi thẳng vào
    # cột IPv4/UInt16, và một IPv6 làm hỏng cả mẻ INSERT.
    r = _rule(map={"timestamp": {"from": "ts"},
                   "source_ip": {"from": "ip"},
                   "destination_port": {"from": "p"}})
    rows, _, _ = engine.run_records(
        r, [{"ts": "2026-01-01T00:00:00Z", "ip": "2001:db8::1", "p": "443"}])
    assert isinstance(rows[0]["timestamp"], dt.datetime)
    assert rows[0]["source_ip"] == "2001:db8::1"           # B12: cột IPv6
    assert rows[0]["source_address"] == "2001:db8::1"
    assert rows[0]["destination_port"] == 443


def test_dong_khong_doc_duoc_gio_khong_chan_ca_file():
    r = _rule(quality=[{"check": "parse_rate", "threshold": 0.5}])
    recs = [{"ts": "2026-01-01T00:00:0%d" % i} for i in range(9)] + [{"ts": "rác"}]
    rows, unparsed, st = engine.run_records(r, recs)
    assert len(rows) == 9 and len(unparsed) == 1
    assert st.no_timestamp == 1 and st.parse_rate == 0.9
    from app.data import quality
    res = quality.run_checks(r, rows, st.parse_rate)
    assert all(c.passed for c in res)
