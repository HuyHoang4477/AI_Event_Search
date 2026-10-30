"""Restricted applicant sessions: never accepted by current_user()/SOC APIs."""
import secrets
from fastapi import HTTPException
from app import auth
from app.config import settings
from app.db.engine import fetch_one


def create_registration_session(conn, response, claims):
    applicant = conn.execute(
        "INSERT INTO auth_applicants(issuer,subject,email,display_name) VALUES (%s,%s,%s,%s) "
        "ON CONFLICT(issuer,subject) DO UPDATE SET email=excluded.email,display_name=excluded.display_name RETURNING id",
        (auth.ISSUER, claims["sub"], claims["email"], claims.get("name", ""))).fetchone()
    raw, csrf = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
    conn.execute("INSERT INTO auth_registration_sessions VALUES (%s,%s,%s,now()+interval '24 hours')",
                 (auth.digest(raw), applicant["id"], csrf))
    response.set_cookie(auth.COOKIE, raw, max_age=86400, httponly=True,
                        secure=settings.auth_cookie_secure, samesite="lax", path="/")


def applicant_session(request):
    raw = request.cookies.get(auth.COOKIE, "")
    if not raw:
        return None
    row = fetch_one("SELECT s.token_hash,s.csrf_token,a.id AS applicant_id,a.email,a.display_name, "
                    "r.status AS request_status,r.tenant_id,r.note "
                    "FROM auth_registration_sessions s JOIN auth_applicants a ON a.id=s.applicant_id "
                    "LEFT JOIN auth_join_requests r ON r.applicant_id=a.id "
                    "WHERE s.token_hash=%s AND s.expires_at>now()", (auth.digest(raw),))
    if row and request.method not in {"GET", "HEAD", "OPTIONS"}:
        auth.check_csrf(request, row)
    return row


def require_applicant(request):
    row = applicant_session(request)
    if not row:
        raise HTTPException(401, "Cần xác thực Google trước khi gửi yêu cầu")
    return row
