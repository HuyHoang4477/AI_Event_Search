"""Unit & API tests cho phân hệ Xuất Báo cáo (app/reports & routes_reports)."""

from __future__ import annotations

import datetime as dt
import json
import uuid

import pytest
from fastapi.testclient import TestClient

from app.agents.state import RunState, RunStatus
from app.api import routes_reports
from app.api.deps import CurrentUser, current_user
from app.main import app
from app.reports import builder, renderers


def _sample_run(*, tenant_id: str = "acme", status: RunStatus = RunStatus.DONE,
                edited_sql: str = "") -> RunState:
    return RunState(
        run_id=str(uuid.uuid4()),
        session_id=str(uuid.uuid4()),
        tenant_id=tenant_id,
        turn_index=1,
        prompt="IP nào đăng nhập thất bại nhiều nhất trong 24 giờ qua?",
        language="vi",
        status=status,
        sql="SELECT source_ip, count() AS fails FROM soc.soc_unified_events GROUP BY source_ip",
        edited_sql=edited_sql,
        approved_by=2,
        approved_at=dt.datetime(2026, 12, 6, 10, 0, tzinfo=dt.timezone.utc),
        guardrail={"ok": True, "reasons": []},
        result={
            "columns": ["source_ip", "fails"],
            "rows": [["203.0.113.45", 128], ["198.51.100.12", 42]],
            "row_count": 2,
        },
        answer={
            "answer": "IP 203.0.113.45 có 128 lần đăng nhập thất bại.",
            "highlights": ["Tập trung vào tài khoản admin", "Khớp mẫu T1110 Brute Force"],
        },
        assessment={
            "severity": "high",
            "summary": "Phát hiện dấu hiệu dò mật khẩu từ IP 203.0.113.45.",
            "findings": [
                {
                    "technique_id": "T1110",
                    "name": "Brute Force",
                    "detail": "128 lần thất bại liên tiếp trong 10 phút",
                }
            ],
            "recommendations": ["Tạm chặn IP 203.0.113.45 trên firewall", "Kiểm tra tài khoản đích"],
        },
        evidence_verification={"ok": True, "issues": []},
        llm_provider="openai",
        llm_model="gpt-4o-mini",
    )


def test_build_investigation_payload_deterministic_and_prefers_edited_sql():
    now = dt.datetime(2026, 12, 6, 12, 0, tzinfo=dt.timezone.utc)
    run = _sample_run(edited_sql="SELECT source_ip, count() FROM soc.soc_unified_events LIMIT 10")
    p1 = builder.build_investigation_payload(
        tenant_id="acme", created_by="analyst@acme.vn", runs=[run], generated_at=now
    )
    p2 = builder.build_investigation_payload(
        tenant_id="acme", created_by="analyst@acme.vn", runs=[run], generated_at=now
    )

    assert p1["integrity"]["content_sha256"] == p2["integrity"]["content_sha256"]
    assert len(p1["integrity"]["content_sha256"]) == 64
    turn = p1["turns"][0]
    assert turn["query_transparency"]["sql_edited_by_human"] is True
    assert "LIMIT 10" in turn["query_transparency"]["sql_executed"]
    assert turn["executive_summary"]["evidence_verified"] is True
    assert p1["metadata"]["raw_logs_included"] is False


def test_build_investigation_rejects_unfinished_or_cross_tenant_run():
    pending = _sample_run(status=RunStatus.AWAITING_APPROVAL)
    with pytest.raises(ValueError, match="chưa hoàn thành"):
        builder.build_investigation_payload(
            tenant_id="acme", created_by="a@acme.vn", runs=[pending]
        )

    other = _sample_run(tenant_id="globex")
    with pytest.raises(PermissionError):
        builder.build_investigation_payload(
            tenant_id="acme", created_by="a@acme.vn", runs=[other]
        )


def test_render_pdf_markdown_json_for_investigation_and_summary():
    run = _sample_run()
    inv_payload = builder.build_investigation_payload(
        tenant_id="acme", created_by="analyst@acme.vn", runs=[run]
    )

    pdf_bytes = renderers.render_pdf(inv_payload)
    assert pdf_bytes.startswith(b"%PDF-1.")
    assert len(pdf_bytes) > 1500

    md = renderers.render_markdown(inv_payload)
    assert "203.0.113.45" in md
    assert "T1110" in md
    assert "```sql" in md

    parsed = json.loads(renderers.render_json(inv_payload).decode("utf-8"))
    assert parsed["integrity"]["content_sha256"] == inv_payload["integrity"]["content_sha256"]

    sum_payload = builder.build_dashboard_summary_payload(
        tenant_id="acme",
        created_by="analyst@acme.vn",
        overview_data={
            "summary": {"total_events": 1200, "distinct_ips": 14, "failures": 180, "successes": 1020},
            "signals": [{"technique_id": "T1110", "name": "Brute Force", "tactic": "Credential Access", "triggered": True, "count": 3}],
            "ml_shadow": {
                "mode": "shadow",
                "affects_alerts": False,
                "items": [{
                    "model_name": "LightGBM", "model_version": "v2.1.0-shadow",
                    "windows_scored": 40, "would_alert": 2, "alert_rate_pct": 5.0,
                    "decision_threshold": 0.95, "avg_score": 0.12, "p95_score": 0.96,
                }],
            },
        },
        hours=24,
    )
    assert sum_payload["ml_shadow"]["affects_alerts"] is False
    sum_pdf = renderers.render_pdf(sum_payload)
    assert sum_pdf.startswith(b"%PDF-1.")
    sum_md = renderers.render_markdown(sum_payload)
    assert "không tạo cảnh báo" in sum_md.lower()


