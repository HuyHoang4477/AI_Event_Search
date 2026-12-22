"""Unit tests for multi-technique ML scorer, API RBAC, settings, and reports."""

from __future__ import annotations

import datetime as dt
import json
from dataclasses import dataclass

import pytest
from fastapi import HTTPException

from app.api import routes_dashboard, routes_ml
from app.api.deps import CurrentUser
from app.config import settings
from app.ml.registry import clear_registry_cache
from app.ml.scorer import INSERT_COLUMNS, score_all
from app.ml.settings_store import clear_mode_cache, summarize_effective_mode
from app.reports import builder, renderers


@dataclass
class _FakeResult:
    column_names: list[str]
    result_rows: list[list]


class _FakeReader:
    def __init__(self, t1046_rows, t1110_rows, t1078_rows):
        self.t1046_rows = t1046_rows
        self.t1110_rows = t1110_rows
        self.t1078_rows = t1078_rows
        self.queries: list[str] = []

    def query(self, sql: str):
        self.queries.append(sql)
        if "past_windows" in sql:
            return _FakeResult(["source_system", "source_ip", "past_counts"], [])
        if "conn_count" in sql:
            return _FakeResult(*self.t1046_rows)
        if "auth_attempt_count" in sql:
            return _FakeResult(*self.t1110_rows)
        if "total_session_count" in sql:
            return _FakeResult(*self.t1078_rows)
        return _FakeResult([], [])


class _FakeWriter:
    def __init__(self):
        self.batches: list[tuple[str, list[str], list[list]]] = []

    def insert(self, table: str, rows: list[list], *, column_names: list[str]):
        self.batches.append((table, list(column_names), [list(r) for r in rows]))


def _sample_reader() -> _FakeReader:
    ws = dt.datetime(2026, 12, 12, 10, 0, tzinfo=dt.timezone.utc)
    t1046 = (
        [
            "tenant_id", "source_system", "source_ip", "window_start", "window_end",
            "conn_count", "unique_dst_ip_count", "unique_dst_port_count", "unique_service_count",
            "failed_conn_count", "failed_conn_ratio", "conn_rate", "avg_conn_duration",
            "total_orig_bytes", "total_resp_bytes", "unique_dst_ip_port_count",
            "dst_port_entropy", "dst_ip_entropy", "cur_ports", "top_dst_ip", "event_ids",
        ],
        [
            [
                "acme", "pfsense_fw", "203.0.113.45", ws, ws + dt.timedelta(seconds=60),
                60, 1, 60, 1, 60, 1.0, 1.0, 0.0, 3600.0, 0.0, 60, 5.9, 0.0,
                list(range(20, 80)), "192.0.2.10", ["ev-1", "ev-2"],
            ],
            # Below min_events=5 guardrail
            [
                "acme", "pfsense_fw", "198.51.100.2", ws, ws + dt.timedelta(seconds=60),
                2, 1, 2, 1, 2, 1.0, 2 / 60.0, 0.0, 120.0, 0.0, 2, 1.0, 0.0,
                [80, 443], "192.0.2.10", ["ev-3"],
            ],
        ],
    )
    t1110 = (
        [
            "tenant_id", "source_system", "source_ip", "window_start", "window_end",
            "auth_attempt_count", "failed_auth_count", "success_auth_count",
            "failed_auth_ratio", "attempt_rate", "unique_dst_ip_count",
            "unique_dst_port_count", "dst_ip_entropy", "dst_port_entropy",
            "ts_outcomes", "top_dst_ip", "event_ids",
        ],
        [
            # 1 fail + 1 success (guardrail MUST block even if prob high)
            [
                "acme", "sshd_auth", "10.0.0.15", ws, ws + dt.timedelta(seconds=300),
                2, 1, 1, 0.5, 2 / 300.0, 1, 1, 0.0, 0.0,
                [(1000.0, "failed"), (1009.0, "success")], "ubuntu-srv", ["ev-10"],
            ],
            # 20 fails -> T1110 alert
            [
                "acme", "sshd_auth", "185.220.101.4", ws, ws + dt.timedelta(seconds=300),
                20, 20, 0, 1.0, 20 / 300.0, 1, 1, 0.0, 0.0,
                [(1000.0 + i, "failed") for i in range(20)], "ubuntu-srv", ["ev-11"],
            ],
        ],
    )
    t1078 = (
        [
            "tenant_id", "source_system", "source_ip", "window_start", "window_end",
            "total_session_count", "success_login_count", "failed_login_count",
            "success_login_ratio", "session_rate", "unique_dst_ip_count",
            "unique_dst_port_count", "dst_ip_entropy", "dst_port_entropy",
            "duration_mean", "orig_bytes_mean", "resp_bytes_mean",
            "off_hours_ratio", "flow_metrics_present", "ts_list", "top_dst_ip", "event_ids",
        ],
        [
            # 0 success logins -> guardrail MUST block T1078 even though RF scores high
            [
                "acme", "sshd_auth", "185.220.101.4", ws, ws + dt.timedelta(seconds=300),
                10, 0, 10, 0.0, 10 / 300.0, 1, 1, 0.0, 0.0,
                0.0, 0.0, 0.0, 1.0, 0, [1000.0 + i for i in range(10)], "ubuntu-srv", ["ev-20"],
            ],
            # 2 success logins, host-only (flow_metrics_present=0 -> missing_flow_metrics flag)
            [
                "acme", "sshd_auth", "198.51.100.88", ws, ws + dt.timedelta(seconds=300),
                2, 2, 0, 1.0, 2 / 300.0, 1, 1, 0.0, 0.0,
                0.0, 0.0, 0.0, 1.0, 0, [1000.0, 1010.0], "ubuntu-srv", ["ev-21"],
            ],
        ],
    )
    return _FakeReader(t1046, t1110, t1078)


