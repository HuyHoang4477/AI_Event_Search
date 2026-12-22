"""Kiểm thử ma trận phân quyền 3 vai trò SOC trong từng tổ chức:
  1. `analyst`        : Chuyên viên SOC — điều tra cá nhân & chỉ xem dữ liệu.
  2. `senior_analyst` : Trưởng nhóm / Trưởng ca SOC — nạp log/CSDL, duyệt YAML,
                        vận hành Collectors, chấm điểm ML, giám sát phiên điều
                        tra của thành viên (nhưng không quản lý người dùng).
  3. `admin`          : Quản trị viên — toàn bộ quyền `senior_analyst` cộng thêm
                        quản lý thành viên (/api/admin/*, /api/auth/invitations).
"""

from __future__ import annotations

import datetime as dt
import io
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app.agents.state import RunState, RunStatus
from app.api import (
    routes_chat,
    routes_collectors,
    routes_events,
    routes_ml,
    routes_reports,
)
from app.api.deps import CurrentUser, current_user
from app.main import app

ANALYST_A = CurrentUser(user_id=10, tenant_id="acme", email="a@acme.vn", role="analyst")
ANALYST_B = CurrentUser(user_id=11, tenant_id="acme", email="b@acme.vn", role="analyst")
LEAD = CurrentUser(user_id=20, tenant_id="acme", email="lead@acme.vn", role="senior_analyst")
ADMIN = CurrentUser(user_id=30, tenant_id="acme", email="admin@acme.vn", role="admin")
OTHER_TENANT_LEAD = CurrentUser(user_id=99, tenant_id="globex", email="lead@globex.com", role="senior_analyst")


@pytest.fixture
def as_user():
    state = {"user": ANALYST_A}
    app.dependency_overrides[current_user] = lambda: state["user"]
    try:
        with TestClient(app) as client:
            yield client, state
    finally:
        app.dependency_overrides.pop(current_user, None)


def test_role_flags_on_current_user():
    assert ANALYST_A.is_lead is False and ANALYST_A.is_admin is False
    assert LEAD.is_lead is True and LEAD.is_admin is False
    assert ADMIN.is_lead is True and ADMIN.is_admin is True


def test_ingest_and_yaml_authoring_blocked_for_analyst_allowed_for_lead_and_admin(as_user):
    client, state = as_user
    sample_log = "ts,user,src_ip\n2026-03-07T03:05:12Z,alice,10.0.0.1\n"

    # Analyst bị chặn mọi API nạp dữ liệu và thiết kế / lưu / xoá mẫu YAML
    state["user"] = ANALYST_A
    assert client.post(
        "/api/ingest/analyze",
        files={"file": ("s.csv", io.BytesIO(sample_log.encode()), "text/csv")},
        data={"source_key": "csv_test"},
    ).status_code == 403
    assert client.post(
        "/api/ingest/dry-run",
        json={"yaml": "id: csv_test\nversion: 1", "sample_text": sample_log},
    ).status_code == 403
    assert client.post(
        "/api/ingest/commit",
        files={"file": ("s.csv", io.BytesIO(sample_log.encode()), "text/csv")},
        data={"yaml": "id: csv_test\nversion: 1"},
    ).status_code == 403
    assert client.post(
        "/api/ingest/db-preview",
        json={"kind": "postgresql", "dsn": "postgresql://u:p@127.0.0.1:5432/db", "query": "SELECT 1 AS a"},
    ).status_code == 403
    assert client.post(
        "/api/mapping/build-yaml",
        json={
            "source_key": "csv_test",
            "format": "csv",
            "fields": [{"source_field": "ts", "target_column": "timestamp", "parse": "iso8601"}],
        },
    ).status_code == 403
    assert client.post(
        "/api/mapping/propose",
        json={"fields": [{"name": "user_name", "samples": ["alice"]}], "include_samples": False},
    ).status_code == 403
    assert client.post(
        "/api/mapping/templates",
        json={"template_key": "tpl_x", "name": "X", "yaml": "id: csv_test\nversion: 1"},
    ).status_code == 403
    assert client.delete("/api/mapping/templates/999").status_code == 403

    # Analyst vẫn đọc được danh mục cột, ECS và file mẫu (chỉ xem)
    assert client.get("/api/mapping/columns").status_code == 200
    assert client.get("/api/mapping/ecs").status_code == 200
    assert client.get("/api/ingest/samples").status_code == 200

    # Trưởng nhóm / Trưởng ca SOC (senior_analyst) và Admin đều được phép nạp & dựng YAML
    for privileged in (LEAD, ADMIN):
        state["user"] = privileged
        ra = client.post(
            "/api/ingest/analyze",
            files={"file": ("s.csv", io.BytesIO(sample_log.encode()), "text/csv")},
            data={"source_key": "csv_test"},
        )
        assert ra.status_code == 200, (privileged.role, ra.text)
        rb = client.post(
            "/api/mapping/build-yaml",
            json={
                "source_key": "csv_test",
                "format": "csv",
                "fields": [{"source_field": "ts", "target_column": "timestamp", "parse": "iso8601"}],
            },
        )
        assert rb.status_code == 200, (privileged.role, rb.text)
        rp = client.post(
            "/api/mapping/propose",
            json={"fields": [{"name": "user_name", "samples": ["alice"]}], "include_samples": False},
        )
        assert rp.status_code == 200, (privileged.role, rp.text)


