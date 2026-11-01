"""Integration with PostgreSQL; every test runs in a rolled-back transaction."""
from contextlib import contextmanager
from http.cookies import SimpleCookie
import uuid

import psycopg
import pytest
from psycopg.rows import dict_row
from fastapi.testclient import TestClient
from starlette.responses import Response
from app import auth, registration
from app.api import routes_users, routes_identity, routes_auth
from app.api.deps import CurrentUser, current_user
from app.config import settings


@pytest.fixture
def env(monkeypatch):
    from app.main import app
    try:
        conn = psycopg.connect(settings.postgres_dsn, row_factory=dict_row, connect_timeout=3)
    except psycopg.Error:
        pytest.skip("Cần PostgreSQL và migration 005_registration.sql")
    with conn:
        with conn.transaction(force_rollback=True):
            if not conn.execute("SELECT to_regclass('auth_join_requests') AS t").fetchone()["t"]:
                pytest.skip("Chạy migration 005_registration.sql")
            tenant = "test_auth_" + uuid.uuid4().hex
            conn.execute("INSERT INTO tenants(id,name) VALUES (%s,'Auth integration test')", (tenant,))
            uid = conn.execute("INSERT INTO users(tenant_id,email,role) VALUES (%s,'admin@test.invalid','admin') RETURNING id", (tenant,)).fetchone()["id"]
            admin = CurrentUser(uid, tenant, "admin@test.invalid", "admin")
            @contextmanager
            def bound():
                with conn.transaction():
                    yield conn
            one = lambda sql, params=None: conn.execute(sql, params).fetchone()
            monkeypatch.setattr(routes_users, "connection", bound)
            monkeypatch.setattr(routes_users, "fetch_all", lambda sql, params: conn.execute(sql, params).fetchall())
            monkeypatch.setattr(registration, "fetch_one", one)
            monkeypatch.setattr(auth, "fetch_one", one)
            monkeypatch.setattr(auth, "throttle", lambda *a: None)
            monkeypatch.setattr(routes_identity, "connection", bound)
            monkeypatch.setattr(routes_identity, "fetch_one", one)
            monkeypatch.setattr(routes_auth, "fetch_one", one)
            monkeypatch.setattr(settings, "auth_cookie_secure", False)
            response = Response()
            claims = {"sub": uuid.uuid4().hex, "email": "applicant@test.invalid", "name": "Applicant"}
            registration.create_registration_session(conn, response, claims)
            cookie = SimpleCookie(); cookie.load(response.headers["set-cookie"])
            applicant = conn.execute("SELECT * FROM auth_applicants WHERE subject=%s", (claims["sub"],)).fetchone()
            csrf = conn.execute("SELECT csrf_token FROM auth_registration_sessions WHERE applicant_id=%s", (applicant["id"],)).fetchone()["csrf_token"]
            headers = {"Origin": settings.auth_frontend_url, "X-CSRF-Token": csrf}
            with TestClient(app) as client:
                client.cookies.set(auth.COOKIE, cookie[auth.COOKIE].value)
                try:
                    yield client, conn, admin, applicant, headers, claims
                finally:
                    app.dependency_overrides.pop(current_user, None)


def test_applicant_cannot_access_business_or_skip_csrf(env):
    c, conn, admin, applicant, headers, claims = env
    assert c.get("/api/auth/status").json()["registration"] is True
    assert c.get("/api/auth/me").status_code == 401
    assert c.post("/api/auth/mfa/setup", headers=headers).status_code == 401
    assert c.post("/api/auth/join-request", json={"tenant_id": admin.tenant_id}).status_code == 403
    assert c.post("/api/auth/join-request", headers=headers, json={"tenant_id": "missing"}).status_code == 400


def test_approval_and_replay_and_mfa_still_required(env):
    from app.main import app
    c, conn, admin, applicant, headers, claims = env
    body = {"tenant_id": admin.tenant_id, "note": "Please approve"}
    assert c.post("/api/auth/join-request", json=body, headers=headers).status_code == 200
    assert c.post("/api/auth/join-request", json=body, headers=headers).status_code == 409
    app.dependency_overrides[current_user] = lambda: admin
    items = c.get("/api/admin/join-requests").json()["items"]
    assert len(items) == 1 and items[0]["email"] == claims["email"]
    rid = items[0]["id"]
    approve = {"decision": "approve", "role": "analyst"}
    assert c.post(f"/api/admin/join-requests/{rid}/review", json=approve).status_code == 200
    assert c.post(f"/api/admin/join-requests/{rid}/review", json=approve).status_code == 409
    user = conn.execute("SELECT u.* FROM auth_identities i JOIN users u ON u.id=i.user_id WHERE subject=%s", (claims["sub"],)).fetchone()
    assert user["tenant_id"] == admin.tenant_id and user["role"] == "analyst"
    app.dependency_overrides.pop(current_user)
    assert c.get("/api/auth/status").json()["request_status"] == "approved"
    assert c.get("/api/auth/me").status_code == 401


