"""Feature parity & guardrail tests matching notebooks/split (T1046, T1110, T1078)."""

from __future__ import annotations

import datetime as dt
import math

import numpy as np
import pandas as pd
import pytest

from app.config import settings
from app.ml.features import (
    check_t1046_guardrail,
    check_t1078_guardrail,
    check_t1110_guardrail,
    extract_t1046_from_events_df,
    extract_t1078_from_events_df,
    extract_t1110_from_events_df,
    t1046_features_sql,
    t1078_features_sql,
    t1110_features_sql,
)
from app.ml.registry import (
    T1046_FEATURES,
    T1078_FEATURES,
    T1110_FEATURES,
    clear_registry_cache,
    load_technique_model,
)


def _enable_ml(monkeypatch) -> None:
    monkeypatch.setattr(settings, "ml_shadow_enabled", True)
    clear_registry_cache()


def test_t1110_four_scenario_stress_test_exact_notebook_parity(monkeypatch):
    """Reproduces BruteForce(T1110).ipynb CELL 7 synthetic Linux auth.log scenarios."""
    pytest.importorskip("xgboost")
    _enable_ml(monkeypatch)
    bundle = load_technique_model("T1110")

    events = []
    # Scenario 1: Benign admin (1 fail + 1 success) -> IP 10.0.0.15
    events.append({
        "timestamp": "2026-12-12T10:00:05Z", "source_system": "sshd_auth",
        "event_category": "authentication", "event_action": "logon", "event_outcome": "failure",
        "source_ip": "10.0.0.15", "host_name": "ubuntu-srv", "destination_port": 22,
    })
    events.append({
        "timestamp": "2026-12-12T10:00:14Z", "source_system": "sshd_auth",
        "event_category": "authentication", "event_action": "logon", "event_outcome": "success",
        "source_ip": "10.0.0.15", "host_name": "ubuntu-srv", "destination_port": 22,
    })

    # Scenario 2: Fast SSH Brute Force by Hydra (20 fails) -> IP 185.220.101.4
    for i in range(1, 21):
        events.append({
            "timestamp": f"2026-12-12T10:01:{i:02d}Z", "source_system": "sshd_auth",
            "event_category": "authentication", "event_action": "logon", "event_outcome": "failure",
            "source_ip": "185.220.101.4", "host_name": "ubuntu-srv", "destination_port": 22,
        })

    # Scenario 3: Slow Brute Force (6 fails over 3m20s) -> IP 45.33.32.156
    for ts in ("10:05:00", "10:05:40", "10:06:20", "10:07:00", "10:07:40", "10:08:20"):
        events.append({
            "timestamp": f"2026-12-12T{ts}Z", "source_system": "sshd_auth",
            "event_category": "authentication", "event_action": "logon", "event_outcome": "failure",
            "source_ip": "45.33.32.156", "host_name": "ubuntu-srv", "destination_port": 22,
        })

    # Scenario 4: Compromise (7 fails + 1 success) -> IP 91.240.118.172
    for i in range(1, 8):
        events.append({
            "timestamp": f"2026-12-12T10:10:{i * 3:02d}Z", "source_system": "sshd_auth",
            "event_category": "authentication", "event_action": "logon", "event_outcome": "failure",
            "source_ip": "91.240.118.172", "host_name": "ubuntu-srv", "destination_port": 22,
        })
    events.append({
        "timestamp": "2026-12-12T10:10:25Z", "source_system": "sshd_auth",
        "event_category": "authentication", "event_action": "logon", "event_outcome": "success",
        "source_ip": "91.240.118.172", "host_name": "ubuntu-srv", "destination_port": 22,
    })

    # Noise events that MUST be excluded by auth_core_v1 (Windows 4634 logoff & SSH session)
    events.append({
        "timestamp": "2026-12-12T10:00:20Z", "source_system": "sshd_auth",
        "event_category": "authentication", "event_action": "session", "event_outcome": "success",
        "source_ip": "10.0.0.15", "host_name": "ubuntu-srv", "destination_port": 22,
    })
    events.append({
        "timestamp": "2026-12-12T10:00:22Z", "source_system": "winsec_logon",
        "event_category": "authentication", "event_action": "logoff", "event_outcome": "success",
        "source_ip": "10.0.0.15", "host_name": "win-01", "destination_port": None,
    })

    df_feat = extract_t1110_from_events_df(pd.DataFrame(events))
    assert len(df_feat) == 4
    probs = bundle.predict_positive_proba(df_feat[list(T1110_FEATURES)])
    by_ip = {
        row["source_ip"]: (row, prob)
        for row, prob in zip(df_feat.to_dict(orient="records"), probs)
    }

    # Verify exact 4-decimal parity with notebook stress test
    assert by_ip["10.0.0.15"][1] == pytest.approx(0.7187, abs=1e-4)
    assert by_ip["185.220.101.4"][1] == pytest.approx(0.8662, abs=1e-4)
    assert by_ip["45.33.32.156"][1] == pytest.approx(0.8657, abs=1e-4)
    assert by_ip["91.240.118.172"][1] == pytest.approx(0.9420, abs=1e-4)
    assert by_ip["91.240.118.172"][0]["failed_then_success_flag"] == 1.0

    # Guardrail min_failed_attempts=3 blocks benign admin and passes all 3 attacks
    ok_admin, _ = check_t1110_guardrail(by_ip["10.0.0.15"][0], bundle.guardrails)
    assert ok_admin is False
    for atk_ip in ("185.220.101.4", "45.33.32.156", "91.240.118.172"):
        row, prob = by_ip[atk_ip]
        ok_atk, _ = check_t1110_guardrail(row, bundle.guardrails)
        assert ok_atk is True
        assert prob >= bundle.decision_threshold


