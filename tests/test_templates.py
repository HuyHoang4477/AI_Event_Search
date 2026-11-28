"""Mẫu dựng sẵn (mappings/templates/) và nhận diện mẫu khớp.

Log mẫu ở đây VIẾT TAY theo đúng định dạng thật của từng hãng — không chép
file test của elastic/integrations vào repo (giấy phép Elastic License 2.0).
Để kiểm trên log thật: scripts/fetch_vendor_samples.sh rồi
scripts/eval_templates.py (xem docs/plan_ingestion_v2.md).
"""

from __future__ import annotations

import datetime as dt
import json

import pytest

from app.data import pipeline, quality
from app.data.mapping import spec, templates

UTC = dt.timezone.utc


def _rule(key):
    return next(r for k, r, _ in templates._load_all() if k == key)


def _run(key, text):
    rule = _rule(key)
    rows, unparsed, st = pipeline.map_rows(rule, text.strip().splitlines(), "acme")
    return rule, rows, unparsed, st


def test_moi_mau_doc_duoc_va_khong_trung_id():
    files = templates.template_files()
    ids = [spec.load(f).id for f in files]
    assert len(ids) == len(set(ids))
    assert {"fortigate", "cisco_asa", "sysmon", "aws_cloudtrail"} <= set(ids)
    assert len(templates._load_all()) == len(files), "có mẫu không đọc được"


# ══════════════════════════════════════════════════════════════════════
# FortiGate
# ══════════════════════════════════════════════════════════════════════
FGT = r'''
<189>date=2026-11-21 time=09:15:02 devname="FGT-HN 60F" devid="FGT60F0001" eventtime=1763691302123456789 tz="+0700" logid="0000000013" type="traffic" subtype="forward" level="notice" vd="root" srcip=10.10.1.25 srcport=51234 srcintf="lan" dstip=203.0.113.10 dstport=3389 dstintf="wan1" proto=6 action="deny" policyid=4 service="RDP" sentbyte=0 rcvdbyte=0 msg="traffic denied"
<190>date=2026-11-21 time=09:16:00 devname="FGT-HN 60F" devid="FGT60F0001" tz="+0700" logid="0100032002" type="event" subtype="system" level="alert" vd="root" logdesc="Admin login failed" user="N/A" ui="ssh(198.51.100.7)" srcip=198.51.100.7 action="login" status="failed" msg="Administrator N/A login failed"
<185> date=2026-11-21 time=09:17:00 devname="FGT-HN 60F" eventtime=1763691420 logid="0419016384" type="utm" subtype="ips" level="alert" severity="high" srcip=2001:db8::66 dstip=10.10.1.5 dstport=80 proto=6 attack="PHP.CGI.Argument.Injection" action="dropped" msg="web_server: PHP.CGI.Argument.Injection"
date= desc="Object update request" msg="garbage without time"
'''
# Bỏ dòng rác: tỉ lệ 1/4 không đại diện cho log thật (log thật ~1/70).
FGT_OK = "\n".join(x for x in FGT.strip().splitlines() if "garbage" not in x)


def test_fortigate():
    rule, rows, unparsed, st = _run("fortigate", FGT)
    assert len(rows) == 3 and len(unparsed) == 1        # dòng rác: giữ lại, không chặn
    deny, login, ips = rows
    # eventtime nano giây thắng date+time
    assert deny["timestamp"] == dt.datetime(2025, 11, 21, 2, 15, 2, 123456, tzinfo=UTC)
    # không có eventtime -> date+time+tz
    assert login["timestamp"] == dt.datetime(2026, 11, 21, 2, 16, tzinfo=UTC)
    assert deny["observer_host"] == "FGT-HN 60F" and deny["host_name"] == ""
    assert deny["event_category"] == "network" and deny["event_outcome"] == "failure"
    assert deny["network_transport"] == "tcp" and deny["network_protocol"] == "rdp"
    assert login["event_category"] == "authentication"
    assert login["event_outcome"] == "failure"
    assert login["user_name"] == ""                      # "N/A" không thành tài khoản
    assert ips["event_category"] == "intrusion_detection"
    assert ips["rule_name"] == "PHP.CGI.Argument.Injection"
    assert ips["rule_severity"] == "high"
    assert ips["source_ip"] == "2001:db8::66" and ips["source_address"] == "2001:db8::66"


