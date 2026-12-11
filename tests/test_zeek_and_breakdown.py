"""Unit tests for Task 1 (Zeek conn.log collector) and Task 2 (auth scope breakdown)."""
from __future__ import annotations

import pathlib
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest
import yaml
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api import routes_collectors
from app.api.deps import CurrentUser, current_user
from app.data import pipeline
from app.data.mapping import spec
from app.query.executor import QueryError
from collector import agent, zeek
from collector.common import Backfill, Config

ROOT = pathlib.Path(__file__).resolve().parents[1]
ZEEK_HEADER = (
    r"#separator \x09" + "\n"
    "#set_separator\t,\n"
    "#empty_field\t(empty)\n"
    "#unset_field\t-\n"
    "#path\tconn\n"
    "#fields\tts\tuid\tid.orig_h\tid.orig_p\tid.resp_h\tid.resp_p\tproto\tservice\tduration\torig_bytes\tresp_bytes\tconn_state\torig_pkts\torig_ip_bytes\tresp_pkts\tresp_ip_bytes\n"
    "#types\ttime\tstring\taddr\tport\taddr\tport\tenum\tstring\tinterval\tcount\tcount\tstring\tcount\tcount\tcount\tcount\n"
)


def _cfg(log_file: pathlib.Path) -> Config:
    return Config(
        url="http://localhost:8000",
        token="tok",
        source="zeek_conn",
        state_dir=log_file.parent / "state",
        zeek_log_file=log_file,
        backfill=Backfill(None),
    )


def test_zeek_doc_tsv_incremental_va_bo_dong_do_dang(tmp_path):
    log = tmp_path / "conn.log"
    line1 = "1754902800.000000\tC1\t10.0.0.10\t51234\t10.0.0.20\t22\ttcp\t-\t-\t0\t0\tS0\t1\t60\t0\t0\n"
    partial = "1754902801.000000\tC2\t10.0.0.10\t51235"  # chưa có \n
    log.write_text(ZEEK_HEADER + line1 + partial, encoding="utf-8")

    src = zeek.ZeekConnSource()
    c1 = src.read({"backfill": {"done": True}}, _cfg(log), limit=100)
    assert len(c1.items) == 2  # #fields + 1 dòng hoàn chỉnh
    assert c1.items[0].startswith("#fields")
    assert "C1" in c1.items[1]

    # Lần đọc tiếp theo khi chưa có dòng mới hoàn chỉnh -> 0 dòng
    c2 = src.read({**c1.tail, "backfill": {"done": True}}, _cfg(log), limit=100)
    assert c2.items == []

    # Hoàn tất dòng dở dang -> đọc đúng dòng C2, không lặp C1
    with log.open("a", encoding="utf-8") as fh:
        fh.write("\t10.0.0.20\t80\ttcp\thttp\t0.05\t100\t200\tSF\t2\t180\t2\t280\n")
    c3 = src.read({**c2.tail, "backfill": {"done": True}}, _cfg(log), limit=100)
    assert len(c3.items) == 2 and "C2" in c3.items[1]


def test_zeek_rotate_doc_not_file_cu_va_bo_qua_khi_tam_vang(tmp_path):
    log = tmp_path / "conn.log"
    line1 = "1754902800.000000\tC1\t10.0.0.10\t51234\t10.0.0.20\t22\ttcp\t-\t-\t0\t0\tS0\t1\t60\t0\t0\n"
    line2 = "1754902802.000000\tC2\t10.0.0.10\t51235\t10.0.0.20\t23\ttcp\t-\t-\t0\t0\tREJ\t1\t60\t1\t40\n"
    line3 = "1754902805.000000\tC3\t10.0.0.10\t51236\t10.0.0.20\t443\ttcp\tssl\t0.2\t120\t400\tSF\t3\t240\t3\t520\n"
    log.write_text(ZEEK_HEADER + line1, encoding="utf-8")

    src = zeek.ZeekConnSource()
    c1 = src.read({"backfill": {"done": True}}, _cfg(log), limit=100)
    assert len(c1.items) == 2

    # Rotate: ghi thêm line2 vào file cũ, đổi tên thành .1, tạo file mới có line3
    with log.open("a", encoding="utf-8") as fh:
        fh.write(line2)
    old = tmp_path / "conn.log.1"
    log.rename(old)

    # Trong khoảnh khắc file mới chưa kịp tạo -> không ném lỗi vì đã có zeek_inode
    c_gap = src.read({**c1.tail, "backfill": {"done": True}}, _cfg(log), limit=100)
    assert c_gap.items == []

    # Tạo file mới với inode mới
    log.write_text(ZEEK_HEADER + line3, encoding="utf-8")
    c_old = src.read({**c1.tail, "backfill": {"done": True}}, _cfg(log), limit=100)
    assert len(c_old.items) == 2 and "C2" in c_old.items[1] and c_old.more

    c_new = src.read({**c_old.tail, "backfill": {"done": True}}, _cfg(log), limit=100)
    assert len(c_new.items) == 2 and "C3" in c_new.items[1]


