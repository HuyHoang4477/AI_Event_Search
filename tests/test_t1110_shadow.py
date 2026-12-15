"""Kiểm thử end-to-end bộ chấm điểm ML shadow T1110 (Brute Force)."""

from __future__ import annotations

import datetime as dt
import json
from collections import Counter, defaultdict
from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import pytest

from app.config import settings
from app.data.mapping import engine, spec
from app.ml.features.common import shannon_entropy
from app.ml.features.t1110 import extract_t1110_from_events_df, t1110_features_sql
from app.ml.registry import T1110_FEATURES, clear_registry_cache, load_technique_model
from app.ml.scorer import score_technique
from app.ml.settings_store import clear_mode_cache
from scripts.simulate_t1110_bruteforce import (
    generate_events,
    render_linux_auth,
    render_web_apache,
    render_windows_security,
)

ROOT = Path(__file__).resolve().parents[1]
UTC = dt.timezone.utc


class _FakeReader:
    def __init__(self, columns: list[str], rows: list[list]):
        self.columns = columns
        self.rows = rows
        self.queries: list[str] = []

    def query(self, sql: str):
        self.queries.append(sql)
        if "past_windows" in sql:
            return SimpleNamespace(
                column_names=["source_system", "source_ip", "past_counts"],
                result_rows=[],
            )
        return SimpleNamespace(column_names=self.columns, result_rows=self.rows)


class _FakeWriter:
    def __init__(self):
        self.inserts: list[tuple[str, list, list[str]]] = []

    def insert(self, table: str, rows: list, *, column_names: list[str]):
        self.inserts.append((table, rows, list(column_names)))


def _aggregate_sim_to_t1110_ch_rows(sim_events) -> tuple[list[str], list[list]]:
    """Giả lập kết quả tổng hợp 300s `t1110_features_sql` từ các sự kiện mô phỏng."""
    cols = [
        "tenant_id", "source_system", "source_ip", "window_start", "window_end",
        "auth_attempt_count", "failed_auth_count", "success_auth_count",
        "failed_auth_ratio", "attempt_rate", "unique_dst_ip_count",
        "unique_dst_port_count", "dst_ip_entropy", "dst_port_entropy",
        "ts_outcomes", "top_dst_ip", "event_ids",
    ]
    buckets: dict[tuple[str, str, dt.datetime], list[tuple[int, object]]] = defaultdict(list)
    for idx, e in enumerate(sim_events):
        epoch = int(e.timestamp.timestamp())
        ws = dt.datetime.fromtimestamp(epoch - (epoch % 300), tz=UTC)
        buckets[(e.source_type, e.source_ip, ws)].append((idx, e))

    rows: list[list] = []
    for (src_sys, src_ip, ws), items in sorted(buckets.items(), key=lambda x: (x[0][2], x[0][0], x[0][1])):
        n = len(items)
        dsts = [e.host_name or "unknown" for _, e in items]
        ports = [
            22 if e.source_type == "linux_auth" else (3389 if e.source_type == "windows_security" else 443)
            for _, e in items
        ]
        ts_outcomes = [
            (e.timestamp.timestamp(), "success" if e.outcome == "success" else "failed")
            for _, e in items
        ]
        fails = sum(1 for _, out in ts_outcomes if out == "failed")
        succs = n - fails
        top_dst = Counter(dsts).most_common(1)[0][0] if dsts else ""
        ev_ids = [f"evt-{idx}" for idx, _ in items[:25]]
        rows.append([
            "acme",
            src_sys,
            src_ip,
            ws,
            ws + dt.timedelta(seconds=300),
            n,
            fails,
            succs,
            fails / max(n, 1),
            n / 300.0,
            len(set(dsts)),
            len(set(ports)),
            shannon_entropy(dsts),
            shannon_entropy(ports),
            ts_outcomes,
            top_dst,
            ev_ids,
        ])
    return cols, rows


def test_t1110_simulator_mappings_and_300s_windows():
    """Chạy thuần Python (không cần group ml) để CI unit luôn kiểm tra được."""
    base = dt.datetime(2026, 3, 7, 8, 0, 0, tzinfo=UTC)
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
    df_raw = pd.DataFrame([
        {
            "source_system": e.source_type,
            "source_ip": e.source_ip,
            "host_name": e.host_name,
            "destination_port": 22 if e.source_type == "linux_auth" else 443,
            "event_category": "authentication",
            "event_action": "logon",
            "event_outcome": e.outcome,
            "timestamp": e.timestamp,
            "event_id": f"evt-{i}",
        }
        for i, e in enumerate(sim_events)
    ])
    df_win = extract_t1110_from_events_df(df_raw, window_sec=300)
    assert len(df_win) > 0
    for col in T1110_FEATURES:
        assert col in df_win.columns
    assert (df_win["failed_then_success_flag"] == 1.0).any()


def test_t1110_shadow_scoring_on_simulated_events(monkeypatch):
    """Kiểm thử model XGBoost thật — chỉ chạy khi môi trường có cài --group ml."""
    pytest.importorskip("xgboost")
    pytest.importorskip("pandas")

    monkeypatch.setattr(settings, "ml_shadow_enabled", True)
    clear_registry_cache()
    clear_mode_cache()
    monkeypatch.setattr(
        "app.ml.scorer.get_tenant_ml_modes",
        lambda _t: {"T1046": "shadow", "T1110": "shadow", "T1078": "shadow"},
    )

    bundle = load_technique_model("T1110")
    assert bundle.features == T1110_FEATURES

    base = dt.datetime(2026, 3, 7, 8, 0, 0, tzinfo=UTC)
    sim_events = generate_events(base_time=base, seed=42, scale=1.0)
    cols, ch_rows = _aggregate_sim_to_t1110_ch_rows(sim_events)

    reader = _FakeReader(cols, ch_rows)
    writer = _FakeWriter()
    res = score_technique(
        "T1110",
        "acme",
        base,
        base + dt.timedelta(hours=2),
        source_system=None,
        reader=reader,
        writer=writer,
        lookback_days=0,
    )

    assert res["technique_id"] == "T1110"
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


def test_t1110_features_sql_validation():
    start = dt.datetime(2026, 3, 7, 8, 0, tzinfo=UTC)
    end = start + dt.timedelta(hours=1)
    sql = t1110_features_sql("acme", start, end, source_system="winsec_logon", limit=500)
    assert "soc.soc_unified_events" in sql
    assert "source_system = 'winsec_logon'" in sql
