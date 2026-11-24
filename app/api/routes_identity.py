"""Google OIDC + mandatory TOTP. Invitations provision existing tenants only."""
import base64
import io
import logging
import secrets
from urllib.parse import urlencode

import httpx
import pyotp
import qrcode
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, Field

from app import auth, registration
from app.api.deps import CurrentUser, current_user
from app.config import settings
from app.db.engine import connection, execute, fetch_one

router = APIRouter(prefix="/api/auth", tags=["identity"])
log = logging.getLogger("aes.auth")


@router.get("/google/start")
def start(request: Request, invitation: str = ""):
    if not settings.google_client_id or not settings.google_client_secret:
        raise HTTPException(503, "Chưa cấu hình Google OAuth client")
    auth.cipher()  # fail before redirect when encryption is not configured
    auth.throttle("oidc:" + request.client.host, 30)
    state, browser, nonce, verifier = [secrets.token_urlsafe(32) for _ in range(4)]
    execute("INSERT INTO auth_oidc_transactions VALUES (%s,%s,%s,%s,%s,now()+interval '10 minutes')",
            (auth.digest(state), auth.digest(browser), nonce,
             auth.cipher().encrypt(verifier.encode()).decode(),
             auth.digest(invitation) if invitation else None))
    challenge = base64.urlsafe_b64encode(bytes.fromhex(auth.digest(verifier))).rstrip(b"=").decode()
    r = RedirectResponse("https://accounts.google.com/o/oauth2/v2/auth?" + urlencode({
        "client_id": settings.google_client_id, "redirect_uri": settings.google_redirect_uri,
        "response_type": "code", "scope": "openid email profile", "state": state,
        "nonce": nonce, "code_challenge": challenge, "code_challenge_method": "S256"}))
    r.set_cookie("aes_oidc", browser, max_age=600, httponly=True,
                 secure=settings.auth_cookie_secure, samesite="lax", path="/api/auth")
    r.headers["Cache-Control"] = "no-store"
    return r