def test_score_all_idempotent_guardrails_and_safe_snapshots(monkeypatch):
    pytest.importorskip("xgboost")
    pytest.importorskip("joblib")
    pytest.importorskip("sklearn")
    monkeypatch.setattr(settings, "ml_shadow_enabled", True)
    clear_registry_cache()
    clear_mode_cache()
    monkeypatch.setattr("app.ml.scorer.get_tenant_ml_modes", lambda t: {
        "T1046": "shadow", "T1110": "advisory", "T1078": "shadow",
    })

    t0 = dt.datetime(2026, 12, 12, 10, 0, tzinfo=dt.timezone.utc)
    t1 = dt.datetime(2026, 12, 12, 11, 0, tzinfo=dt.timezone.utc)

    writer1 = _FakeWriter()
    res1 = score_all("acme", t0, t1, reader=_sample_reader(), writer=writer1, lookback_days=0)
    writer2 = _FakeWriter()
    res2 = score_all("acme", t0, t1, reader=_sample_reader(), writer=writer2, lookback_days=0)

    assert res1["total_windows_scored"] == 6
    assert len(writer1.batches) == 3

    # Check deterministic score_id across repeated runs
    ids_1 = [row[0] for _, _, rows in writer1.batches for row in rows]
    ids_2 = [row[0] for _, _, rows in writer2.batches for row in rows]
    assert ids_1 == ids_2 and len(set(ids_1)) == 6

    # Check tenant isolation: different tenant -> completely different score_ids
    writer_other = _FakeWriter()
    score_all("globex", t0, t1, reader=_sample_reader(), writer=writer_other, lookback_days=0)
    ids_other = [row[0] for _, _, rows in writer_other.batches for row in rows]
    assert set(ids_1).isdisjoint(set(ids_other))

    # Inspect rows by technique
    by_tech = {}
    for table, cols, rows in writer1.batches:
        assert table == "soc.soc_ml_shadow_scores"
        assert cols == INSERT_COLUMNS
        for row in rows:
            rec = dict(zip(cols, row))
            by_tech.setdefault(rec["technique_id"], []).append(rec)

    # T1110: 10.0.0.15 blocked by guardrail, 185.220.101.4 alerts
    t1110_by_ip = {r["entity_key"]: r for r in by_tech["T1110"]}
    assert t1110_by_ip["10.0.0.15"]["guardrail_passed"] == 0
    assert t1110_by_ip["10.0.0.15"]["would_alert"] == 0
    assert t1110_by_ip["10.0.0.15"]["severity"] == "none"
    assert t1110_by_ip["185.220.101.4"]["guardrail_passed"] == 1
    assert t1110_by_ip["185.220.101.4"]["would_alert"] == 1
    assert t1110_by_ip["185.220.101.4"]["scoring_mode"] == "advisory"

    # T1078: zero-success IP blocked by guardrail; host-only IP carries missing_flow_metrics flag
    t1078_by_ip = {r["entity_key"]: r for r in by_tech["T1078"]}
    assert t1078_by_ip["185.220.101.4"]["guardrail_passed"] == 0
    assert t1078_by_ip["185.220.101.4"]["would_alert"] == 0
    snap_host = json.loads(t1078_by_ip["198.51.100.88"]["feature_snapshot"])
    assert snap_host.get("missing_flow_metrics") is True
    assert "message" not in snap_host and "user_name" not in snap_host


