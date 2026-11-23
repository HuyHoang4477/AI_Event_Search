"""B10 — tự suy ra cách bóc log text chưa có mẫu (app/data/mapping/infer.py)
và AI cải thiện có kiểm chứng (/api/mapping/infer-pattern)."""

from __future__ import annotations

import re

import pytest
import yaml

from app.data import pipeline
from app.data.mapping import detect, infer, spec

JAVA = open("datasets/raw/_v2_test/app_java.log", encoding="utf-8").read()

PYLOG = """2026-11-21 09:00:00,123 - auth.service - INFO - login ok user=alice ip=10.0.0.5
2026-11-21 09:00:02,500 - auth.service - WARNING - login failed user=admin ip=185.220.101.3
2026-11-21 09:00:03,010 - db.pool - ERROR - connection reset by peer
2026-11-21 09:00:04,999 - auth.service - WARNING - login failed user=root ip=185.220.101.3
"""

NGINX = """2026/11/21 09:00:00 [error] 1234#1234: *5 open() "/var/www/html/wp-login.php" failed, client: 203.0.113.9
2026/11/21 09:00:01 [error] 1234#1234: *6 open() "/var/www/html/.env" failed, client: 203.0.113.9
2026/11/21 09:00:05 [warn] 1235#1235: *7 an upstream response is buffered, client: 10.0.0.8
"""

SYSLOG_APP = """Nov 21 09:00:00 web-01 myapp[311]: payment declined order=88 amount=120000
Nov 21 09:00:01 web-01 myapp[311]: payment ok order=89 amount=50000
Nov 21 09:00:02 web-02 cron[12]: job backup finished in 31s
"""


def _fields(text):
    r = infer.infer(text.splitlines())
    assert r is not None
    return r, infer.records(r, text.splitlines())


def test_java_nhieu_dong_va_khong_hoc_thuoc_mau():
    r, recs = _fields(JAVA)
    assert r.multiline_start and r.events == 3 and r.match_rate == 1.0
    assert recs[1]["level"] == "ERROR" and "LoginController.java:41" in recs[1]["msg"]
    assert recs[0]["user"] == "alice"                    # k=v trong msg được bóc
    # Logger khác với mẫu vẫn phải khớp — tên logger là TRƯỜNG, không phải chữ cố định.
    assert re.match(r.regex, "2026-11-21 10:00:00,001 WARN  [main] org.x.Other - hi", re.DOTALL)


def test_python_logging_va_nginx_va_syslog_ung_dung():
    _, recs = _fields(PYLOG)
    assert recs[2] | {} and recs[2]["logger"] == "db.pool" and recs[2]["level"] == "ERROR"
    _, recs = _fields(NGINX)
    assert recs[0]["level"] == "error"                   # [error] là mức log
    r, recs = _fields(SYSLOG_APP)
    assert recs[0]["host"] == "web-01" and recs[0]["program"] == "myapp"
    assert recs[0]["amount"] == "120000" and r.time_format == "syslog_bsd"


def test_khong_co_gio_thi_khong_doan_bua():
    assert infer.infer(["hello world", "this is not a log", "nothing here"]) is None


def test_buoc_do_dung_suy_luan_va_ban_nhap_nap_duoc():
    det = detect.detect(JAVA)
    assert det.pattern_name == detect.INFERRED and det.multiline_start
    y = detect.draft_yaml(det, "app_java").replace('"TODO"', '"endpoint"')
    rule = spec.MappingRule.model_validate(yaml.safe_load(y))
    assert rule.parse.multiline is not None
    rows, unparsed, st = pipeline.map_rows(rule, JAVA.splitlines(), "acme")
    assert len(rows) == 3 and not unparsed
    assert all(r["timestamp"] for r in rows)
    # Stack trace nằm trọn trong MỘT sự kiện, không thành dòng rời.
    assert "LoginController.java:41" in rows[1]["message"]


def test_iso_kv_bat_tat_ca_nhuong_cho_suy_luan():
    # Trước đây mẫu "giờ ISO + phần còn lại" nuốt mọi log ISO -> mất level/logger.
    det = detect.detect(PYLOG)
    assert det.pattern_name == detect.INFERRED
    assert {"ts", "logger", "level", "msg"} <= {f.name for f in det.fields}


def test_duong_web_build_yaml_mang_theo_multiline():
    from app.api import routes_mapping as rm

    det = detect.detect(JAVA)
    req = rm.BuildRequest(
        source_key="app_java", format="text", pattern_name=det.pattern_name,
        regex=det.pattern_regex, multiline_start=det.multiline_start,
        derive_kv_from=det.derive_kv_from,
        fields=[rm.FieldMap(source_field="ts", target_column="timestamp", parse="auto"),
                rm.FieldMap(source_field="level", target_column="rule_severity"),
                rm.FieldMap(source_field="user", target_column="user_name")])
    rule = spec.MappingRule.model_validate(yaml.safe_load(rm.build_yaml(req, user=None)["yaml"]))
    rows, unparsed, _ = pipeline.map_rows(rule, JAVA.splitlines(), "acme")
    assert len(rows) == 3 and not unparsed and rows[1]["user_name"] == "admin"


# ══════════════════════════════════════════════════════════════════════
# AI cải thiện — kết quả của AI phải qua kiểm chứng
# ══════════════════════════════════════════════════════════════════════
class _User:
    tenant_id = "acme"


def _fake_ai(monkeypatch, regex, multiline=None):
    from app.api import routes_mapping as rm

    class Res:
        provider, model, attempts, latency_ms, repair_log = "fake", "fake", 1, 1, []

        def __init__(self):
            self.parsed = rm.DeXuatRegex(regex=regex, multiline_start=multiline,
                                         notes="đặt tên lại")

    class Provider:
        def structured(self, msgs, model):
            return Res()

    import app.llm.registry as reg
    monkeypatch.setattr(reg, "build_provider", lambda *a, **k: Provider())


def _call(text, use_ai):
    from app.api import routes_mapping as rm
    return rm.infer_pattern(rm.InferRequest(sample_text=text, use_ai=use_ai), user=_User())


def test_khong_ai_tra_ban_tu_suy_ra():
    d = _call(PYLOG, use_ai=False)
    assert d["used_ai"] is False and d["pattern_name"] == detect.INFERRED
    assert any(f["name"] == "logger" for f in d["fields"])


def test_ai_tot_duoc_nhan(monkeypatch):
    good = (r"^(?P<ts>\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2},\d+) - (?P<component>\S+) - "
            r"(?P<severity>\w+) - (?P<msg>.*)$")
    _fake_ai(monkeypatch, good)
    d = _call(PYLOG, use_ai=True)
    assert d["used_ai"] is True and d["ai_rejected"] is None
    assert {"component", "severity"} <= {f["name"] for f in d["fields"]}


@pytest.mark.parametrize("bad,why", [
    (r"^(?P<ts>(\d+-?)+) (?P<msg>.*)$", "lồng nhau"),
    (r"^(?P<ts>\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2},\d+) - (?P<c>auth\.service) - (?P<msg>.*)$", "chỉ khớp"),
    (r"^(?P<a>\S+) (?P<b>.*)$", "thời gian"),
    (r"^(?P<ts>[", "biên dịch"),
])
def test_ai_sai_bi_loai_va_giu_ban_nhap(monkeypatch, bad, why):
    _fake_ai(monkeypatch, bad)
    d = _call(PYLOG, use_ai=True)
    assert d["used_ai"] is False and why in d["ai_rejected"]
    assert any(f["name"] == "logger" for f in d["fields"])      # vẫn là bản nháp
