from __future__ import annotations

import datetime as dt
import ipaddress
import json
from pathlib import Path

from app.data.mapping import engine, spec
from collector import sshd, windows
from scripts.generate_t1078_scenarios import (
    BASE_TIME,
    FEATURE_COLUMNS,
    SCENARIOS,
    generate_events,
    make_feature_windows,
    make_native_logs,
)

ROOT = Path(__file__).resolve().parents[1]


def test_synthetic_t1078_events_are_deterministic_and_private():
    first = generate_events(seed=7)
    second = generate_events(seed=7)

    assert first == second
    assert {row["scenario_id"] for row in first} == {
        scenario["scenario_id"] for scenario in SCENARIOS
    }
    assert all(not ipaddress.ip_address(row["source_ip"]).is_global for row in first)


def test_target_windows_encode_each_behavior_and_model_features():
    windows = make_feature_windows(generate_events())
    target = {
        scenario_id: [
            row for row in windows
            if row["scenario_id"] == scenario_id and row["is_target_window"]
        ]
        for scenario_id in {row["scenario_id"] for row in windows}
    }

    assert all(column in target["new_source_ip"][0] for column in FEATURE_COLUMNS)
    assert target["new_source_ip"][0]["is_first_seen_ip"] == 1
    assert target["off_hours_login"][0]["off_hours_ratio"] == 1.0
    assert len(target["one_account_many_ips"]) == 5

    burst = target["activity_burst"][0]
    assert burst["total_session_count"] == 12
    assert burst["session_count_zscore"] > 10

    failures_then_success = target["failures_then_success"][0]
    assert failures_then_success["failed_login_count"] == 8
    assert failures_then_success["success_login_count"] == 1
    assert failures_then_success["expected_label"] == "T1078"

    control = target["normal_login_control"][0]
    assert control["expected_label"] == "none"
    assert control["is_first_seen_ip"] == 0
    assert control["off_hours_ratio"] == 0.0


def test_native_linux_and_windows_logs_pass_collector_and_source_mappings(tmp_path):
    events = generate_events()
    linux_lines, windows_events = make_native_logs(events)
    assert [row["RecordId"] for row in windows_events] == [
        event["record_id"] for event in events
    ]

    linux_now = BASE_TIME + dt.timedelta(days=1)
    auth_log = tmp_path / "auth.log"
    auth_log.write_text("\n".join(linux_lines) + "\n", encoding="utf-8")
    linux_chunk = sshd.read_file(
        {}, auth_log, len(linux_lines) + 1, now=linux_now, tz=dt.timezone.utc
    )
    assert len(linux_chunk.items) == len(events)
    linux_rule = spec.load(ROOT / "mappings/sources/sshd_auth.yaml")
    linux_rows, linux_unparsed, _ = engine.run_text(
        linux_rule, linux_chunk.items, year_hint=BASE_TIME.year
    )
    assert not linux_unparsed
    assert len(linux_rows) == len(events)
    assert {row["event_outcome"] for row in linux_rows} == {"success", "failure"}

    windows_chunk = windows.read_events(
        {}, len(windows_events) + 1,
        runner=lambda _: json.dumps(windows_events),
    )
    assert len(windows_chunk.items) == len(events)
    assert windows_chunk.tail["record_id"] == len(events)
    windows_rule = spec.load(ROOT / "mappings/sources/winsec_logon.yaml")
    windows_rows, windows_unparsed, _ = engine.run_records(
        windows_rule, windows_chunk.items
    )
    assert not windows_unparsed
    assert len(windows_rows) == len(events)
    assert {row["event_code"] for row in windows_rows} == {"4624", "4625"}