def test_ml_routes_enforce_lead_and_admin_rbac_for_settings_and_scoring(monkeypatch):
    analyst = CurrentUser(user_id=2, tenant_id="acme", email="a@acme.vn", role="analyst")
    lead = CurrentUser(user_id=3, tenant_id="acme", email="lead@acme.vn", role="senior_analyst")
    admin = CurrentUser(user_id=1, tenant_id="acme", email="admin@acme.vn", role="admin")

    with pytest.raises(HTTPException) as exc1:
        routes_ml.update_ml_settings(
            routes_ml.MlSettingUpdate(technique_id="T1110", mode="advisory"),
            user=analyst,
        )
    assert exc1.value.status_code == 403

    with pytest.raises(HTTPException) as exc2:
        routes_ml.trigger_ml_scoring(routes_ml.MlScoreRequest(hours=24), user=analyst)
    assert exc2.value.status_code == 403

    monkeypatch.setattr(
        routes_ml,
        "set_tenant_ml_mode",
        lambda tenant_id, tid, mode, *, actor_id: {
            "T1046": "shadow", "T1110": mode, "T1078": "shadow",
        },
    )
    out_lead = routes_ml.update_ml_settings(
        routes_ml.MlSettingUpdate(technique_id="T1110", mode="advisory"),
        user=lead,
    )
    assert out_lead["modes"]["T1110"] == "advisory"

    out = routes_ml.update_ml_settings(
        routes_ml.MlSettingUpdate(technique_id="T1110", mode="hybrid"),
        user=admin,
    )
    assert out["modes"]["T1110"] == "hybrid"
    assert out["overall_mode"] == "mixed"
    assert out["affects_alerts"] is True


def test_reports_reflect_shadow_vs_active_ml_modes():
    assert summarize_effective_mode({"T1046": "shadow", "T1110": "shadow", "T1078": "shadow"}) == ("shadow", False)
    assert summarize_effective_mode({"T1046": "advisory", "T1110": "advisory", "T1078": "advisory"}) == ("advisory", True)
    assert summarize_effective_mode({"T1046": "shadow", "T1110": "hybrid", "T1078": "shadow"}) == ("mixed", True)

    active_payload = builder.build_dashboard_summary_payload(
        tenant_id="acme",
        created_by="admin@acme.vn",
        overview_data={
            "summary": {"total_events": 100},
            "ml_shadow": {
                "mode": "mixed",
                "modes": {"T1046": "shadow", "T1110": "hybrid", "T1078": "shadow"},
                "affects_alerts": True,
                "items": [{
                    "technique_id": "T1110", "model_name": "XGBoost", "model_version": "v1.0.0",
                    "windows_scored": 10, "would_alert": 2, "alert_rate_pct": 20.0,
                    "decision_threshold": 0.80, "avg_score": 0.55, "p95_score": 0.91,
                }],
            },
        },
        hours=24,
    )
    assert active_payload["ml_shadow"]["affects_alerts"] is True
    md = renderers.render_markdown(active_payload)
    assert "T1110 · XGBoost" in md
    assert "Tích hợp Security Agent" in md
    pdf = renderers.render_pdf(active_payload)
    assert pdf.startswith(b"%PDF-1.")