def test_render_safe_csv_prevents_formula_injection_and_adds_bom():
    csv_text = renderers.render_safe_csv(
        ["col1", "col2"],
        [
            ["=CMD|' /C calc'!A0", "+1+1"],
            ["-2*3", "@SUM(A1:A2)"],
            ["normal", None],
        ],
    )
    assert csv_text.startswith("\ufeff")
    assert "'=CMD" in csv_text
    assert "'+1+1" in csv_text
    assert "'-2*3" in csv_text
    assert "'@SUM(A1:A2)" in csv_text


def test_reports_api_create_download_and_tenant_isolation(monkeypatch):
    stored: dict[str, dict] = {}
    audits: list[dict] = []
    sample = _sample_run(tenant_id="acme")

    monkeypatch.setattr(
        routes_reports.run_store, "load_run",
        lambda rid, tid: sample if (rid == sample.run_id and tid == "acme") else None,
    )

    def fake_create(**kwargs):
        rid = str(uuid.uuid4())
        rec = {
            "id": rid,
            "tenant_id": kwargs["tenant_id"],
            "created_by": kwargs["created_by"],
            "author_name": "analyst@acme.vn",
            "report_type": kwargs["report_type"],
            "source_run_id": kwargs["source_run_id"],
            "source_session_id": kwargs["source_session_id"],
            "title": kwargs["title"],
            "filters": kwargs["filters"],
            "content_sha256": kwargs["payload"]["integrity"]["content_sha256"],
            "created_at": "2026-12-06T12:00:00+00:00",
            "payload": kwargs["payload"],
        }
        stored[rid] = rec
        return {k: v for k, v in rec.items() if k != "payload"}

    monkeypatch.setattr(routes_reports.report_store, "create_report", fake_create)
    monkeypatch.setattr(
        routes_reports.report_store, "get_report",
        lambda tid, rid: stored[rid] if rid in stored and stored[rid]["tenant_id"] == tid else None,
    )
    monkeypatch.setattr(
        routes_reports, "write_audit",
        lambda **kwargs: audits.append(kwargs),
    )

    acme_user = CurrentUser(user_id=1, tenant_id="acme", email="analyst@acme.vn", role="analyst")
    globex_user = CurrentUser(user_id=2, tenant_id="globex", email="analyst@globex.com", role="analyst")

    app.dependency_overrides[current_user] = lambda: acme_user
    try:
        client = TestClient(app)
        resp = client.post("/api/reports/investigation", json={"run_id": sample.run_id})
        assert resp.status_code == 201
        report_id = resp.json()["id"]

        pdf_resp = client.get(f"/api/reports/{report_id}/download?format=pdf")
        assert pdf_resp.status_code == 200
        assert pdf_resp.headers["content-type"] == "application/pdf"
        assert pdf_resp.content.startswith(b"%PDF-1.")
        assert pdf_resp.headers["x-report-sha256"] == resp.json()["content_sha256"]

        md_resp = client.get(f"/api/reports/{report_id}/download?format=md")
        assert md_resp.status_code == 200
        assert "203.0.113.45" in md_resp.text

        assert any(a["action"] == "report_download" for a in audits)

        # Cách ly tenant: globex không được tải báo cáo của acme.
        app.dependency_overrides[current_user] = lambda: globex_user
        denied = client.get(f"/api/reports/{report_id}/download?format=pdf")
        assert denied.status_code == 404
    finally:
        app.dependency_overrides.pop(current_user, None)


def test_reports_summary_endpoint_calls_dashboard_overview_without_ml_range(monkeypatch):
    from app.api import routes_dashboard as d
    from app.data import health
    from app.detect import probes

    d._ov_cache.clear()
    monkeypatch.setattr(d, "_now", lambda t: dt.datetime(2026, 12, 6, tzinfo=dt.timezone.utc))
    monkeypatch.setattr(d, "_q", lambda sql, tenant: [[10, 2, 3, 4, 1, 5, 5, 6]] if "tong_su_kien" in sql else [])
    monkeypatch.setattr(d, "fetch_all", lambda *a, **k: [])
    monkeypatch.setattr(health, "source_health", lambda tenant: [])
    monkeypatch.setattr(probes, "run_all", lambda tenant, t0, t1, **kw: [])
    monkeypatch.setattr(
        routes_reports.report_store,
        "create_report",
        lambda **kwargs: {
            "id": "rep-summary-1",
            "report_type": kwargs["report_type"],
            "title": kwargs["title"],
            "content_sha256": kwargs["payload"]["integrity"]["content_sha256"],
        },
    )

    user = CurrentUser(user_id=1, tenant_id="acme", email="analyst@acme.vn", role="analyst")
    app.dependency_overrides[current_user] = lambda: user
    try:
        client = TestClient(app)
        resp = client.post("/api/reports/summary", json={"hours": 24, "source": "", "hide_system": True})
        assert resp.status_code == 201
        assert resp.json()["report_type"] == "dashboard_summary"
    finally:
        app.dependency_overrides.pop(current_user, None)
        d._ov_cache.clear()