# ══════════════════════════════════════════════════════════════════════
# Cisco ASA
# ══════════════════════════════════════════════════════════════════════
ASA = r'''
Nov 21 2026 09:00:01 asa-hn-01 : %ASA-6-302013: Built outbound TCP connection 9001 for outside:203.0.113.80/443 (203.0.113.80/443) to inside:10.0.0.44/51515 (10.0.0.44/51515)
Nov 21 2026 09:00:02 asa-hn-01 : %ASA-6-302013: Built inbound TCP connection 9002 for outside:198.51.100.9/40000 (198.51.100.9/40000) to dmz:10.0.5.10/22 (10.0.5.10/22)
<166>Nov 21 2026 09:00:03: %ASA-4-106023: Deny tcp src outside:198.51.100.9/40001 dst inside:10.0.0.44/445 by access-group "outside_in" [0x0, 0x0]
Nov 21 2026 09:00:04 asa-hn-01 : %ASA-6-605004: Login denied from 198.51.100.9/52000 to outside:10.0.0.1/ssh for user "admin"
Nov 21 09:00:05 asa-hn-01 CiscoASA[1]: %ASA-6-106100: access-list inside_in permitted udp inside/10.0.0.44(5353) -> outside/8.8.8.8(53) hit-cnt 1 first hit [0x1, 0x0]
'''


def test_cisco_asa_dung_chieu_ket_noi():
    rule, rows, unparsed, st = _run("cisco_asa", ASA)
    assert not unparsed and len(rows) == 5
    outb, inb, deny, login, acl = rows
    # OUTBOUND: máy khởi tạo là bên trong — nguồn là 10.0.0.44, không phải 203.0.113.80
    assert (outb["source_ip"], outb["destination_ip"]) == ("10.0.0.44", "203.0.113.80")
    assert outb["destination_port"] == 443 and outb["network_direction"] == "outbound"
    assert (inb["source_ip"], inb["destination_port"]) == ("198.51.100.9", 22)
    assert deny["event_outcome"] == "failure" and deny["rule_name"] == "outside_in"
    assert deny["observer_host"] == ""                   # header không có tên máy
    assert login["user_name"] == "admin" and login["event_category"] == "authentication"
    assert login["event_outcome"] == "failure"
    assert acl["event_outcome"] == "success" and acl["destination_port"] == 53
    assert all(r["timestamp"].month == 11 for r in rows)  # có / không có năm


# ══════════════════════════════════════════════════════════════════════
# Sysmon — Winlogbeat và NXLog
# ══════════════════════════════════════════════════════════════════════
def test_sysmon_winlogbeat_va_nxlog():
    wlb = {"@timestamp": "2026-11-21T02:00:00.000Z",
           "winlog": {"computer_name": "PC-042.corp.local", "event_id": "1",
                      "event_data": {"Image": "C:\\Windows\\System32\\cmd.exe",
                                     "CommandLine": "cmd /c whoami",
                                     "ParentImage": "C:\\Windows\\explorer.exe",
                                     "User": "CORP\\bob", "ProcessId": "4242",
                                     "Hashes": "MD5=AA,SHA256=ABCDEF"}}}
    nx = {"EventTime": "2026-11-21 02:00:05", "Hostname": "PC-043", "EventID": 3,
          "Image": "C:\\Tools\\beacon.exe", "User": "CORP\\eve",
          "SourceIp": "fe80::1", "DestinationIp": "203.0.113.9",
          "DestinationPort": "443", "Protocol": "tcp", "Initiated": "true"}
    text = json.dumps(wlb) + "\n" + json.dumps(nx)
    _, rows, unparsed, _ = _run("sysmon", text)
    assert not unparsed
    a, b = rows
    assert a["process_name"] == "cmd.exe" and a["process_parent_name"] == "explorer.exe"
    assert a["user_name"] == "bob" and a["user_domain"] == "CORP"
    assert a["file_hash_sha256"] == "abcdef"
    assert a["event_category"] == "process" and a["event_action"] == "process_start"
    assert b["host_name"] == "pc-043" and b["event_category"] == "network"
    # Log từ chính máy: ECS dùng egress/ingress, không dùng outbound/inbound.
    assert b["destination_port"] == 443 and b["network_direction"] == "egress"
    assert b["source_ip"] == "fe80::1" and b["source_address"] == "fe80::1"