@router.get("/google/callback")
def callback(request: Request, state: str = "", code: str = "", error: str = ""):
    # Atomic consumption prevents simultaneous callback replay.
    tx = fetch_one("DELETE FROM auth_oidc_transactions WHERE state_hash=%s "
                   "AND browser_hash=%s AND expires_at>now() RETURNING *",
                   (auth.digest(state), auth.digest(request.cookies.get("aes_oidc", ""))))
    if not tx or error or not code:
        raise HTTPException(400, "OIDC không hợp lệ hoặc đã hết hạn; đăng nhập lại")
    stage = "decrypt_verifier"
    try:
        verifier = auth.cipher().decrypt(tx["verifier"].encode()).decode()
        stage = "token_exchange"
        result = httpx.post("https://oauth2.googleapis.com/token", data={
            "code": code, "client_id": settings.google_client_id,
            "client_secret": settings.google_client_secret,
            "redirect_uri": settings.google_redirect_uri, "grant_type": "authorization_code",
            "code_verifier": verifier}, timeout=15)
        result.raise_for_status()
        stage = "validate_id_token"
        claims = auth.validate_id_token(result.json()["id_token"], tx["nonce"])
    except Exception as exc:
        reason = type(exc).__name__
        advice = {
            "decrypt_verifier": "Khóa mã hóa có thể đã đổi; bắt đầu lại đăng nhập.",
            "token_exchange": "Không đổi được code Google; bắt đầu lại đăng nhập.",
            "validate_id_token": "ID token không hợp lệ; kiểm tra cấu hình và đồng hồ máy.",
        }[stage]
        if reason == "ImmatureSignatureError":
            advice = "Đồng bộ giờ Windows rồi đăng nhập lại; token đi trước giờ backend quá 30 giây."
        if isinstance(exc, httpx.HTTPStatusError):
            # Never expose provider descriptions, token, code, URL or exception text.
            try:
                provider_error = exc.response.json().get("error")
            except (ValueError, AttributeError):
                provider_error = None
            if provider_error in {"invalid_client", "invalid_grant", "redirect_uri_mismatch"}:
                reason = provider_error
                advice = {
                    "invalid_client": "Client ID/secret không hợp lệ hoặc không cùng OAuth client.",
                    "invalid_grant": "Code hết hạn, đã dùng hoặc PKCE không khớp; đăng nhập lại từ đầu.",
                    "redirect_uri_mismatch": "GOOGLE_REDIRECT_URI không khớp cấu hình Google.",
                }[reason]
        log.warning("Google OIDC failed stage=%s reason=%s", stage, reason)
        raise HTTPException(400, {
            "code": "GOOGLE_OIDC_FAILED", "stage": stage, "reason": reason,
            "message": advice,
        }) from None
    response = RedirectResponse(settings.auth_frontend_url.rstrip("/") + "/login", status_code=303)
    platform_email = claims["email"] if auth.platform_email_matches(claims["email"]) else None
    with connection() as conn:
        conn.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", (claims["sub"],))
        identity = conn.execute("SELECT user_id FROM auth_identities WHERE issuer=%s AND subject=%s",
                                (auth.ISSUER, claims["sub"])).fetchone()
        if identity:
            uid = identity["user_id"]
        elif platform_email and not tx["invitation_hash"]:
            uid = conn.execute("INSERT INTO users(tenant_id,email,display_name,role) "
                               "VALUES (NULL,%s,%s,'analyst') RETURNING id",
                               (platform_email.strip().lower(), claims.get("name", ""))).fetchone()["id"]
            conn.execute("INSERT INTO auth_identities VALUES (%s,%s,%s)", (uid, auth.ISSUER, claims["sub"]))
        else:
            if not tx["invitation_hash"]:
                registration.create_registration_session(conn, response, claims)
                response.delete_cookie("aes_oidc", path="/api/auth")
                return response
            invite = conn.execute("SELECT i.* FROM auth_invitations i JOIN tenants t ON t.id=i.tenant_id "
                                  "WHERE token_hash=%s AND consumed_at IS NULL AND expires_at>now() "
                                  "AND t.status='active' FOR UPDATE OF i", (tx["invitation_hash"],)).fetchone()
            if not invite:
                raise HTTPException(403, "Lời mời không tồn tại, hết hạn, đã dùng hoặc tenant bị khóa. Tạo lời mời mới.")
            if invite["email"].strip().casefold() != claims["email"].strip().casefold():
                raise HTTPException(403, "Email Google vừa chọn không khớp email nhận lời mời. Chọn đúng tài khoản Google hoặc tạo lời mời đúng email.")
            # Explicit invitation authorizes binding an existing local account.
            user = conn.execute("SELECT id FROM users WHERE tenant_id=%s AND lower(email)=lower(%s)",
                                (invite["tenant_id"], invite["email"])).fetchone()
            if not user:
                user = conn.execute("INSERT INTO users(tenant_id,email,display_name,role) "
                                    "VALUES (%s,%s,%s,%s) RETURNING id",
                                    (invite["tenant_id"], claims["email"], claims.get("name", ""), invite["role"])).fetchone()
            uid = user["id"]
            if conn.execute("SELECT 1 FROM auth_identities WHERE user_id=%s", (uid,)).fetchone():
                raise HTTPException(409, "Tài khoản đã liên kết Google khác")
            conn.execute("INSERT INTO auth_identities VALUES (%s,%s,%s)", (uid, auth.ISSUER, claims["sub"]))
            if invite["role"] == "admin":
                conn.execute("UPDATE users SET role='admin' WHERE id=%s", (uid,))
            conn.execute("UPDATE auth_invitations SET consumed_at=now() WHERE token_hash=%s", (invite["token_hash"],))
        active = conn.execute("SELECT 1 FROM users u JOIN tenants t ON t.id=u.tenant_id "
                              "WHERE u.id=%s AND t.status='active'", (uid,)).fetchone()
        if not active and not platform_email:
            raise HTTPException(403, "Tenant đã bị khóa")
        conn.execute("DELETE FROM auth_sessions WHERE token_hash=%s",
                     (auth.digest(request.cookies.get(auth.COOKIE, "")),))
        auth.create_session(conn, response, uid, platform_email=platform_email)
    response.delete_cookie("aes_oidc", path="/api/auth")
    return response


@router.get("/status")
def status(request: Request, response: Response):
    if not settings.auth_required:
        response.headers["Cache-Control"] = "no-store"
        return {
            "authenticated": True,
            "auth_required": False,
            "csrf_token": "dev-auth-disabled",
            "email": settings.auth_dev_email,
        }
    applicant = registration.applicant_session(request)
    if applicant:
        return {"authenticated": False, "registration": True,
                "csrf_token": applicant["csrf_token"], "email": applicant["email"],
                "request_status": applicant["request_status"], "tenant_id": applicant["tenant_id"]}
    s = auth.session(request, require_mfa=False)
    response.headers["Cache-Control"] = "no-store"
    t = fetch_one("SELECT enabled FROM auth_totp WHERE user_id=%s", (s["user_id"],))
    return {"authenticated": s["mfa"], "needs_setup": not t or not t["enabled"],
            "csrf_token": s["csrf_token"], "email": s["email"]}


@router.post("/mfa/setup")
def setup(request: Request, response: Response):
    s = auth.session(request, require_mfa=False)
    with connection() as conn:
        # Serialize enrollment against concurrent setup/confirm requests.
        conn.execute("SELECT id FROM users WHERE id=%s FOR UPDATE", (s["user_id"],))
        t = conn.execute("SELECT * FROM auth_totp WHERE user_id=%s", (s["user_id"],)).fetchone()
        if t and t["enabled"]:
            raise HTTPException(409, "TOTP đã được kích hoạt")
        secret = pyotp.random_base32()
        conn.execute("INSERT INTO auth_totp(user_id,secret,setup_expires_at) VALUES (%s,%s,now()+interval '10 minutes') "
                     "ON CONFLICT(user_id) DO UPDATE SET secret=excluded.secret, setup_expires_at=excluded.setup_expires_at",
                     (s["user_id"], auth.cipher().encrypt(secret.encode()).decode()))
    uri = pyotp.TOTP(secret).provisioning_uri(s["email"], issuer_name="AI Event Search")
    buf = io.BytesIO()
    from qrcode.image.svg import SvgPathImage
    qrcode.make(uri, image_factory=SvgPathImage).save(buf)
    response.headers["Cache-Control"] = "no-store"
    return {"secret": secret, "qr_data_url": "data:image/svg+xml;base64," + base64.b64encode(buf.getvalue()).decode()}