def test_ml_and_collector_management_shared_by_lead_and_admin(as_user, monkeypatch):
    client, state = as_user

    monkeypatch.setattr(
        routes_ml,
        "set_tenant_ml_mode",
        lambda tenant_id, tid, mode, *, actor_id: {"T1046": "shadow", "T1110": mode, "T1078": "shadow"},
    )
    monkeypatch.setattr(routes_collectors, "fetch_one", lambda *a, **k: {"id": 7, "status": "active"})

    class _DummyConn:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def execute(self, *a, **k):
            return SimpleNamespace(
                fetchone=lambda: {"id": 1, "expires_at": dt.datetime(2026, 12, 25, tzinfo=dt.timezone.utc)}
            )

    monkeypatch.setattr(routes_collectors, "connection", lambda: _DummyConn())

    # Analyst bị chặn
    state["user"] = ANALYST_A
    assert client.put("/api/ml/settings", json={"technique_id": "T1110", "mode": "advisory"}).status_code == 403
    assert client.post("/api/ml/score", json={"hours": 24}).status_code == 403
    assert client.post("/api/collectors/enroll-codes").status_code == 403
    assert client.post("/api/collectors/7/pause").status_code == 403

    # Trưởng nhóm / Trưởng ca SOC và Admin được phép
    for privileged in (LEAD, ADMIN):
        state["user"] = privileged
        assert client.put("/api/ml/settings", json={"technique_id": "T1110", "mode": "advisory"}).status_code == 200
        assert client.post("/api/collectors/enroll-codes").status_code == 200
        assert client.post("/api/collectors/7/pause").status_code == 200


def test_user_management_remains_strictly_admin_only(as_user):
    client, state = as_user

    for non_admin in (ANALYST_A, LEAD):
        state["user"] = non_admin
        assert client.get("/api/admin/users").status_code == 403
        assert client.get("/api/admin/join-requests").status_code == 403
        assert client.post("/api/admin/join-requests/1/review", json={"decision": "approve"}).status_code == 403
        assert client.patch("/api/admin/users/10/role", json={"role": "analyst"}).status_code == 403
        assert client.post("/api/auth/invitations", json={"email": "new@acme.vn", "role": "analyst"}).status_code == 403