# ══════════════════════════════════════════════════════════════════════
# CloudTrail — vỏ S3 {"Records": [...]}
# ══════════════════════════════════════════════════════════════════════
def test_cloudtrail_s3():
    recs = [
        {"eventTime": "2026-11-21T01:00:00Z", "eventSource": "signin.amazonaws.com",
         "eventName": "ConsoleLogin", "eventType": "AwsConsoleSignIn",
         "sourceIPAddress": "198.51.100.7", "errorMessage": "Failed authentication",
         "userIdentity": {"type": "IAMUser", "userName": "alice", "accountId": "111"},
         "responseElements": {"ConsoleLogin": "Failure"}},
        {"eventTime": "2026-11-21T01:05:00Z", "eventSource": "cloudtrail.amazonaws.com",
         "eventName": "StopLogging", "sourceIPAddress": "ec2.amazonaws.com",
         "userIdentity": {"type": "AssumedRole", "accountId": "111",
                          "arn": "arn:aws:sts::111:assumed-role/Admin/sess",
                          "sessionContext": {"sessionIssuer": {"userName": "Admin"}}}},
    ]
    text = json.dumps({"Records": recs}, indent=2)
    _, rows, unparsed, _ = _run("aws_cloudtrail", text)
    assert len(rows) == 2 and not unparsed
    login, stop = rows
    assert login["event_category"] == "authentication"
    assert login["event_outcome"] == "failure"
    assert login["auth_failure_reason"] == "bad_password"
    assert stop["user_name"] == "Admin" and stop["event_category"] == "configuration"
    assert stop["source_ip"] is None                   # tên dịch vụ, không phải IP


# ══════════════════════════════════════════════════════════════════════
# Nhận diện mẫu khớp
# ══════════════════════════════════════════════════════════════════════
@pytest.mark.parametrize("text,key", [
    (FGT_OK, "fortigate"),
    (ASA, "cisco_asa"),
], ids=["fortigate", "cisco_asa"])
def test_nhan_dien_mau(text, key):
    m = templates.match(text.strip())
    assert m and m[0]["key"] == key and "yaml" in m[0]


def test_khong_nhan_nham_log_la():
    # Có mẫu thì nhận đúng mẫu; không có mẫu thì KHÔNG gợi ý bừa.
    suricata = open("datasets/raw/_customer_upload/suricata.json", encoding="utf-8").read()
    assert templates.match(suricata)[0]["key"] == "suricata_eve"
    cef = open("datasets/raw/_samples/sample_cef.log", encoding="utf-8").read()
    assert templates.match(cef) == []
    cron = "2026-11-21T08:00:00+07:00 web-01 cron[4100]: job started"
    assert templates.match(cron) == []


def test_nhan_dien_sshd_rsyslog_timestamp_iso():
    rsyslog = open("datasets/raw/_v2_test/rsyslog_iso.log", encoding="utf-8").read()
    assert templates.match(rsyslog)[0]["key"] == "sshd_auth"
    _, rows, unparsed, stats = _run("sshd_auth", rsyslog)
    assert not unparsed and stats.parse_rate == 1.0
    assert rows[0]["timestamp"] == dt.datetime(2026, 11, 21, 1, 0, tzinfo=UTC)
    assert rows[0]["event_outcome"] == "failure"
    assert rows[0]["user_name"] == "oracle"


def test_mau_dat_kiem_chat_luong_tren_log_mau():
    for key, text in (("fortigate", FGT_OK), ("cisco_asa", ASA)):
        rule, rows, _, st = _run(key, text)
        res = quality.run_checks(rule, rows, st.parse_rate)
        assert all(c.passed for c in res if c.severity == "error"), (key, res)


