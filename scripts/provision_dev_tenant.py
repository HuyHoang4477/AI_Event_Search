"""Provision a local-only tenant and virtual administrator."""
import argparse
import re
import sys

from pathlib import Path
import yaml

from app.config import settings
from app.data.registry import ensure_rule, ensure_source
from app.db.engine import connection
from app.tenants import create_tenant

LAB_SOURCE_KEYS = ("sshd_auth", "zeek_conn", "winsec_logon", "apache_access")


def seed_lab_mappings(tenant: str) -> list[str]:
    """Ensure standard collector source mappings are registered & approved for the lab tenant."""
    mappings_dir = Path(__file__).resolve().parents[1] / "mappings" / "sources"
    approved: list[str] = []
    for key in LAB_SOURCE_KEYS:
        path = mappings_dir / f"{key}.yaml"
        if not path.exists():
            continue
        yaml_text = path.read_text(encoding="utf-8-sig")
        parsed = yaml.safe_load(yaml_text) or {}
        display_name = str(parsed.get("display_name") or key)
        fmt = str((parsed.get("parse") or {}).get("format") or "text")
        version = int(parsed.get("version") or 1)
        source_id = ensure_source(tenant, key, display_name, fmt)
        if source_id is not None and ensure_rule(source_id, yaml_text, version) is not None:
            approved.append(key)
    return approved


def provision(name: str) -> int:
    if settings.auth_required or settings.app_env not in {"development", "test"}:
        raise RuntimeError("Virtual tenants require AUTH_REQUIRED=false in development/test")
    if settings.auth_dev_user_id != 0:
        raise ValueError("Set AUTH_DEV_USER_ID=0 to resolve the provisioned admin by email")

    tenant = settings.auth_dev_tenant_id
    email = settings.auth_dev_email.strip().lower()
    if not re.fullmatch(r"[a-z][a-z0-9_-]{0,99}", tenant):
        raise ValueError("AUTH_DEV_TENANT_ID must be a lowercase tenant slug")
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
        raise ValueError("AUTH_DEV_EMAIL must be a valid email address")

    # Tenant provisioning also creates an invitation; bypass-mode uses the
    # local user row directly, so consume that invitation immediately.
    create_tenant(tenant, name, email)
    with connection() as conn:
        existing = conn.execute(
            "SELECT u.id FROM users u JOIN auth_identities i ON i.user_id=u.id "
            "WHERE lower(u.email)=lower(%s) LIMIT 1",
            (email,),
        ).fetchone()
        if existing:
            raise ValueError("The configured dev email is already linked to a Google identity")
        conn.execute(
            "UPDATE auth_invitations SET consumed_at=COALESCE(consumed_at,now()) "
            "WHERE tenant_id=%s AND lower(email)=lower(%s) AND role='admin' "
            "AND consumed_at IS NULL",
            (tenant, email),
        )
        user = conn.execute(
            "INSERT INTO users(tenant_id,email,display_name,role) VALUES (%s,%s,%s,'admin') "
            "ON CONFLICT (tenant_id,email) DO UPDATE SET "
            "display_name=EXCLUDED.display_name,role='admin' RETURNING id",
            (tenant, email, "Local development administrator"),
        ).fetchone()
        user_id = user["id"]
    seed_lab_mappings(tenant)
    return user_id


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--name", default="AES Local Lab", help="Display name for the virtual tenant")
    args = parser.parse_args()
    user_id = provision(args.name)
    print(f"Virtual tenant '{settings.auth_dev_tenant_id}' ready; admin user id={user_id}.")


if __name__ == "__main__":
    main()
