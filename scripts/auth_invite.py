"""Local operator bootstrap: python -m scripts.auth_invite --tenant acme --email you@gmail.com --role admin."""
import argparse
import secrets
import sys
from urllib.parse import urlencode
from app.auth import digest
from app.config import settings
from app.db.engine import execute, fetch_one


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--tenant", required=True)
    p.add_argument("--email", required=True)
    p.add_argument("--role", choices=["analyst", "senior_analyst", "admin"], default="analyst")
    args = p.parse_args()
    if not fetch_one("SELECT id FROM tenants WHERE id=%s AND status='active'", (args.tenant,)):
        p.error("Tenant chưa tồn tại hoặc đã bị khóa")
    token = secrets.token_urlsafe(32)
    execute("INSERT INTO auth_invitations VALUES (%s,%s,%s,%s,now()+interval '24 hours',NULL)",
            (digest(token), args.tenant, args.email.strip().lower(), args.role))
    print(settings.auth_frontend_url.rstrip("/") + "/login?" + urlencode({"invitation": token}))
    print("Lời mời hết hạn sau 24 giờ. Không chia sẻ ngoài người nhận.")


if __name__ == "__main__":
    main()