def test_doan_mau_boc_vo_json_lon():
    # File CloudTrail từ S3 lớn hơn giới hạn đoạn mẫu: trước đây cả vỏ bị bỏ,
    # đoạn mẫu thành 500 dòng đầu của JSON in thụt lề -> gãy -> không nhận ra.
    from app.api.routes_ingest import MAX_SAMPLE_CHARS, _doc_sample
    rec = {"eventTime": "2026-11-21T01:00:00Z", "eventSource": "iam.amazonaws.com",
           "eventName": "CreateUser", "sourceIPAddress": "198.51.100.7",
           "userIdentity": {"type": "IAMUser", "userName": "alice"},
           "pad": "x" * 400}
    text = json.dumps({"Records": [rec] * 200}, indent=2)
    assert len(text) > MAX_SAMPLE_CHARS
    sample = _doc_sample(text)
    lines = sample.splitlines()
    assert 1 < len(lines) < 200 and all(json.loads(x)["eventName"] == "CreateUser" for x in lines)
    assert templates.match(sample)[0]["key"] == "aws_cloudtrail"


# ══════════════════════════════════════════════════════════════════════
# B7 — Windows Security, Suricata, Zeek, Palo Alto
# ══════════════════════════════════════════════════════════════════════
def _wlb(eid, data, **extra):
    return {"@timestamp": "2026-11-21T02:00:00.000Z",
            "winlog": {"computer_name": "DC-01.corp.local", "event_id": eid,
                       "event_data": data}, **extra}


def test_windows_security_winlogbeat():
    evs = [
        _wlb("4625", {"TargetUserName": "Admin", "TargetDomainName": "CORP",
                      "IpAddress": "::ffff:203.0.113.45", "IpPort": "51515",
                      "LogonType": "3", "Status": "0xc000006d",
                      "SubStatus": "0xC0000064", "ProcessId": "0x344",
                      "ProcessName": "C:\\Windows\\System32\\lsass.exe"}),
        _wlb("4769", {"TargetUserName": "bob@CORP.LOCAL", "ServiceName": "MSSQLSvc",
                      "IpAddress": "::ffff:10.0.0.12", "Status": "0x0",
                      "TicketEncryptionType": "0x17"}),
        _wlb("4688", {"SubjectUserName": "bob", "SubjectDomainName": "CORP",
                      "TargetUserName": "-", "NewProcessName": "C:\\Windows\\System32\\cmd.exe",
                      "NewProcessId": "0x1a2b", "CommandLine": "cmd /c whoami",
                      "ParentProcessName": "C:\\Windows\\explorer.exe"}),
        _wlb("4732", {"MemberName": "CN=eve", "TargetUserName": "Administrators",
                      "SubjectUserName": "bob"}),
        _wlb("1102", {}),
    ]
    _, rows, unparsed, _ = _run("windows_security", "\n".join(json.dumps(e) for e in evs))
    assert not unparsed
    fail, tgs, proc, grp, clear = rows
    assert fail["event_outcome"] == "failure" and fail["auth_failure_reason"] == "unknown_user"
    assert fail["source_ip"] == "203.0.113.45" and fail["process_pid"] == 0x344
    assert fail["user_name"] == "admin" and fail["host_name"] == "dc-01.corp.local"
    assert tgs["event_outcome"] == "success" and tgs["event_action"] == "kerberos_service_ticket"
    # 4688: TargetUserName "-" -> người thực hiện (Subject)
    assert proc["user_name"] == "bob" and proc["process_name"] == "cmd.exe"
    assert proc["process_pid"] == 0x1a2b and proc["process_parent_name"] == "explorer.exe"
    assert grp["event_category"] == "iam" and grp["event_action"] == "group_member_added"
    # Thay đổi tài khoản: user.name là NGƯỜI THỰC HIỆN (ECS), không phải nhóm.
    assert grp["user_name"] == "bob"
    assert clear["event_action"] == "audit_log_cleared"
    # bản có tiền tố không bị lặp lại trong extra_fields
    assert not any(k.startswith("win.winlog.event_data.") for k in fail["extra_fields"])


