"""Integration test for a disposable, migrated PostgreSQL + ClickHouse pair.

Set AES_TEST_TENANT_PROVISIONING=1 only for a disposable stack. The test
creates tenants, access policies and test events in those databases.
"""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import os
from urllib.parse import parse_qs, urlsplit
from uuid import uuid4

import clickhouse_connect
import pytest

from app.auth import digest
from app.config import settings
from app.data.pipeline import admin_client
from app.db.engine import connection
from app import tenants as cli


@pytest.mark.parametrize("tenant,name,email", [
    ("bad/sl ug", "Tenant", "admin@example.com"),
    ("valid", "  ", "admin@example.com"),
    ("valid", "Tenant", "missing-domain"),
])
def test_invalid_input_before_connecting(tenant, name, email):
    with pytest.raises(ValueError):
        cli.create_tenant(tenant, name, email)


@pytest.mark.skipif(os.getenv("AES_TEST_TENANT_PROVISIONING") != "1",
                    reason="requires disposable PostgreSQL and ClickHouse")
def test_resume_isolation_and_single_invitation(monkeypatch):
    tenant = f"qa-{uuid4().hex[:12]}"
    name, email = "Công ty QA", f"{tenant}@example.com"
    with monkeypatch.context() as patch:
        def interrupt(*args, **kwargs):
            raise RuntimeError("simulated interruption")
        patch.setattr(cli, "_verify", interrupt)
        with pytest.raises(RuntimeError, match="simulated interruption"):
            cli.create_tenant(tenant, name, email)

    with connection() as conn:
        assert conn.execute("SELECT status FROM tenants WHERE id=%s",
                            (tenant,)).fetchone()["status"] == "suspended"
        assert not conn.execute("SELECT 1 FROM auth_invitations WHERE tenant_id=%s",
                                (tenant,)).fetchone()
    with pytest.raises(ValueError):
        cli.create_tenant(tenant, name, "other@example.com")

    # A fixed timestamp before the demo data keeps Acme's latest-event
    # anchor stable for the investigation tests.
    with closing(admin_client()) as admin:
        for owner in (tenant, "acme"):
            admin.command("INSERT INTO soc.soc_unified_events (tenant_id, event_id, timestamp) "
                          f"VALUES ('{owner}', '{tenant}', '2026-03-01 00:00:00')")
    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(lambda _: cli.create_tenant(tenant, name, email), range(2)))
    assert results.count(None) == 1
    url = next(value for value in results if value)
    token = parse_qs(urlsplit(url).query)["invitation"][0]

    with connection() as conn:
        invitations = conn.execute(
            "SELECT token_hash, email, role, expires_at > now() AS valid "
            "FROM auth_invitations WHERE tenant_id=%s", (tenant,)).fetchall()
        assert invitations == [{"token_hash": digest(token), "email": email,
                                "role": "admin", "valid": True}]
    for owner in (tenant, "acme"):
        for credentials in (settings.clickhouse_ai_credentials,
                            settings.clickhouse_explorer_credentials):
            user, password = credentials(owner)
            with closing(clickhouse_connect.get_client(
                    host=settings.clickhouse_host, port=settings.clickhouse_port,
                    username=user, password=password)) as reader:
                rows = reader.query("SELECT tenant_id FROM soc.soc_unified_events "
                                    "WHERE event_id={marker:String}",
                                    parameters={"marker": tenant}).result_rows
                assert rows == [(owner,)]

    with connection() as conn:
        conn.execute("UPDATE tenants SET status='suspended' WHERE id=%s", (tenant,))
    with pytest.raises(ValueError):
        cli.create_tenant(tenant, name, email)
