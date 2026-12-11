"""Unit tests for Task 3: Windows Network Collector (WFP Security 5156/5157)."""
from __future__ import annotations

import json
import pathlib

import yaml

from app.api import routes_collectors
from app.data import pipeline
from app.data.mapping import spec
from collector import agent, win_network

ROOT = pathlib.Path(__file__).resolve().parents[1]


def test_win_network_doc_5156_5157_loc_loopback_va_tien_checkpoint():
    seen = {}
    sample = [
        {
            "EventCode": "5156",
            "RecordId": 101,
            "TimeCreated": "2026-12-11T08:00:00Z",
            "Computer": "WIN-SRV01",
            "SourceAddress": "127.0.0.1",
            "SourcePort": "50000",
            "DestAddress": "127.0.0.1",
            "DestPort": "8080",
            "Protocol": "6",
            "Direction": "%%14593",
            "Application": r"\device\harddiskvolume3\windows\system32\svchost.exe",
            "ProcessID": "1234",
        },
        {
            "EventCode": "5157",
            "RecordId": 102,
            "TimeCreated": "2026-12-11T08:00:05Z",
            "Computer": "WIN-SRV01",
            "SourceAddress": "10.0.0.99",
            "SourcePort": "44123",
            "DestAddress": "10.0.0.20",
            "DestPort": "445",
            "Protocol": "6",
            "Direction": "%%14592",
            "Application": "System",
            "ProcessID": "4",
        },
    ]

    def runner(env):
        seen.update(env)
        return json.dumps(sample)

    # Mặc định skip_loopback=True -> bỏ RecordId 101 nhưng vẫn lấy 102 và tiến checkpoint tới 102
    c = win_network.read_events(
        {"record_id": 0, "backfill": {"since": "2026-12-11T00:00:00+00:00", "done": False}},
        limit=10,
        skip_loopback=True,
        runner=runner,
    )
    assert seen["AES_EVENT_IDS"] == "5156,5157"
    assert [e["RecordId"] for e in c.items] == [102]
    assert c.tail["record_id"] == 102 and c.marks == [{"record_id": 102}]

    # Khi chỉ có loopback -> không gửi sự kiện nhưng checkpoint vẫn tiến để không lặp vô hạn
    c_loop = win_network.read_events(
        {"record_id": 100},
        limit=10,
        skip_loopback=True,
        runner=lambda env: json.dumps([sample[0]]),
    )
    assert c_loop.items == [] and c_loop.tail["record_id"] == 101

    # Khi tắt skip_loopback -> giữ cả 2
    c_all = win_network.read_events(
        {"record_id": 0},
        limit=10,
        skip_loopback=False,
        runner=runner,
    )
    assert [e["RecordId"] for e in c_all.items] == [101, 102]


def test_win_network_until_cat_dung_moc():
    sample = [
        {"EventCode": "5156", "RecordId": 1, "TimeCreated": "2026-12-11T08:00:01Z",
         "SourceAddress": "10.0.0.1", "DestAddress": "10.0.0.2"},
        {"EventCode": "5156", "RecordId": 2, "TimeCreated": "2026-12-11T08:00:10Z",
         "SourceAddress": "10.0.0.1", "DestAddress": "10.0.0.2"},
    ]
    c = win_network.read_events(
        {"backfill": {"since": None, "until": "2026-12-11T08:00:05+00:00", "done": False}},
        limit=10,
        runner=lambda env: json.dumps(sample),
    )
    assert [e["RecordId"] for e in c.items] == [1] and c.reached_until


def test_win_network_mapping_chuan_hoa_network_va_breakdown():
    raw_yaml = yaml.safe_load((ROOT / "mappings/sources/win_network.yaml").read_text(encoding="utf-8"))
    rule = spec.MappingRule.model_validate(raw_yaml)
    events = [
        {
            "EventCode": "5156",
            "RecordId": 201,
            "TimeCreated": "2026-12-11T08:10:00.123Z",
            "Computer": "WIN-WORK01",
            "SourceAddress": "10.0.0.15",
            "SourcePort": "52001",
            "DestAddress": "8.8.8.8",
            "DestPort": "53",
            "Protocol": "17",
            "Direction": "%%14593",
            "Application": r"\device\harddiskvolume3\windows\system32\svchost.exe",
            "ProcessID": "992",
            "FilterRTID": "77001",
        },
        {
            "EventCode": "5157",
            "RecordId": 202,
            "TimeCreated": "2026-12-11T08:10:01.456Z",
            "Computer": "WIN-WORK01",
            "SourceAddress": "192.168.1.99",
            "SourcePort": "41002",
            "DestAddress": "10.0.0.15",
            "DestPort": "3389",
            "Protocol": "6",
            "Direction": "%%14592",
            "Application": "-",
            "ProcessID": "4",
        },
    ]
    rows, unparsed, st = pipeline.map_rows(rule, events, "acme")
    assert not unparsed and st.parse_rate == 1.0 and len(rows) == 2

    r0, r1 = rows[0], rows[1]
    assert r0["event_kind"] == "flow" and r0["event_category"] == "network" and r0["event_action"] == "conn"
    assert r0["event_code"] == "5156" and r0["event_outcome"] == "success"
    assert r0["network_connection_state"] == "allowed" and r0["network_transport"] == "udp"
    assert r0["network_direction"] == "outbound" and r0["process_name"] == "svchost.exe"
    assert r0["process_pid"] == 992 and r0["host_name"] == "win-work01"
    assert r0["extra_fields"]["win_net.FilterRTID"] == "77001"

    assert r1["event_code"] == "5157" and r1["event_outcome"] == "failure"
    assert r1["network_connection_state"] == "blocked" and r1["network_transport"] == "tcp"
    assert r1["network_direction"] == "inbound" and r1["process_name"] == ""
    assert r1["destination_port"] == 3389

    bd = pipeline._event_breakdown(rows, len(unparsed), st.total)
    assert bd["scope"]["outside_authentication"] == 2
    assert bd["scope"]["authentication"] == 0


def test_win_network_duoc_dang_ky_trong_agent_va_api(monkeypatch):
    assert "win_network" in agent.SOURCES
    assert "win_network" in routes_collectors.SUPPORTED
    monkeypatch.setenv("AES_URL", "http://localhost:8000")
    monkeypatch.setenv("AES_COLLECTOR_TOKEN", "tok")
    monkeypatch.setenv("AES_SOURCE", "win_network")
    monkeypatch.setenv("AES_WIN_NET_SKIP_LOOPBACK", "0")
    cfg, _ = agent.load_config([])
    assert cfg.source == "win_network" and cfg.win_net_skip_loopback is False