def test_zeek_file_chua_tung_ton_tai_bao_loi(tmp_path):
    src = zeek.ZeekConnSource()
    with pytest.raises(FileNotFoundError):
        src.read({}, _cfg(tmp_path / "missing.log"), limit=10)


def test_agent_cli_zeek_log_file_uu_tien_hon_env(tmp_path, monkeypatch):
    monkeypatch.setenv("AES_URL", "http://localhost:8000")
    monkeypatch.setenv("AES_COLLECTOR_TOKEN", "tok")
    monkeypatch.setenv("AES_SOURCE", "zeek_conn")
    monkeypatch.setenv("AES_ZEEK_LOG_FILE", "/env/conn.log")
    cfg, _ = agent.load_config(["--zeek-log-file", str(tmp_path / "cli.log")])
    assert cfg.zeek_log_file == tmp_path / "cli.log"


def test_zeek_conn_mapping_port_scan_va_gia_tri_rong():
    raw_yaml = yaml.safe_load((ROOT / "mappings/sources/zeek_conn.yaml").read_text(encoding="utf-8"))
    rule = spec.MappingRule.model_validate(raw_yaml)
    lines = [
        "#fields\tts\tuid\tid.orig_h\tid.orig_p\tid.resp_h\tid.resp_p\tproto\tservice\tduration\torig_bytes\tresp_bytes\tconn_state\torig_pkts\torig_ip_bytes\tresp_pkts\tresp_ip_bytes",
        "1754902800.000000\tCscan1\t10.0.0.99\t40001\t10.0.0.20\t22\ttcp\t-\t-\t-\t-\tS0\t1\t60\t0\t0",
        "1754902800.100000\tCscan2\t10.0.0.99\t40002\t10.0.0.20\t80\ttcp\t(empty)\t0.001\t0\t0\tREJ\t1\t60\t1\t40",
    ]
    rows, unparsed, st = pipeline.map_rows(rule, lines, "acme")
    assert not unparsed and st.parse_rate == 1.0 and len(rows) == 2
    assert rows[0]["event_category"] == "network" and rows[0]["event_action"] == "conn"
    assert rows[0]["network_connection_state"] == "S0"
    assert rows[0]["network_protocol"] == "" and rows[0]["network_duration"] is None
    assert rows[0]["source_bytes"] == 60 and rows[0]["extra_fields"]["zeek.uid"] == "Cscan1"
    assert rows[1]["network_connection_state"] == "REJ" and rows[1]["network_protocol"] == ""


def test_classify_event_scope_chinh_sach_auth_core_v1():
    assert pipeline.classify_event_scope("authentication", "logon", "success") == "authentication"
    assert pipeline.classify_event_scope("authentication", "logon", "failure") == "authentication"
    assert pipeline.classify_event_scope("authentication", "logoff", "success") == "authentication_context"
    assert pipeline.classify_event_scope("authentication", "session", "success") == "authentication_context"
    assert pipeline.classify_event_scope("authentication", "logon", "") == "authentication_context"
    assert pipeline.classify_event_scope("network", "conn", "") == "outside_authentication"
    assert pipeline.classify_event_scope("", "", "") == "unclassified"