def test_t1046_feature_parity_entropy_lookback_and_guardrail(monkeypatch):
    pytest.importorskip("xgboost")
    pytest.importorskip("joblib")
    pytest.importorskip("sklearn")
    _enable_ml(monkeypatch)
    bundle_xgb = load_technique_model("T1046", variant="XGBoost")
    bundle_rf = load_technique_model("T1046", variant="RandomForest")

    # 8 scan connections across 4 distinct ports (2 each -> entropy = log2(4) = 2.0)
    # and 2 distinct dst IPs (4 each -> entropy = log2(2) = 1.0).
    base = dt.datetime(2026, 12, 12, 10, 5, 0, tzinfo=dt.timezone.utc)
    rows = []
    ports = [22, 22, 80, 80, 443, 443, 8080, 8080]
    ips = ["10.0.0.1", "10.0.0.2"] * 4
    for i in range(8):
        rows.append({
            "timestamp": base + dt.timedelta(seconds=i * 2),
            "source_system": "zeek_conn",
            "source_ip": "198.51.100.7",
            "destination_ip": ips[i],
            "destination_port": ports[i],
            "network_protocol": "tcp" if i < 4 else "",
            "network_connection_state": "S0" if i < 6 else "SF",
            "event_outcome": "",
            "network_duration": 0.25,
            "source_bytes": 60,
            "destination_bytes": 0 if i < 6 else 120,
        })

    # Provide lookback history: ports {22, 80} already seen; past counts [2.0, 4.0]
    # Expected new_dst_port_ratio = |{443, 8080}| / 4 = 0.5
    # Expected conn_count_zscore = (8 - 3) / std([2, 4], ddof=0) = 5 / 1 = 5.0
    df_feat = extract_t1046_from_events_df(
        pd.DataFrame(rows),
        initial_seen_ports={("zeek_conn", "198.51.100.7"): {22, 80}},
        initial_past_counts={("zeek_conn", "198.51.100.7"): [2.0, 4.0]},
    )
    assert len(df_feat) == 1
    r = df_feat.iloc[0].to_dict()

    assert r["conn_count"] == pytest.approx(8.0, abs=1e-5)
    assert r["unique_dst_ip_count"] == pytest.approx(2.0, abs=1e-5)
    assert r["unique_dst_port_count"] == pytest.approx(4.0, abs=1e-5)
    assert r["unique_service_count"] == pytest.approx(2.0, abs=1e-5)  # "tcp" + "unknown"
    assert r["failed_conn_count"] == pytest.approx(6.0, abs=1e-5)
    assert r["failed_conn_ratio"] == pytest.approx(0.75, abs=1e-5)
    assert r["conn_rate"] == pytest.approx(8.0 / 60.0, abs=1e-5)
    assert r["avg_conn_duration"] == pytest.approx(0.25, abs=1e-5)
    assert r["total_orig_bytes"] == pytest.approx(480.0, abs=1e-5)
    assert r["total_resp_bytes"] == pytest.approx(240.0, abs=1e-5)
    assert r["unique_dst_ip_port_count"] == pytest.approx(8.0, abs=1e-5)
    assert r["dst_port_entropy"] == pytest.approx(2.0, abs=1e-5)
    assert r["dst_ip_entropy"] == pytest.approx(1.0, abs=1e-5)
    assert r["new_dst_port_ratio"] == pytest.approx(0.5, abs=1e-5)
    assert r["conn_count_zscore"] == pytest.approx(5.0, abs=1e-5)

    for b in (bundle_xgb, bundle_rf):
        prob = b.predict_positive_proba(df_feat[list(T1046_FEATURES)])[0]
        assert 0.0 <= prob <= 1.0 and math.isfinite(prob)

    assert check_t1046_guardrail({"conn_count": 4.0}, bundle_xgb.guardrails)[0] is False
    assert check_t1046_guardrail({"conn_count": 5.0}, bundle_xgb.guardrails)[0] is True


