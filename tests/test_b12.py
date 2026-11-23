"""B12 — mở rộng bộ cột và IP kiểu IPv6 (docs/plan_ingestion_v2.md mục 13)."""

from __future__ import annotations

import datetime as dt
import ipaddress
import json
import pathlib

from app.data import ecs, schema
from app.data.mapping import engine, templates
from app.data import pipeline
from app.query import guardrail
from app.query.catalog import get_catalog
from app.query.compiler import compile_ir
from app.query.ir import QueryIR

NOW = dt.datetime(2026, 11, 22, 12, 0, tzinfo=dt.timezone.utc)
ROOT = pathlib.Path(__file__).resolve().parents[1]
MOI = ("user_target_name", "dns_question_name", "tls_server_name",
       "registry_path", "cloud_account_id", "cloud_region")


# ── Bộ cột ─────────────────────────────────────────────────────────────
def test_cot_moi_co_trong_schema_ddl_va_danh_muc_ai():
    ddl = schema.clickhouse_ddl()
    ai = {c["name"] for c in schema.llm_catalog()}
    for c in MOI:
        assert c in schema.BY_NAME and f"    {c} " in ddl
        assert c in ai, f"{c}: AI phải thấy cột mới (không còn chôn ở extra_fields)"
    # registry_path như file_path: CHỈ lọc, không gom nhóm (đường rò rỉ dữ liệu thô)
    assert schema.column("registry_path").role is schema.Role.TEXT
    schema.validate()


def test_ip_la_ipv6_va_loc_duoc_nhu_ip():
    for c in ("source_ip", "destination_ip"):
        col = schema.column(c)
        assert col.ch_type == "Nullable(IPv6)" and col.is_ip
        assert "cidr" in col.filter_ops
    assert schema.ip_sql("source_ip") == "replaceRegexpOne(toString(source_ip), '^::ffff:', '')"


def test_moi_cot_ecs_tro_toi_cot_that():
    ecs.validate()
    names = {f.name for f in ecs.FIELDS}
    for n in ("user.target.name", "dns.question.name", "tls.client.server_name",
              "registry.path", "cloud.account.id", "cloud.region"):
        assert n in names
    for f in ecs.FIELDS:
        for c in f.columns:
            assert c in schema.BY_NAME, f"{f.name} trỏ tới cột không có: {c}"


# ── Nạp: IPv6 vào thẳng cột IP ─────────────────────────────────────────
def test_mau_cu_ghi_type_ipv4_van_giu_ipv6():
    assert engine.effective_type("source_ip", "ipv4") == "ip"
    assert engine.effective_type("source_ip", "str") == "ip"
    assert engine.effective_type("destination_port", "str") == "uint16"


# ── Truy vấn: đọc / lọc IP trên cột IPv6 ───────────────────────────────
def _ir(**over):
    base = {"intent": "topn", "table": "soc_unified_events",
            "metrics": [{"agg": "count", "alias": "n"}],
            "dimensions": ["source_ip"],
            "time_range": {"kind": "relative", "last": "24h"},
            "filters": [], "limit": 10, "explanation": "x",
            "chart": {"type": "table", "x": "source_ip", "y": ["n"]}}
    base.update(over)
    return QueryIR.model_validate(base)


def _sql(**over) -> str:
    return compile_ir(_ir(**over), get_catalog(), NOW, tenant="acme").sql


def test_cot_ip_doc_ra_chu_khong_co_ffff():
    sql = _sql()
    assert "replaceRegexpOne(toString(source_ip), '^::ffff:', '')" in sql
    assert "IPv4NumToString" not in sql


def test_loc_ip_bang_toipv6_va_cidr_tren_chu():
    sql = _sql(filters=[{"field": "source_ip", "op": "eq", "value": "10.0.0.5"},
                        {"field": "destination_ip", "op": "in",
                         "value": ["2001:db8::1", "10.0.0.9"]},
                        {"field": "source_ip", "op": "cidr", "value": "10.0.0.0/8"}])
    assert "source_ip = toIPv6('10.0.0.5')" in sql
    assert "toIPv6('2001:db8::1')" in sql
    # isIPAddressInRange('::ffff:10.0.0.5', '10.0.0.0/8') = 0 — phải bỏ ::ffff: trước
    assert "isIPAddressInRange(replaceRegexpOne(toString(source_ip)" in sql


def test_guardrail_cho_qua_ham_ip_moi():
    # SQL chuyên viên sửa tay ở màn hình duyệt — đúng dạng compiler sinh ra.
    ip = "replaceRegexpOne(toString(source_ip), '^::ffff:', '')"
    sql = (f"SELECT {ip} AS ip, count() AS n FROM soc.soc_unified_events "
           f"WHERE timestamp >= now() - INTERVAL 1 DAY "
           f"AND destination_ip = toIPv6('10.0.0.9') "
           f"AND isIPAddressInRange({ip}, '10.0.0.0/8') "
           f"GROUP BY ip HAVING count() >= 5 LIMIT 10")
    r = guardrail.validate_sql(sql, {"soc.soc_unified_events", "soc_unified_events"})
    assert not r.violations, r.violations


def test_executor_quy_ipv4_mapped_ve_ipv4():
    from app.query.executor import _cell
    assert str(_cell(ipaddress.IPv6Address("::ffff:10.0.0.5"))) == "10.0.0.5"
    assert str(_cell(ipaddress.IPv6Address("2001:db8::1"))) == "2001:db8::1"
    assert _cell(None) is None and _cell(5) == 5


