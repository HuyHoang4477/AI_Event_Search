"""Kiểm thử end-to-end bộ chấm điểm ML shadow T1110 (Brute Force)."""

from __future__ import annotations

import datetime as dt
from types import SimpleNamespace

from app.config import settings
from app.ml.registry import T1110_FEATURES, load_t1110_shadow_model
from app.ml.scorer import build_t1110_windows, score_t1110_shadow, t1110_events_sql
from scripts.simulate_t1110_bruteforce import generate_events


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


def test_t1110_shadow_scoring_on_simulated_events(monkeypatch):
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

    # Kiểm tra các IP tấn công chính đều có cửa sổ vượt ngưỡng
    idx_entity = col_names.index("entity_key")
    idx_alert = col_names.index("would_alert")
    idx_score = col_names.index("score")
    alerted_ips = {r[idx_entity] for r in inserted_rows if r[idx_alert] == 1}
    print(f"\n[T1110 XGBoost] windows={res['windows_scored']} would_alert={res['would_alert']} alerted_ips={sorted(alerted_ips)}")
    for expected_ip in ("203.0.113.50", "198.51.100.42", "203.0.113.99"):
        assert expected_ip in alerted_ips, f"Expected attacker IP {expected_ip} to be alerted"

    # Kiểm tra tỷ lệ FP trên IP nội bộ benign = 0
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