def test_t1078_guardrail_blocks_zero_success_and_filters_auth_core(monkeypatch):
    pytest.importorskip("joblib")
    pytest.importorskip("sklearn")
    _enable_ml(monkeypatch)
    bundle = load_technique_model("T1078")

    # Known model quirk audited from notebook: all-zero vector predicts ~0.8427 >= 0.65.
    zero_row = {f: 0.0 for f in T1078_FEATURES}
    zero_prob = bundle.predict_positive_proba(pd.DataFrame([zero_row]))[0]
    assert zero_prob > bundle.decision_threshold
    # Mandatory guardrail MUST block it when success_login_count < 1!
    ok_zero, reason = check_t1078_guardrail(zero_row, bundle.guardrails)
    assert ok_zero is False and "success_login_count" in reason

    # Test off_hours_ratio, is_first_seen_ip, and auth_core_v1 filtering
    events = [
        # Sunday 02:00 UTC -> off-hours = 1, success
        {
            "timestamp": "2026-12-13T02:00:05Z", "source_system": "sshd_auth",
            "event_category": "authentication", "event_action": "logon", "event_outcome": "success",
            "source_ip": "198.51.100.99", "host_name": "app-01",
        },
        # Logoff MUST be excluded by auth_core_v1
        {
            "timestamp": "2026-12-13T02:01:00Z", "source_system": "sshd_auth",
            "event_category": "authentication", "event_action": "logoff", "event_outcome": "success",
            "source_ip": "198.51.100.99", "host_name": "app-01",
        },
        # Second window for same IP -> is_first_seen_ip must drop to 0
        {
            "timestamp": "2026-12-13T02:10:05Z", "source_system": "sshd_auth",
            "event_category": "authentication", "event_action": "logon", "event_outcome": "success",
            "source_ip": "198.51.100.99", "host_name": "app-01",
        },
    ]
    df_feat = extract_t1078_from_events_df(pd.DataFrame(events), tz_name="UTC")
    assert len(df_feat) == 2
    assert df_feat.iloc[0]["total_session_count"] == 1.0  # logoff excluded
    assert df_feat.iloc[0]["success_login_count"] == 1.0
    assert df_feat.iloc[0]["off_hours_ratio"] == 1.0
    assert df_feat.iloc[0]["is_first_seen_ip"] == 1.0
    assert df_feat.iloc[1]["is_first_seen_ip"] == 0.0
    assert check_t1078_guardrail(df_feat.iloc[0].to_dict(), bundle.guardrails)[0] is True


def test_feature_sql_queries_never_read_raw_text_columns():
    t0 = dt.datetime(2026, 12, 1, 0, 0, tzinfo=dt.timezone.utc)
    t1 = dt.datetime(2026, 12, 1, 1, 0, tzinfo=dt.timezone.utc)
    sqls = [
        t1046_features_sql("acme", t0, t1, source_system=None, limit=100),
        t1110_features_sql("acme", t0, t1, source_system=None, limit=100),
        t1078_features_sql("acme", t0, t1, source_system=None, limit=100),
    ]
    forbidden = ("message", "process_command_line", "event_raw", "extra_fields", "url_query")
    for sql in sqls:
        lower = sql.lower()
        assert "tenant_id = 'acme'" in sql
        assert "source_ip is not null" in lower
        assert "^::ffff:" in sql
        for col in forbidden:
            assert col not in lower, f"SQL must never read raw/meta column {col}"
