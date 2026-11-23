"""B13 — mẫu auditd, IIS, Nginx, Entra ID, Office 365, Okta, Kubernetes, mã ASA mới.

Log viết tay theo đúng định dạng thật (không chép file test của Elastic —
Elastic License 2.0). Đo trên log thật: scripts/ecs_accuracy.py.
"""

from __future__ import annotations

import datetime as dt
import json

from app.data import pipeline
from app.data.mapping import engine, templates

UTC = dt.timezone.utc


def _run(key, text):
    rule = next(r for k, r, _ in templates._load_all() if k == key)
    rows, unparsed, st = pipeline.map_rows(rule, engine.split_lines(text.strip()), "acme")
    return rows, unparsed


def test_split_lines_khong_cat_o_ky_tu_dieu_khien():
    # auditd enriched ngăn phần thô / làm giàu bằng \x1d — splitlines() cắt đôi.
    line = "type=ADD_USER msg=audit(1.0:1): res=success'\x1dUID=\"root\""
    assert engine.split_lines(line + "\n" + line) == [line, line]
    assert len((line + "\n" + line).splitlines()) == 4


AUDIT = """type=USER_LOGIN msg=audit(1763690400.123:501): pid=900 uid=0 auid=1000 ses=3 msg='op=login acct="alice" exe="/usr/sbin/sshd" hostname=? addr=203.0.113.45 terminal=ssh res=failed'
type=ADD_USER msg=audit(1763690401.000:502): pid=901 uid=0 auid=1000 ses=3 msg='op=add-user id=1005 exe="/usr/sbin/useradd" hostname=web-01 addr=? terminal=pts/0 res=success'\x1dUID="root" AUID="alice"
type=SYSCALL msg=audit(1763690402.000:503): arch=c000003e syscall=59 success=yes exit=0 ppid=900 pid=902 auid=1000 uid=0 comm="nc" exe="/usr/bin/nc.openbsd" key="exec"
"""


def test_auditd():
    rows, unparsed = _run("linux_auditd", AUDIT)
    assert len(rows) == 3 and not unparsed
    login, add, sc = rows
    assert login["event_category"] == "authentication" and login["event_outcome"] == "failure"
    assert login["user_name"] == "alice" and login["source_ip"] == "203.0.113.45"
    assert login["timestamp"] == dt.datetime(2025, 11, 21, 2, 0, 0, 123000, tzinfo=UTC)
    # bản enriched: \x1d không cắt đôi bản ghi; AUID="alice" là người thực hiện
    assert add["event_category"] == "iam" and add["host_name"] == "web-01"
    assert add["user_name"] == "alice"
    assert sc["process_name"] == "nc" and sc["process_parent_pid"] == 900
    assert sc["event_outcome"] == "success"


IIS = """#Software: Microsoft Internet Information Services 10.0
#Fields: date time s-ip cs-method cs-uri-stem cs-uri-query s-port cs-username c-ip cs(User-Agent) cs(Referer) sc-status sc-substatus sc-win32-status time-taken
2026-11-21 02:00:00 10.0.0.10 GET /owa/auth/logon.aspx url=%2fowa 443 - 203.0.113.45 Mozilla/5.0+(Windows+NT+10.0) - 200 0 0 15
2026-11-21 02:00:01 W3SVC1 EXCH-01 10.0.0.10 POST /EWS/Exchange.asmx - 443 CORP\\bob 198.51.100.7 HTTP/1.1 Microsoft+Office/16.0 - - mail.acme.vn 401 1 2148074254 0 0 31 113.161.5.20 50000
"""


def test_iis_bo_dong_chu_thich_va_nhieu_bo_cuc():
    rows, unparsed = _run("iis_w3c", IIS)
    assert len(rows) == 2 and not unparsed           # dòng # không tính là lỗi
    a, b = rows
    assert a["user_agent"] == "Mozilla/5.0 (Windows NT 10.0)"
    assert a["source_ip"] == "203.0.113.45" and a["event_outcome"] == "success"
    assert b["host_name"] == "exch-01" and b["user_name"] == "bob" and b["user_domain"] == "CORP"
    assert b["url_domain"] == "mail.acme.vn" and b["http_response_status_code"] == 401


