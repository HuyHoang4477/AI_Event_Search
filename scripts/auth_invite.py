"""Local operator bootstrap: python -m scripts.auth_invite --tenant acme --email you@gmail.com --role admin."""
import argparse
import sys
from app.auth import issue_invitation
from app.db.engine import connection


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--tenant", required=True)
    p.add_argument("--email", required=True)
    p.add_argument("--role", choices=["analyst", "senior_analyst", "admin"], default="analyst")
    args = p.parse_args()
    with connection() as conn:
        if not conn.execute("SELECT id FROM tenants WHERE id=%s AND status='active'",
                            (args.tenant,)).fetchone():
            p.error("Tenant chưa tồn tại hoặc đã bị khóa")
        url = issue_invitation(conn, args.tenant, args.email, args.role)
    print(url)
    print("Lời mời hết hạn sau 24 giờ. Không chia sẻ ngoài người nhận.")


if __name__ == "__main__":
    main()
