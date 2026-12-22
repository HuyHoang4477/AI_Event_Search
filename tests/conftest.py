"""HTTP integration fixtures for server-side sessions."""
import secrets

import pytest


@pytest.fixture(scope="module")
def session_headers():
    from app.auth import COOKIE, digest
    from app.config import settings
    from app.db.engine import connection

    headers = {}
    token_hashes = []
    admin_email = f"ci-{secrets.token_hex(8)}@example.test"
    with connection() as conn:
        admin_id = conn.execute(
            "INSERT INTO users (tenant_id, email, role) VALUES ('acme', %s, 'admin') RETURNING id",
            (admin_email,),
        ).fetchone()["id"]
        lead_id = conn.execute(
            "INSERT INTO users (tenant_id, email, display_name, role) "
            "VALUES ('acme', 'lead@acme.vn', 'Trưởng ca ACME', 'senior_analyst') "
            "ON CONFLICT (tenant_id, email) DO UPDATE SET role = 'senior_analyst' RETURNING id"
        ).fetchone()["id"]
        users = {
            row["tenant_id"]: row["id"]
            for row in conn.execute(
                "SELECT DISTINCT ON (tenant_id) tenant_id, id FROM users "
                "WHERE tenant_id IN ('acme', 'globex') AND role = 'analyst' ORDER BY tenant_id, id"
            )
        }
        assert set(users) == {"acme", "globex"}
        for account, user_id in {**users, "acme_lead": lead_id, "acme_admin": admin_id}.items():
            raw, csrf = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
            token_hash = digest(raw)
            conn.execute(
                "INSERT INTO auth_sessions (token_hash, user_id, csrf_token, mfa, expires_at) "
                "VALUES (%s, %s, %s, true, now() + interval '1 hour')",
                (token_hash, user_id, csrf),
            )
            token_hashes.append(token_hash)
            headers[account] = {
                "Cookie": f"{COOKIE}={raw}",
                "Origin": settings.auth_frontend_origins[0],
                "X-CSRF-Token": csrf,
            }
    yield headers
    with connection() as conn:
        conn.execute("DELETE FROM auth_sessions WHERE token_hash = ANY(%s)", (token_hashes,))
        conn.execute("DELETE FROM users WHERE id = %s", (admin_id,))
