"""Kiểm thử end-to-end bộ chấm điểm ML shadow T1110 (Brute Force)."""

from __future__ import annotations

import datetime as dt
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from app.config import settings
from app.data.mapping import engine, spec
from app.ml.registry import T1110_FEATURES, load_t1110_shadow_model
from app.ml.scorer import build_t1110_windows, score_t1110_shadow, t1110_events_sql
from scripts.simulate_t1110_bruteforce import (
    generate_events,
    render_linux_auth,
    render_web_apache,
    render_windows_security,
)

ROOT = Path(__file__).resolve().parents[1]


class _FakeReader:
    def __init__(self, columns: list[str], rows: list[tuple]):
        self.columns = columns
        self.rows = rows
        self.last_sql = ""

    def query(self, sql: str):
        self.last_sql = sql
        return SimpleNamespace(column_names=self.columns, result_rows=self.rows)


class _FakeWriter:
    def __init__(self):
        self.inserts: list[tuple[str, list, list[str]]] = []

    def insert(self, table: str, rows: list, column_names: list[str]):
        self.inserts.append((table, rows, column_names))


def test_t1110_simulator_mappings_and_300s_windows():
    """Chạy thuần Python (không cần group ml) để CI unit luôn kiểm tra được."""
    base = dt.datetime(2026, 3, 7, 8, 0, 0, tzinfo=dt.timezone.utc)
    sim_events = generate_events(base_time=base, seed=42, scale=1.0)
    assert len(sim_events) > 100

    # 1. Kiểm tra 3 nguồn log thô khớp 100% với YAML mapping của dự án
    linux_rule = spec.load(ROOT / "mappings/sources/sshd_auth.yaml")
    _, linux_unparsed, _ = engine.run_text(
        linux_rule, render_linux_auth(sim_events), year_hint=base.year
    )
    assert not linux_unparsed

    win_rule = spec.load(ROOT / "mappings/sources/winsec_logon.yaml")
    win_records = [json.loads(line) for line in render_windows_security(sim_events)]
    _, win_unparsed, _ = engine.run_records(win_rule, win_records)
    assert not win_unparsed

    web_rule = spec.load(ROOT / "mappings/sources/apache_access.yaml")
    _, web_unparsed, _ = engine.run_text(web_rule, render_web_apache(sim_events))
    assert not web_unparsed

    # 2. Kiểm tra gom cửa sổ 300s đủ đúng 12 feature T1110
    raw_events = [
        {
            "source_system": e.source_type,
            "source_ip": e.source_ip,
            "destination_ip": e.host_name,
            "destination_port": 22 if e.source_type == "linux_auth" else 443,
            "event_outcome": e.outcome,
            "timestamp": e.timestamp,
            "event_id": f"evt-{i}",
        }
        for i, e in enumerate(sim_events)
    ]
    windows = build_t1110_windows(raw_events, window_seconds=300)
    assert len(windows) > 0
    for col in T1110_FEATURES:
        assert col in windows[0]["features"]
    assert any(w["features"]["failed_then_success_flag"] == 1.0 for w in windows)


def test_t1110_shadow_scoring_on_simulated_events(monkeypatch):
    """Kiểm thử model XGBoost thật — chỉ chạy khi môi trường có cài --group ml."""
    pytest.importorskip("joblib")
    pytest.importorskip("xgboost")
    pytest.importorskip("pandas")

    monkeypatch.setattr(settings, "ml_shadow_enabled", True)
    load_t1110_shadow_model.cache_clear()

    bundle = load_t1110_shadow_model()
    assert tuple(bundle.metadata["features"]) == T1110_FEATURES

    base = dt.datetime(2026, 3, 7, 8, 0, 0, tzinfo=dt.timezone.utc)
    sim_events = generate_events(base_time=base, seed=42, scale=1.0)

    cols = [
        "tenant_id", "source_system", "source_ip", "destination_ip",
        "destination_port", "event_outcome", "timestamp", "event_id",
    ]
    rows = [
        (
            "acme",
            e.source_type,
            e.source_ip,
            e.host_name,
            22 if e.source_type == "linux_auth" else (3389 if e.source_type == "windows_security" else 443),
            e.outcome,
            e.timestamp,
            f"evt-{i}",
        )
        for i, e in enumerate(sim_events)
    ]

    reader = _FakeReader(cols, rows)
    writer = _FakeWriter()
    res = score_t1110_shadow(
        "acme",
        base,
        base + dt.timedelta(hours=2),
        source_system=None,
        reader=reader,
        writer=writer,
    )

    assert res["detector"] == "t1110"
    assert res["windows_scored"] > 0
    assert res["would_alert"] > 0
    assert len(writer.inserts) == 1
    table, inserted_rows, col_names = writer.inserts[0]
    assert table == "soc.soc_ml_shadow_scores"
    assert len(inserted_rows) == res["windows_scored"]

    idx_entity = col_names.index("entity_key")
    idx_alert = col_names.index("would_alert")
    idx_score = col_names.index("score")
    alerted_ips = {r[idx_entity] for r in inserted_rows if r[idx_alert] == 1}
    for expected_ip in ("203.0.113.50", "198.51.100.42", "203.0.113.99"):
        assert expected_ip in alerted_ips, f"Expected attacker IP {expected_ip} to be alerted"

    benign_alerts = [
        (r[idx_entity], r[idx_score])
        for r in inserted_rows
        if r[idx_entity].startswith("10.0.0.") and r[idx_alert] == 1
    ]
    assert benign_alerts == [], f"Unexpected false positives on benign IPs: {benign_alerts}"


def test_t1110_events_sql_validation():
    start = dt.datetime(2026, 3, 7, 8, 0, tzinfo=dt.timezone.utc)
    end = start + dt.timedelta(hours=1)
    sql = t1110_events_sql("acme", start, end, source_system="winsec_logon")
    assert "soc.soc_unified_events" in sql
    assert "source_system = 'winsec_logon'" in sql
