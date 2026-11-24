"""Server-side sessions, Google identity validation and TOTP primitives."""
import hashlib
import secrets
import time

import jwt
import pyotp
from cryptography.fernet import Fernet
from fastapi import HTTPException, Request

from app.config import settings
from app.db.engine import fetch_one, execute

ISSUER = "https://accounts.google.com"
COOKIE = "aes_session"
# Bounded clock skew for iat/nbf/exp; all time and signature checks stay enabled.
OIDC_CLOCK_SKEW_SECONDS = 30
_jwks = jwt.PyJWKClient("https://www.googleapis.com/oauth2/v3/certs")


def digest(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def cipher():
    if not settings.auth_encryption_key:
        raise HTTPException(503, "Chưa cấu hình AUTH_ENCRYPTION_KEY")
    return Fernet(settings.auth_encryption_key.encode())


def validate_id_token(token: str, nonce: str) -> dict:
    claims = jwt.decode(token, _jwks.get_signing_key_from_jwt(token).key,
                        algorithms=["RS256"], audience=settings.google_client_id,
                        issuer=[ISSUER, "accounts.google.com"],
                        leeway=OIDC_CLOCK_SKEW_SECONDS,
                        options={"require": ["exp", "iat", "iss", "aud", "sub", "nonce"]})
    if not secrets.compare_digest(str(claims["nonce"]), nonce):
        raise ValueError("nonce mismatch")
    if claims.get("azp", settings.google_client_id) != settings.google_client_id:
        raise ValueError("authorized party mismatch")
    if claims.get("email_verified") is not True or not claims.get("email"):
        raise ValueError("unverified email")
    return claims


def platform_email_matches(email):
    configured = settings.platform_admin_email.strip().casefold()
    return bool(settings.auth_required and configured and email
                and configured == email.strip().casefold())


def session(request: Request, *, require_mfa=True):
    raw = request.cookies.get(COOKIE, "")
    if not raw:
        raise HTTPException(401, "Cần đăng nhập Google")
    s = fetch_one("SELECT s.*, u.tenant_id, u.email, u.role, u.display_name, t.status AS tenant_status "
                  "FROM auth_sessions s JOIN users u ON u.id=s.user_id "
                  "LEFT JOIN tenants t ON t.id=u.tenant_id "
                  "WHERE s.token_hash=%s AND s.expires_at>now()",
                  (digest(raw),))
    if not s or (s.get("tenant_status") != "active"
                 and not platform_email_matches(s.get("platform_email"))):
        raise HTTPException(401, "Phiên đã hết hạn")
    if require_mfa and not s["mfa"]:
        raise HTTPException(401, "Cần xác minh TOTP")
    if request.method not in {"GET", "HEAD", "OPTIONS"}:
        check_csrf(request, s)
    return s


def check_csrf(request, s):
    if request.headers.get("origin") != settings.auth_frontend_url.rstrip("/"):
        raise HTTPException(403, "Origin không hợp lệ")
    if not secrets.compare_digest(request.headers.get("x-csrf-token", ""), s["csrf_token"]):
        raise HTTPException(403, "CSRF không hợp lệ")


def create_session(conn, response, user_id, mfa=False, platform_email=None):
    raw, csrf = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
    seconds = settings.auth_session_hours * 3600 if mfa else 600
    conn.execute("INSERT INTO auth_sessions(token_hash,user_id,csrf_token,mfa,platform_email,expires_at) "
                 "VALUES (%s,%s,%s,%s,%s,now()+%s*interval '1 second')",
                 (digest(raw), user_id, csrf, mfa, platform_email, seconds))
    response.set_cookie(COOKIE, raw, max_age=seconds, httponly=True,
                        secure=settings.auth_cookie_secure, samesite="lax", path="/")
    response.headers["Cache-Control"] = "no-store"
    conn.execute("INSERT INTO audit_log(tenant_id,user_id,action) "
                 "SELECT COALESCE(tenant_id,'__platform__'),id,%s FROM users WHERE id=%s",
                 ("auth_mfa_success" if mfa else "auth_oidc_success", user_id))


def throttle(bucket, limit=5):
    # Separate transaction: failures must not roll back attempt counters.
    row = fetch_one("INSERT INTO auth_throttle(bucket,attempts,expires_at) "
                    "VALUES (%s,1,now()+interval '5 minutes') ON CONFLICT(bucket) "
                    "DO UPDATE SET attempts=CASE WHEN auth_throttle.expires_at<now() "
                    "THEN 1 ELSE auth_throttle.attempts+1 END, "
                    "expires_at=CASE WHEN auth_throttle.expires_at<now() "
                    "THEN now()+interval '5 minutes' ELSE auth_throttle.expires_at END "
                    "RETURNING attempts", (bucket,))
    if row["attempts"] > limit:
        raise HTTPException(429, "Quá nhiều lần thử, chờ 5 phút", headers={"Retry-After": "300"})


def match_counter(secret, code, last_counter, now=None):
    counter = int((time.time() if now is None else now) // 30)
    totp = pyotp.TOTP(secret)
    for c in range(counter - 1, counter + 2):
        if c > last_counter and secrets.compare_digest(totp.at(c * 30), code):
            return c
    return None


def issue_invitation(conn, tenant, email, role):
    token = secrets.token_urlsafe(32)
    conn.execute(
        "INSERT INTO auth_invitations(token_hash, tenant_id, email, role, expires_at) "
        "VALUES (%s,%s,%s,%s,now()+interval '24 hours')",
        (digest(token), tenant, email.strip().lower(), role),
    )
    return settings.auth_frontend_url.rstrip("/") + "/login?invitation=" + token