NGINX = """10.0.0.2, 10.0.0.1, 113.161.5.20 - - [21/Nov/2026:09:00:00 +0700] "GET /wp-login.php HTTP/1.1" 404 153 "-" "WPScan v3.8.22"
"203.0.113.45, 10.0.0.1" 10.0.0.5 - - [21/Nov/2026:09:00:01 +0700] "GET /.env?x=1 HTTP/1.1" 403 0 "-" "curl/8.0"
"""


def test_nginx_ip_cong_cong_dau_tien():
    rows, unparsed = _run("nginx_access", NGINX)
    assert not unparsed
    # IP công cộng, không phải proxy nội bộ. (Dải TEST-NET 198.51.100.x / 203.0.113.x
    # không được Python coi là công cộng — nên dùng một IP thật ở đây.)
    assert rows[0]["source_ip"] == "113.161.5.20"
    assert rows[1]["source_ip"] == "203.0.113.45"     # X-Forwarded-For đầu dòng
    assert rows[1]["url_path"] == "/.env" and rows[1]["url_query"] == "x=1"
    assert rows[0]["timestamp"] == dt.datetime(2026, 11, 21, 2, 0, tzinfo=UTC)


def test_entra_event_hub_va_graph_api():
    hub = {"time": "2026-11-21T02:00:00Z", "category": "SignInLogs",
           "operationName": "Sign-in activity", "callerIpAddress": "198.51.100.7",
           "properties": {"createdDateTime": "2026-11-21T02:00:00.5Z",
                          "userPrincipalName": "Alice@Acme.onmicrosoft.com",
                          "ipAddress": "198.51.100.7", "appDisplayName": "Office 365",
                          "status": {"errorCode": 50126, "failureReason": "Invalid username or password"},
                          "location": {"countryOrRegion": "RU"}}}
    graph = {"createdDateTime": "2026-11-21T02:01:00Z", "userPrincipalName": "bob@acme.vn",
             "ipAddress": "14.232.1.9", "status": {"errorCode": 0}}
    rows, unparsed = _run("entra_signin", json.dumps(hub) + "\n" + json.dumps(graph))
    assert not unparsed
    a, b = rows
    assert a["event_outcome"] == "failure" and a["auth_failure_reason"] == "bad_password"
    assert a["user_name"] == "alice@acme.onmicrosoft.com" and a["enrich_geo_country_iso"] == "RU"
    assert b["event_outcome"] == "success" and b["user_domain"] == "acme.vn"


def test_o365_api_va_ban_boc_event_original():
    rec = {"CreationTime": "2026-11-21T02:00:00", "Operation": "New-InboxRule",
           "Workload": "Exchange", "RecordType": 1, "ResultStatus": "True",
           "UserId": "bob@acme.onmicrosoft.com", "ClientIP": "[2001:db8::5]:443"}
    login = {"CreationTime": "2026-11-21T02:01:00", "Operation": "UserLoginFailed",
             "Workload": "AzureActiveDirectory", "UserId": "eve@acme.onmicrosoft.com",
             "ClientIP": "198.51.100.7:51515",
             "ExtendedProperties": [{"Name": "UserAgent", "Value": "python-requests/2.31"}]}
    wrapped = {"event": {"original": json.dumps(login)}}
    rows, unparsed = _run("o365_audit", json.dumps(rec) + "\n" + json.dumps(wrapped))
    assert not unparsed
    rule, fail = rows
    assert rule["event_category"] == "email" and rule["user_name"] == "bob"
    assert rule["source_ip"] == "2001:db8::5" and rule["source_address"] == "2001:db8::5"
    assert fail["event_category"] == "authentication" and fail["event_outcome"] == "failure"
    assert fail["source_ip"] == "198.51.100.7" and fail["user_agent"] == "python-requests/2.31"