def test_tenant_boundary_and_admin_permissions(env):
    from app.main import app
    c, conn, admin, applicant, headers, claims = env
    c.post("/api/auth/join-request", json={"tenant_id": admin.tenant_id}, headers=headers)
    rid = conn.execute("SELECT id FROM auth_join_requests WHERE applicant_id=%s", (applicant["id"],)).fetchone()["id"]
    other_tenant = admin.tenant_id + "_other"
    conn.execute("INSERT INTO tenants(id,name) VALUES (%s,'Other test tenant')", (other_tenant,))
    other_uid = conn.execute("INSERT INTO users(tenant_id,email,role) VALUES (%s,'admin@other.invalid','admin') RETURNING id", (other_tenant,)).fetchone()["id"]
    other = CurrentUser(other_uid, other_tenant, "admin@other.invalid", "admin")
    app.dependency_overrides[current_user] = lambda: other
    assert c.get("/api/admin/join-requests").json()["items"] == []
    assert c.post(f"/api/admin/join-requests/{rid}/review", json={"decision": "approve"}).status_code == 404
    assert c.patch(f"/api/admin/users/{admin.user_id}/role", json={"role": "analyst"}).status_code == 404
    app.dependency_overrides[current_user] = lambda: CurrentUser(admin.user_id, admin.tenant_id, admin.email, "analyst")
    assert c.get("/api/admin/users").status_code == 403
    assert c.post(f"/api/admin/join-requests/{rid}/review", json={"decision": "approve"}).status_code == 403


def test_rejection_resubmit_and_role_management(env):
    from app.main import app
    c, conn, admin, applicant, headers, claims = env
    body = {"tenant_id": admin.tenant_id}
    c.post("/api/auth/join-request", json=body, headers=headers)
    rid = conn.execute("SELECT id FROM auth_join_requests WHERE applicant_id=%s", (applicant["id"],)).fetchone()["id"]
    app.dependency_overrides[current_user] = lambda: admin
    assert c.post(f"/api/admin/join-requests/{rid}/review", json={"decision": "reject"}).status_code == 200
    assert not conn.execute("SELECT 1 FROM auth_identities WHERE subject=%s", (claims["sub"],)).fetchone()
    app.dependency_overrides.pop(current_user)
    assert c.post("/api/auth/join-request", json=body, headers=headers).status_code == 200
    app.dependency_overrides[current_user] = lambda: admin
    assert c.post(f"/api/admin/join-requests/{rid}/review", json={"decision": "approve"}).status_code == 200
    uid = conn.execute("SELECT user_id FROM auth_identities WHERE subject=%s", (claims["sub"],)).fetchone()["user_id"]
    assert c.patch(f"/api/admin/users/{uid}/role", json={"role": "senior_analyst"}).status_code == 200
    assert conn.execute("SELECT role FROM users WHERE id=%s", (uid,)).fetchone()["role"] == "senior_analyst"
    assert c.patch(f"/api/admin/users/{admin.user_id}/role", json={"role": "analyst"}).status_code == 409


def test_google_registration_approval_then_totp(env, monkeypatch):
    import httpx
    import pyotp
    from app.main import app
    c, conn, admin, applicant, headers, claims = env
    tx = {"verifier": auth.cipher().encrypt(b"test-verifier").decode(),
          "nonce": "test-nonce", "invitation_hash": None}
    monkeypatch.setattr(routes_identity, "fetch_one", lambda sql, params=None:
                        tx if sql.startswith("DELETE FROM auth_oidc_transactions") else conn.execute(sql, params).fetchone())
    monkeypatch.setattr(routes_identity.httpx, "post", lambda *a, **k: httpx.Response(
        200, json={"id_token": "test-token"}, request=httpx.Request("POST", "https://example.com")))
    monkeypatch.setattr(auth, "validate_id_token", lambda *a: claims)
    c.cookies.clear()
    assert c.get("/api/auth/google/callback?state=s&code=c", follow_redirects=False).status_code == 303
    status = c.get("/api/auth/status").json()
    assert status["registration"] is True
    headers["X-CSRF-Token"] = status["csrf_token"]
    assert c.post("/api/auth/join-request", json={"tenant_id": admin.tenant_id}, headers=headers).status_code == 200
    rid = conn.execute("SELECT id FROM auth_join_requests WHERE applicant_id=%s", (applicant["id"],)).fetchone()["id"]
    app.dependency_overrides[current_user] = lambda: admin
    assert c.post(f"/api/admin/join-requests/{rid}/review", json={"decision": "approve"}).status_code == 200
    app.dependency_overrides.pop(current_user)
    c.cookies.clear()
    assert c.get("/api/auth/google/callback?state=s&code=c", follow_redirects=False).status_code == 303
    status = c.get("/api/auth/status").json()
    assert not status["authenticated"] and status["needs_setup"]
    assert c.get("/api/auth/me").status_code == 401
    headers["X-CSRF-Token"] = status["csrf_token"]
    setup = c.post("/api/auth/mfa/setup", headers=headers)
    assert setup.status_code == 200
    code = pyotp.TOTP(setup.json()["secret"]).now()
    confirmed = c.post("/api/auth/mfa/confirm", json={"code": code}, headers=headers)
    assert confirmed.status_code == 200
    assert len(confirmed.json()["recovery_codes"]) == 8
    profile = c.get("/api/auth/me").json()
    assert profile["email"] == claims["email"] and profile["tenant_id"] == admin.tenant_id
    assert c.get("/api/admin/users").status_code == 403