def test_windows_security_doc_ca_xml_event_viewer():
    text = open("datasets/raw/_samples/sample_windows_events.xml", encoding="utf-8").read()
    _, rows, unparsed, _ = _run("windows_security", text)
    assert len(rows) == 6 and not unparsed
    assert {r["event_code"] for r in rows} == {"4624", "4625"}
    assert all(r["host_name"] and r["timestamp"] for r in rows)


SURICATA = [
    {"timestamp": "2026-11-21T02:00:00.123456+0000", "event_type": "alert",
     "src_ip": "203.0.113.9", "src_port": 4444, "dest_ip": "10.0.0.5", "dest_port": 80,
     "proto": "TCP", "app_proto": "http", "in_iface": "eth0",
     "alert": {"action": "blocked", "signature_id": 2010935, "severity": 1,
               "signature": "ET SCAN Suspicious inbound to MSSQL port 1433"},
     "http": {"hostname": "acme.vn", "url": "/admin", "http_method": "get", "status": 403}},
    {"timestamp": "2026-11-21T02:00:01+0000", "event_type": "dns",
     "src_ip": "10.0.0.5", "src_port": 5353, "dest_ip": "10.0.0.1", "dest_port": 53,
     "proto": "UDP", "dns": {"type": "query", "rrname": "evil.example"}},
]


def test_suricata_eve():
    _, rows, unparsed, _ = _run("suricata_eve", "\n".join(json.dumps(e) for e in SURICATA))
    assert not unparsed
    alert, dns = rows
    assert alert["event_kind"] == "alert" and alert["event_category"] == "intrusion_detection"
    assert alert["rule_severity"] == "high"            # severity 1 = CAO
    assert alert["event_outcome"] == "failure" and alert["http_method"] == "GET"
    assert alert["http_response_status_code"] == 403
    assert dns["dns_question_name"] == "evil.example" and dns["url_domain"] == "" and dns["network_transport"] == "udp"


def test_zeek_json():
    conn = {"ts": 1763690400.25, "uid": "C1", "id.orig_h": "10.0.0.5", "id.orig_p": 50000,
            "id.resp_h": "203.0.113.9", "id.resp_p": 445, "proto": "tcp",
            "conn_state": "S0", "local_orig": True, "local_resp": False}
    dns = {"ts": 1763690401.0, "uid": "C2", "id.orig_h": "10.0.0.5", "id.orig_p": 5353,
           "id.resp_h": "10.0.0.1", "id.resp_p": 53, "proto": "udp", "query": "evil.example"}
    _, rows, unparsed, _ = _run("zeek_json", json.dumps(conn) + "\n" + json.dumps(dns))
    assert not unparsed
    c, d = rows
    assert c["network_connection_state"] == "S0" and c["event_action"] == "conn"
    assert c["network_direction"] == "outbound" and c["destination_port"] == 445
    assert c["timestamp"] == dt.datetime(2025, 11, 21, 2, 0, 0, 250000, tzinfo=UTC)
    assert d["event_action"] == "dns" and d["dns_question_name"] == "evil.example"


PANOS = r'''
<14>Nov 21 09:00:00 pa-hn-01 1,2026/11/21 09:00:00,0123456789,TRAFFIC,end,1,2026/11/21 08:59:58,10.0.0.5,203.0.113.9,0.0.0.0,0.0.0.0,allow-web,corp\bob,,ssl,vsys1,trust,untrust,ethernet1/2,ethernet1/1,fwd,2026/11/21 09:00:00,1001,1,51515,443,0,0,0x19,tcp,allow,5000,1200,3800,20,2026/11/21 08:59:50,8,any,0,1,0x0,10.0.0.0-10.255.255.255,Vietnam,0,9,11,tcp-fin
<14>Nov 21 09:00:05 pa-hn-01 1,2026/11/21 09:00:05,0123456789,THREAT,vulnerability,1,2026/11/21 09:00:04,203.0.113.9,10.0.0.5,0.0.0.0,0.0.0.0,inbound,,,web-browsing,vsys1,untrust,trust,ethernet1/1,ethernet1/2,fwd,2026/11/21 09:00:05,1002,1,4444,80,0,0,0x0,tcp,reset-both,"/cgi-bin/x.php?a=1,2",PHP CGI Argument Injection(54321),any,critical,server-to-client,7,0x0,US,10.0.0.0-10.255.255.255,0,text/html
'''