def test_event_breakdown_gom_nhom_chinh_xac():
    rows = [
        {"event_category": "authentication", "event_action": "logon", "event_outcome": "success", "event_code": "4624", "auth_failure_reason": ""},
        {"event_category": "authentication", "event_action": "logon", "event_outcome": "failure", "event_code": "4625", "auth_failure_reason": "bad_password"},
        {"event_category": "authentication", "event_action": "logoff", "event_outcome": "success", "event_code": "4634", "auth_failure_reason": ""},
        {"event_category": "network", "event_action": "conn", "event_outcome": "", "event_code": "", "auth_failure_reason": ""},
    ]
    bd = pipeline._event_breakdown(rows, rows_unparsed=1, rows_in=5)
    assert bd["classification_policy"] == "auth_core_v1"
    assert bd["rows_in"] == 5 and bd["parsed"] == 4 and bd["unparsed"] == 1
    assert bd["scope"] == {
        "authentication": 2,
        "authentication_context": 1,
        "outside_authentication": 1,
        "unclassified": 0,
    }


def test_api_collector_batches_tra_overall_va_xu_ly_loi_clickhouse(monkeypatch):
    app = FastAPI()
    app.include_router(routes_collectors.router)
    app.dependency_overrides[current_user] = lambda: CurrentUser(
        user_id="u1", tenant_id="t1", role="admin", email="a@b.c"
    )
    now = datetime(2026, 12, 11, 8, 0, tzinfo=timezone.utc)
    monkeypatch.setattr(routes_collectors, "fetch_all", lambda sql, params: [
        {"id": 10, "input_path": "batch-1", "rows_in": 3, "rows_out": 3, "rows_unparsed": 0,
         "parse_rate": 1.0, "status": "success", "error": "", "started_at": now, "finished_at": now,
         "event_breakdown": {"scope": {"authentication": 2, "authentication_context": 1,
                                       "outside_authentication": 0, "unclassified": 0}}}
    ])
    monkeypatch.setattr(routes_collectors, "run_rows", lambda sql, tenant: SimpleNamespace(
        columns=["event_category", "event_action", "event_outcome", "event_code", "auth_failure_reason", "event_count"],
        rows=[
            ["authentication", "logon", "success", "4624", "", 10],
            ["authentication", "logoff", "success", "4634", "", 4],
        ],
    ))
    client = TestClient(app)
    r = client.get("/api/collectors/7/batches")
    assert r.status_code == 200
    body = r.json()
    assert len(body["items"]) == 1
    assert body["overall_breakdown"]["available"] is True
    assert body["overall_breakdown"]["rows"] == 14
    assert body["overall_breakdown"]["scope"]["authentication"] == 10
    assert body["overall_breakdown"]["scope"]["authentication_context"] == 4

    # Khi ClickHouse lỗi -> vẫn trả 200 với available=False
    def _boom(sql, tenant):
        raise QueryError("CH down")

    monkeypatch.setattr(routes_collectors, "run_rows", _boom)
    r2 = client.get("/api/collectors/7/batches")
    assert r2.status_code == 200
    assert r2.json()["overall_breakdown"] == {"available": False, "error": "CH down"}

def test_api_collector_events_tra_live_logs_va_kiem_tra_tenant(monkeypatch):
    app = FastAPI()
    app.include_router(routes_collectors.router)
    app.dependency_overrides[current_user] = lambda: CurrentUser(
        user_id="u1", tenant_id="t1", role="admin", email="a@b.c"
    )
    now = datetime(2026, 12, 11, 13, 35, tzinfo=timezone.utc)
    monkeypatch.setattr(routes_collectors, "fetch_one", lambda sql, params: {"id": 7})
    monkeypatch.setattr(routes_collectors, "run_rows", lambda sql, tenant: SimpleNamespace(
        columns=["timestamp", "event_category", "event_action", "event_outcome", "event_code",
                 "user_name", "auth_failure_reason", "source_ip", "source_port", "destination_ip",
                 "destination_port", "network_transport", "network_connection_state", "process_name", "message"],
        rows=[[now, "authentication", "logon", "failure", "", "demo_attacker", "unknown_user",
               "127.0.0.1", 51234, None, None, "", "", "", "Failed password for invalid user demo_attacker"]],
    ))
    client = TestClient(app)
    r = client.get("/api/collectors/7/events?limit=20")
    assert r.status_code == 200
    body = r.json()
    assert body["available"] is True and len(body["items"]) == 1
    assert body["items"][0]["user_name"] == "demo_attacker"
    assert body["items"][0]["event_outcome"] == "failure"

    # Không tìm thấy collector thuộc tenant -> 404
    monkeypatch.setattr(routes_collectors, "fetch_one", lambda sql, params: None)
    assert client.get("/api/collectors/999/events").status_code == 404