# ── Mẫu điền cột mới ───────────────────────────────────────────────────
def _run(key, text):
    rule = next(r for k, r, _ in templates._load_all() if k == key)
    rows, unparsed, _ = pipeline.map_rows(rule, engine.split_lines(text.strip()), "acme")
    assert not unparsed
    return rows


def _win(eid, **data):
    return json.dumps({"winlog": {"event_id": eid, "time_created": "2026-11-21T02:00:00Z",
                                  "event_data": data}})


def test_windows_nguoi_lam_va_nguoi_bi_tac_dong():
    rows = _run("windows_security", "\n".join([
        # alice thêm bob vào Domain Admins: TargetUserName là TÊN NHÓM
        _win(4732, SubjectUserName="alice", SubjectDomainName="CORP",
             TargetUserName="Domain Admins", MemberName="CN=Bob,CN=Users,DC=corp,DC=local"),
        _win(4720, SubjectUserName="alice", TargetUserName="svc_new"),
        _win(4624, TargetUserName="carol", LogonType="3", IpAddress="2001:db8::7"),
    ]))
    grp, new, logon = rows
    assert grp["user_name"] == "alice" and grp["user_target_name"] == "bob"
    assert new["user_name"] == "alice" and new["user_target_name"] == "svc_new"
    assert logon["user_name"] == "carol" and logon["user_target_name"] == ""
    assert logon["source_ip"] == "2001:db8::7"


def test_sysmon_dns_va_registry_co_cot_rieng():
    dns = {"winlog": {"event_id": 22, "time_created": "2026-11-21T02:00:00Z",
                      "event_data": {"QueryName": "x7k2p9.evil-c2.top", "Image": "C:\\a.exe"}}}
    reg = {"winlog": {"event_id": 13, "time_created": "2026-11-21T02:00:01Z",
                      "event_data": {"TargetObject": "HKLM\\SOFTWARE\\Microsoft\\Windows\\CurrentVersion\\Run\\upd",
                                     "Image": "C:\\a.exe"}}}
    d, r = _run("sysmon", json.dumps(dns) + "\n" + json.dumps(reg))
    assert d["dns_question_name"] == "x7k2p9.evil-c2.top" and d["url_domain"] == ""
    assert r["registry_path"].endswith("CurrentVersion\\Run\\upd") and r["file_path"] == ""


def test_cloudtrail_tai_khoan_vung_va_nguoi_bi_tac_dong():
    ev = {"eventTime": "2026-11-21T02:00:00Z", "eventSource": "iam.amazonaws.com",
          "eventName": "CreateAccessKey", "awsRegion": "us-east-1",
          "recipientAccountId": "123456789012", "sourceIPAddress": "2001:db8::9",
          "userIdentity": {"type": "IAMUser", "userName": "Alice", "accountId": "123456789012"},
          "requestParameters": {"userName": "Bob"},
          "tlsDetails": {"clientProvidedHostHeader": "iam.amazonaws.com"}}
    [row] = _run("aws_cloudtrail", json.dumps(ev))
    assert row["user_target_name"] == "Bob" and row["cloud_region"] == "us-east-1"
    assert row["cloud_account_id"] == "123456789012"
    assert row["tls_server_name"] == "iam.amazonaws.com"
    assert row["source_ip"] == "2001:db8::9"


def test_suricata_sni_bo_dau_cham_cuoi():
    ev = {"timestamp": "2026-11-21T02:00:00.000000+0000", "event_type": "tls",
          "src_ip": "10.0.0.5", "dest_ip": "1.1.1.1", "proto": "TCP",
          "tls": {"sni": "Api.Telegram.org."}}
    [row] = _run("suricata_eve", json.dumps(ev))
    assert row["tls_server_name"] == "api.telegram.org" and row["url_domain"] == ""


def test_auditd_tai_khoan_bi_tao():
    line = ("type=ADD_USER msg=audit(1784285181.000:1200): pid=1 uid=0 auid=1006 ses=1 "
            "msg='op=adding user id=500 exe=\"/usr/sbin/useradd\" hostname=h addr=? "
            "terminal=pts/1 res=success'\x1dUID=\"root\" AUID=\"admin\" ID=\"backdoor\"")
    [row] = _run("linux_auditd", line)
    assert row["user_target_name"] == "backdoor" and row["user_name"] == "admin"


# ── Migration ──────────────────────────────────────────────────────────
def test_migration_tach_cau_va_csdl_moi_khong_hong():
    import importlib.util
    spec = importlib.util.spec_from_file_location("m", ROOT / "scripts" / "migrate_b12.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    sql = ROOT / "database" / "clickhouse"
    st = m.statements(sql / "08_b12_columns_ipv6.sql")
    assert len(st) == 10 and all(s.startswith("ALTER TABLE") for s in st)
    gold = m.statements(sql / "04_gold.sql")
    assert sum(s.startswith("CREATE MATERIALIZED VIEW") for s in gold) == 3
    assert "IPv4" not in "".join(gold)
    # CSDL mới chạy 01→08 theo thứ tự: 06 chạy khi cột ĐÃ là IPv6, nên không
    # được gọi hàm chỉ nhận IPv4.
    assert "IPv4NumToString" not in (sql / "06_ingest_v2.sql").read_text()