def test_paloalto_csv_theo_vi_tri():
    _, rows, unparsed, _ = _run("paloalto", PANOS)
    assert not unparsed
    tr, th = rows
    assert tr["source_ip"] == "10.0.0.5" and tr["destination_port"] == 443
    assert tr["user_name"] == "bob" and tr["observer_host"] == "pa-hn-01"
    assert tr["source_bytes"] == 1200 and tr["destination_bytes"] == 3800
    assert tr["event_outcome"] == "success" and tr["event_category"] == "network"
    # URL chứa dấu phẩy trong ngoặc kép — CSV thật, không tách theo dấu phẩy
    assert th["url_path"] == "/cgi-bin/x.php?a=1,2"
    # rule.name = chính sách khớp (như Elastic); tên mối đe doạ ở message.
    assert th["rule_name"] == "inbound" and th["event_code"] == "54321"
    assert th["message"] == "PHP CGI Argument Injection"
    assert th["rule_severity"] == "critical" and th["event_outcome"] == "failure"


@pytest.mark.parametrize("key,text", [
    ("suricata_eve", "\n".join(json.dumps(e) for e in SURICATA)),
    ("paloalto", PANOS.strip()),
], ids=["suricata", "paloalto"])
def test_nhan_dien_mau_b7(key, text):
    assert templates.match(text)[0]["key"] == key


# ══════════════════════════════════════════════════════════════════════
# .evtx — thư viện python-evtx là tuỳ chọn
# ══════════════════════════════════════════════════════════════════════
def test_evtx_chua_cai_thu_vien_bao_loi_ro(monkeypatch):
    import builtins

    from app.data import upload
    real_import = builtins.__import__

    def no_evtx(name, *a, **k):
        if name.startswith("Evtx"):
            raise ImportError(name)
        return real_import(name, *a, **k)

    monkeypatch.setattr(builtins, "__import__", no_evtx)
    with pytest.raises(upload.UploadError, match="python-evtx"):
        upload.read_upload(upload.EVTX_MAGIC + b"\x00" * 100)


def test_evtx_chuyen_sang_xml_roi_di_duong_windows_security(monkeypatch):
    import sys
    import types

    from app.data import upload
    xml = ('<Event xmlns="http://schemas.microsoft.com/win/2004/08/events/event"><System>'
           '<EventID>4625</EventID><TimeCreated SystemTime="2026-11-21T02:00:00.000Z"/>'
           '<Computer>WS-07</Computer></System><EventData>'
           '<Data Name="TargetUserName">alice</Data><Data Name="IpAddress">198.51.100.7</Data>'
           '<Data Name="SubStatus">0xc000006a</Data></EventData></Event>')

    class Rec:
        def __init__(self, ok=True):
            self.ok = ok

        def xml(self):
            if not self.ok:
                raise ValueError("hỏng")
            return xml

    class Chunk:
        def records(self):
            return [Rec(), Rec(), Rec(ok=False)]

    class FileHeader:
        def __init__(self, buf, off):
            assert buf.startswith(upload.EVTX_MAGIC)

        def chunks(self):
            return [Chunk()]

    mod = types.ModuleType("Evtx.Evtx")
    mod.FileHeader = FileHeader
    monkeypatch.setitem(sys.modules, "Evtx", types.ModuleType("Evtx"))
    monkeypatch.setitem(sys.modules, "Evtx.Evtx", mod)

    dec = upload.read_upload(upload.EVTX_MAGIC + b"\x00" * 100)
    assert dec.encoding == "evtx"
    assert any("2 sự kiện" in n for n in dec.notes)
    assert any("1 bản ghi hỏng" in n for n in dec.notes)

    from app.data.mapping import detect
    assert detect.detect(dec.text).format == "xml"
    _, rows, unparsed, _ = _run("windows_security", dec.text)
    assert len(rows) == 2 and not unparsed
    assert rows[0]["user_name"] == "alice" and rows[0]["auth_failure_reason"] == "bad_password"
    assert templates.match(dec.text)[0]["key"] == "windows_security"