def test_okta():
    ev = {"published": "2026-11-21T02:00:00.000Z", "eventType": "user.session.start",
          "actor": {"alternateId": "Bob@Acme.vn"}, "client": {"ipAddress": "198.51.100.7",
          "userAgent": {"rawUserAgent": "Mozilla/5.0"}},
          "outcome": {"result": "FAILURE", "reason": "INVALID_CREDENTIALS"},
          "displayMessage": "User login to Okta"}
    pol = {"published": "2026-11-21T02:00:01.000Z", "eventType": "policy.evaluate_sign_on",
           "actor": {"alternateId": "bob@acme.vn"}, "outcome": {"result": "ALLOW"}}
    rows, unparsed = _run("okta_system", json.dumps(ev) + "\n" + json.dumps(pol))
    assert not unparsed
    assert rows[0]["event_category"] == "session" and rows[0]["auth_failure_reason"] == "bad_password"
    assert rows[0]["user_name"] == "bob@acme.vn"
    assert rows[1]["event_category"] == "authentication" and rows[1]["event_outcome"] == "success"


def test_k8s_ban_goc_va_aks():
    native = {"kind": "Event", "apiVersion": "audit.k8s.io/v1", "verb": "create",
              "requestURI": "/apis/rbac.authorization.k8s.io/v1/clusterrolebindings",
              "user": {"username": "eve"}, "sourceIPs": ["198.51.100.7"],
              "objectRef": {"resource": "clusterrolebindings"},
              "responseStatus": {"code": 201},
              "requestReceivedTimestamp": "2026-11-21T02:00:00.000000Z"}
    aks = {"category": "kube-audit", "time": "2026-11-21T02:00:01Z",
           "properties": {"log": json.dumps({**native, "verb": "get",
                                             "objectRef": {"resource": "secrets"},
                                             "responseStatus": {"code": 403},
                                             "annotations": {"authorization.k8s.io/decision": "forbid"}})}}
    rows, unparsed = _run("k8s_audit", json.dumps(native) + "\n" + json.dumps(aks))
    assert not unparsed
    crb, sec = rows
    assert crb["event_category"] == "iam" and crb["event_outcome"] == "success"
    assert crb["source_ip"] == "198.51.100.7" and crb["user_name"] == "eve"
    assert sec["event_outcome"] == "failure" and sec["http_response_status_code"] == 403


ASA_MOI = """Nov 21 2026 09:00:00 asa01 : %ASA-4-710003: TCP access denied by ACL from 198.51.100.9/51515 to outside:203.0.113.1/22
Nov 21 2026 09:00:01 asa01 : %ASA-6-113015: AAA user authentication Rejected : reason = Invalid password : local database : user = admin : user IP = 198.51.100.9
Nov 21 2026 09:00:03 asa01 : %ASA-5-111010: User 'netops', running 'CLI' from IP 10.0.0.8, executed 'no logging enable'
Nov 21 2026 09:00:04 asa01 : %ASA-4-400013: IDS:2003 ICMP redirect from 198.51.100.9 to 10.0.0.1 on interface outside
"""


def test_asa_ma_moi():
    rows, unparsed = _run("cisco_asa", ASA_MOI)
    assert not unparsed
    deny, aaa, cmd, ids = rows
    assert deny["event_outcome"] == "failure" and deny["destination_port"] == 22
    assert aaa["user_name"] == "admin" and aaa["event_outcome"] == "failure"
    # tắt ghi log trên tường lửa (T1562) — phải thấy được lệnh
    assert cmd["process_command_line"] == "no logging enable" and cmd["user_name"] == "netops"
    assert ids["event_category"] == "intrusion_detection" and ids["rule_name"] == "ICMP redirect"


def test_nhan_dien_mau_moi():
    for key, text in [("linux_auditd", AUDIT), ("iis_w3c", IIS), ("okta_system", None)]:
        if text is None:
            continue
        assert templates.match(text.strip())[0]["key"] == key