class Code(BaseModel):
    code: str = Field(min_length=6, max_length=64)


def finish_mfa(request, response, code, *, confirm=False, recovery=False):
    s = auth.session(request, require_mfa=False)
    if s["mfa"]:
        raise HTTPException(409, "Phiên đã xác thực")
    auth.throttle("mfa-user:" + str(s["user_id"]))
    auth.throttle("mfa-ip:" + request.client.host, 30)
    codes = []
    with connection() as conn:
        conn.execute("SELECT id FROM users WHERE id=%s FOR UPDATE", (s["user_id"],))
        live = conn.execute("SELECT * FROM auth_sessions WHERE token_hash=%s AND expires_at>now() FOR UPDATE",
                            (s["token_hash"],)).fetchone()
        if not live:
            raise HTTPException(401, "Phiên đã hết hạn")
        t = conn.execute("SELECT *, setup_expires_at>now() AS setup_valid FROM auth_totp WHERE user_id=%s FOR UPDATE",
                         (s["user_id"],)).fetchone()
        if not t or (confirm and (t["enabled"] or not t["setup_valid"])) or (not confirm and not t["enabled"]):
            raise HTTPException(409, "Trạng thái thiết lập TOTP không hợp lệ")
        if recovery:
            used = conn.execute("DELETE FROM auth_recovery_codes WHERE user_id=%s AND code_hash=%s RETURNING code_hash",
                                (s["user_id"], auth.digest(code))).fetchone()
            if not used:
                raise HTTPException(400, "Mã không hợp lệ")
        else:
            counter = auth.match_counter(auth.cipher().decrypt(t["secret"].encode()).decode(), code, t["last_counter"])
            if counter is None:
                raise HTTPException(400, "Mã sai hoặc đã sử dụng; chờ mã mới")
            conn.execute("UPDATE auth_totp SET enabled=true,last_counter=%s WHERE user_id=%s", (counter, s["user_id"]))
        if confirm:
            codes = [secrets.token_hex(10) for _ in range(8)]
            for c in codes:
                conn.execute("INSERT INTO auth_recovery_codes VALUES (%s,%s)", (s["user_id"], auth.digest(c)))
        conn.execute("DELETE FROM auth_sessions WHERE token_hash=%s", (s["token_hash"],))
        auth.create_session(conn, response, s["user_id"], mfa=True,
                            platform_email=live.get("platform_email"))
    return {"authenticated": True, "recovery_codes": codes}


@router.post("/mfa/confirm")
def confirm(req: Code, request: Request, response: Response):
    return finish_mfa(request, response, req.code, confirm=True)


@router.post("/mfa/verify")
def verify(req: Code, request: Request, response: Response):
    return finish_mfa(request, response, req.code)


@router.post("/mfa/recovery")
def recovery(req: Code, request: Request, response: Response):
    return finish_mfa(request, response, req.code, recovery=True)


@router.post("/logout")
def logout(request: Request, response: Response):
    if not settings.auth_required:
        response.delete_cookie(auth.COOKIE, path="/")
        return {"ok": True}
    applicant = registration.applicant_session(request)
    if applicant:
        execute("DELETE FROM auth_registration_sessions WHERE token_hash=%s", (applicant["token_hash"],))
        response.delete_cookie(auth.COOKIE, path="/")
        return {"ok": True}
    s = auth.session(request, require_mfa=False)
    execute("DELETE FROM auth_sessions WHERE token_hash=%s", (s["token_hash"],))
    response.delete_cookie(auth.COOKIE, path="/")
    return {"ok": True}


class Invitation(BaseModel):
    email: str = Field(min_length=3, max_length=200)
    role: str = Field(default="analyst", pattern="^(analyst|senior_analyst|admin)$")


@router.post("/invitations")
def invitation(req: Invitation, response: Response, user: CurrentUser = Depends(current_user)):
    if user.role != "admin":
        raise HTTPException(403, "Chỉ admin được mời người dùng")
    token = secrets.token_urlsafe(32)
    execute("INSERT INTO auth_invitations VALUES (%s,%s,%s,%s,now()+interval '24 hours',NULL)",
            (auth.digest(token), user.tenant_id, req.email.strip().lower(), req.role))
    response.headers["Cache-Control"] = "no-store"
    return {"url": settings.auth_frontend_url.rstrip("/") + "/login?invitation=" + token}
