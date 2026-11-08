"""API collector: dedupe khi gửi lại, tạm dừng, mapping cũ, kiểu dữ liệu, lỗi không bị xoá."""
import contextlib
import pathlib

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api import routes_collectors as rc
from app.data import pipeline
from app.data.mapping import spec
import yaml

YAML = (pathlib.Path(__file__).resolve().parents[1] / "mappings/sources/sshd_auth.yaml"
        ).read_text(encoding="utf-8")
HDR = {"Authorization": "Bearer tok"}
LINES = [
    '2026-03-07T03:12:41+00:00 mail sshd[24189]: Failed password for invalid user admin '
    f'from 203.0.113.45 port {41928 + i} ssh2 aes_raw_ts="Mar  7 03:12:41"'
    for i in range(3)]


class FakeResult:
    def __init__(self, rows):
        self.result_rows = rows


class FakeCH:
    def __init__(self):
        self.ids, self.inserts = set(), []

    def command(self, sql):
        pass

    def insert(self, table, rows, column_names=None):
        self.inserts.append((table, len(rows)))
        if table == "soc.event_raw":
            self.ids.update(r[0] for r in rows)

    def query(self, sql):
        return FakeResult([[i] for i in self.ids if f"'{i}'" in sql])


@pytest.fixture
def env(monkeypatch):
    ch = FakeCH()
    row = {"id": 1, "tenant_id": "acme", "source_id": 1, "status": "active",
           "collector_key": "mail-01", "source_key": "sshd_auth",
           "yaml_content": YAML}
    state = {"row": row, "sql": []}
    monkeypatch.setattr(rc, "fetch_one", lambda *a, **k: state["row"])

    class Conn:
        def execute(self, sql, params=None):
            state["sql"].append(sql)

    @contextlib.contextmanager
    def connection():
        yield Conn()

    monkeypatch.setattr(rc, "connection", connection)
    monkeypatch.setattr(pipeline, "admin_client", lambda *a, **k: ch)
    app = FastAPI()
    app.include_router(rc.router)
    return TestClient(app), ch, state


def test_gui_lai_cung_lo_khong_nhan_doi(env):
    client, ch, _ = env
    a = client.post("/api/collectors/batch", headers=HDR, json={"events": LINES})
    assert a.status_code == 200 and a.json()["accepted"] == 3
    b = client.post("/api/collectors/batch", headers=HDR, json={"events": LINES})
    assert b.status_code == 200
    assert b.json()["accepted"] == 0 and b.json()["duplicates"] == 3
    assert [n for t, n in ch.inserts if t == "soc.event_raw"] == [3]    # chỉ ghi một lần


def test_mapping_cu_bi_tu_choi(env):
    client, _, state = env
    state["row"] = {**state["row"], "yaml_content": YAML.replace("version: 2", "version: 1", 1)}
    r = client.post("/api/collectors/batch", headers=HDR, json={"events": LINES})
    assert r.status_code == 409


def test_paused_bi_chan_va_token_sai(env):
    client, _, state = env
    state["row"] = {**state["row"], "status": "paused"}
    assert client.post("/api/collectors/heartbeat", headers=HDR, json={}).status_code == 403
    state["row"] = None
    assert client.post("/api/collectors/heartbeat", headers=HDR, json={}).status_code == 401
    assert client.post("/api/collectors/heartbeat", json={}).status_code == 401


def test_kieu_events_sai_tra_422(env):
    client, _, _ = env
    r = client.post("/api/collectors/batch", headers=HDR, json={"events": [{"a": 1}]})
    assert r.status_code == 422


def test_heartbeat_khong_xoa_last_error(env):
    client, _, state = env
    assert client.post("/api/collectors/heartbeat", headers=HDR,
                       json={"agent_version": "0.2.0"}).status_code == 200
    sql = state["sql"][-1].replace(" ", "")
    assert "last_error=''" not in sql and "last_error=CASE" in sql


def test_mapping_moi_bat_timestamp_utc_va_giu_raw():
    rule = spec.MappingRule.model_validate(yaml.safe_load(YAML))
    rows, unparsed, _ = pipeline.map_rows(rule, LINES[:1], "acme", 2026)
    assert not unparsed and rows[0]["timestamp"].isoformat() == "2026-03-07T03:12:41+00:00"
    assert rows[0]["extra_fields"]["sshd.raw_ts"] == "Mar  7 03:12:41"
    # định dạng syslog cũ (nạp file tay) vẫn chạy
    old = "Mar  7 03:12:41 mail sshd[1]: Failed password for bob from 1.2.3.4 port 5 ssh2"
    rows, unparsed, _ = pipeline.map_rows(rule, [old], "acme", 2026)
    assert not unparsed and rows[0]["timestamp"].year == 2026


def test_winsec_ma_chu_thuong_va_dau_gach_cua_windows_that():
    """Windows thật: SubStatus chữ thường, TargetUserName '-' ở màn hình khoá."""
    w = yaml.safe_load((pathlib.Path(__file__).resolve().parents[1]
                        / "mappings/sources/winsec_logon.yaml").read_text(encoding="utf-8"))
    rule = spec.MappingRule.model_validate(w)
    evs = [
        {"EventCode": "4625", "TimeCreated": "2026-11-08T12:19:22.0771389Z", "Computer": "PC",
         "TargetUserName": "-", "TargetDomainName": "-", "LogonType": "2", "IpAddress": "127.0.0.1",
         "SubStatus": "0xc000006a", "AuthenticationPackageName": "Negotiate", "ProcessName": "-"},
        {"EventCode": "4625", "TimeCreated": "2026-11-08T12:19:23Z", "Computer": "PC",
         "TargetUserName": "Bob", "SubStatus": "0xC0000064"},
    ]
    rows, unparsed, _ = pipeline.map_rows(rule, evs, "acme", 2026)
    assert not unparsed
    assert rows[0]["user_name"] == "" and rows[0]["auth_failure_reason"] == "bad_password"
    assert rows[0]["user_domain"] == "" and rows[0]["process_name"] == ""
    assert rows[1]["user_name"] == "bob" and rows[1]["auth_failure_reason"] == "unknown_user"