def test_team_session_supervision_and_analyst_isolation(as_user, monkeypatch):
    client, state = as_user

    session_a = "11111111-1111-1111-1111-111111111111"
    run_a = RunState(
        run_id="22222222-2222-2222-2222-222222222222",
        session_id=session_a,
        tenant_id="acme",
        user_id=ANALYST_A.user_id,
        prompt="Đêm qua IP nào đăng nhập thất bại nhiều nhất?",
        status=RunStatus.DONE,
        ir={
            "table": "v_auth_1m",
            "time_range": {"kind": "relative", "last": "24h"},
            "dimensions": ["source_ip"],
            "measures": [{"op": "sum", "field": "failures", "as": "total_failures"}],
        },
        sql="SELECT source_ip, sum(failures) AS total_failures FROM soc.v_auth_1m GROUP BY source_ip",
        guardrail={"passed": True, "checks": []},
        result={"columns": ["source_ip", "total_failures"], "rows": [["203.0.113.45", 42]], "row_count": 1},
    )

    sessions_db = {
        session_a: {
            "id": session_a,
            "tenant_id": "acme",
            "user_id": ANALYST_A.user_id,
            "title": run_a.prompt,
            "turn_count": 1,
            "context_json": {"entities": {"source_ip": ["203.0.113.45"]}, "findings": []},
            "created_at": dt.datetime(2026, 12, 22, 1, 0, tzinfo=dt.timezone.utc),
            "user_email": ANALYST_A.email,
            "user_display_name": "Chuyên viên A",
            "user_role": "analyst",
        }
    }

    monkeypatch.setattr(
        routes_chat.store,
        "list_sessions",
        lambda tid, uid=None, limit=50: [
            {
                **s,
                "so_luot": 1,
                "lan_cuoi": s["created_at"],
                "cau_dau": s["title"],
            }
            for s in sessions_db.values()
            if s["tenant_id"] == tid and (uid is None or s["user_id"] == uid)
        ],
    )
    monkeypatch.setattr(
        routes_chat.store,
        "get_session_meta",
        lambda sid, tid: sessions_db.get(sid) if sessions_db.get(sid, {}).get("tenant_id") == tid else None,
    )
    monkeypatch.setattr(
        routes_chat.store,
        "get_session_owner",
        lambda sid: (sessions_db[sid]["tenant_id"], sessions_db[sid]["user_id"]) if sid in sessions_db else None,
    )
    monkeypatch.setattr(
        routes_chat.store,
        "list_runs",
        lambda sid, tid, limit=50: [{"id": run_a.run_id, "status": "done", "turn_index": 1, "prompt": run_a.prompt}]
        if sid == session_a and tid == "acme"
        else [],
    )
    monkeypatch.setattr(
        routes_chat.store,
        "load_run",
        lambda rid, tid: run_a if (rid == run_a.run_id and tid == "acme") else None,
    )
    monkeypatch.setattr(routes_chat.store, "clear_session_context", lambda sid, tid: None)
    monkeypatch.setattr(routes_chat, "check_llm_quota", lambda *a, **k: None)

    monkeypatch.setattr(
        routes_events,
        "run_rows",
        lambda sql, tid: SimpleNamespace(columns=["event_id", "message"], rows=[["ev-1", "Failed password"]], row_count=1),
    )
    monkeypatch.setattr(routes_events.store, "write_audit", lambda **kw: None)
    monkeypatch.setattr(
        routes_reports.report_store,
        "create_report",
        lambda **kw: {"id": "rep-1", "report_type": kw["report_type"], "title": kw["title"]},
    )

    # 1. Chủ phiên (Analyst A) truy cập bình thường, nhưng không được xem scope=all
    state["user"] = ANALYST_A
    assert client.get("/api/sessions?scope=mine").status_code == 200
    assert client.get("/api/sessions?scope=all").status_code == 403
    own_sess = client.get(f"/api/sessions/{session_a}")
    assert own_sess.status_code == 200 and own_sess.json()["is_owner"] is True
    assert client.get(f"/api/runs/{run_a.run_id}").status_code == 200
    assert client.delete(f"/api/sessions/{session_a}/context").status_code == 200

    # 2. Analyst B cùng tổ chức bị chặn 403 khi xem/đào sâu/xuất báo cáo/gửi tiếp vào phiên của Analyst A
    state["user"] = ANALYST_B
    assert client.get("/api/sessions?scope=mine").json()["items"] == []
    assert client.get("/api/sessions?scope=all").status_code == 403
    assert client.get(f"/api/sessions/{session_a}").status_code == 403
    assert client.get(f"/api/runs/{run_a.run_id}").status_code == 403
    assert client.post(f"/api/runs/{run_a.run_id}/approve", json={}).status_code == 403
    assert client.post(f"/api/runs/{run_a.run_id}/reject", json={}).status_code == 403
    assert client.post(f"/api/runs/{run_a.run_id}/drilldown", json={"row": {"source_ip": "203.0.113.45"}}).status_code == 403
    assert client.post("/api/reports/investigation", json={"run_id": run_a.run_id}).status_code == 403
    assert client.post("/api/reports/investigation", json={"session_id": session_a}).status_code == 403
    assert client.post("/api/chat", json={"prompt": "Chèn câu hỏi", "session_id": session_a}).status_code == 403
    assert client.delete(f"/api/sessions/{session_a}/context").status_code == 403

    # 3. Trưởng ca SOC ở tổ chức khác (globex) vẫn nhận 404 (cách ly đa tổ chức)
    state["user"] = OTHER_TENANT_LEAD
    assert client.get(f"/api/sessions/{session_a}").status_code == 404
    assert client.get(f"/api/runs/{run_a.run_id}").status_code == 404

    # 4. Trưởng nhóm / Trưởng ca SOC (senior_analyst) và Admin cùng tổ chức giám sát được phiên của Analyst A
    for supervisor in (LEAD, ADMIN):
        state["user"] = supervisor
        all_resp = client.get("/api/sessions?scope=all")
        assert all_resp.status_code == 200
        items = all_resp.json()["items"]
        assert len(items) == 1
        assert items[0]["session_id"] == session_a
        assert items[0]["user_email"] == ANALYST_A.email
        assert items[0]["is_owner"] is False

        detail = client.get(f"/api/sessions/{session_a}")
        assert detail.status_code == 200
        body = detail.json()
        assert body["is_owner"] is False
        assert body["owner"]["email"] == ANALYST_A.email
        assert len(body["turns"]) == 1

        assert client.get(f"/api/runs/{run_a.run_id}").status_code == 200
        assert client.post(
            f"/api/runs/{run_a.run_id}/drilldown",
            json={"row": {"source_ip": "203.0.113.45"}},
        ).status_code == 200
        assert client.post("/api/reports/investigation", json={"run_id": run_a.run_id}).status_code == 201
        assert client.post("/api/reports/investigation", json={"session_id": session_a}).status_code == 201

        # Giám sát nhưng không được chèn câu hỏi mới hoặc xoá ngữ cảnh làm sai lệch chủ sở hữu phiên của thành viên
        assert client.post("/api/chat", json={"prompt": "Hỏi hộ", "session_id": session_a}).status_code == 403
        assert client.delete(f"/api/sessions/{session_a}/context").status_code == 403
