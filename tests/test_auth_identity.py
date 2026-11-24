import pytest
import pyotp
from fastapi import HTTPException
from fastapi.testclient import TestClient
from starlette.requests import Request
from app import auth
from app.config import settings


def request(method="GET", headers=(), cookie=True):
    return Request({"type": "http", "method": method, "path": "/", "headers":
                    [(b"cookie", b"aes_session=opaque")] * cookie + list(headers)})


def test_totp_window_and_replay():
    secret = pyotp.random_base32()
    code = pyotp.TOTP(secret).at(3000)
    assert auth.match_counter(secret, code, 99, now=3000) == 100
    assert auth.match_counter(secret, code, 100, now=3000) is None
    assert auth.match_counter(secret, code, 99, now=3090) is None
    assert auth.match_counter(secret, "invalid", -1, now=3000) is None


def test_pending_mfa_and_csrf(monkeypatch):
    s = {"mfa": False, "csrf_token": "csrf", "tenant_status": "active"}
    monkeypatch.setattr(auth, "fetch_one", lambda *a: s)
    with pytest.raises(HTTPException) as e:
        auth.session(request())
    assert e.value.status_code == 401
    assert auth.session(request(), require_mfa=False) is s
    s["mfa"] = True
    with pytest.raises(HTTPException) as e:
        auth.session(request("POST"))
    assert e.value.status_code == 403
    headers = [(b"origin", settings.auth_frontend_url.encode()), (b"x-csrf-token", b"csrf")]
    assert auth.session(request("POST", headers)) is s


def test_demo_token_disabled():
    from app.main import app
    with TestClient(app) as c:
        assert c.post("/api/auth/login", json={"email": "analyst@acme.vn"}).status_code == 410
        assert c.get("/api/auth/users").status_code == 410
        assert c.get("/api/auth/me", headers={"Authorization": "Bearer acme:1"}).status_code == 401


def test_expired_session(monkeypatch):
    monkeypatch.setattr(auth, "fetch_one", lambda *a: None)
    with pytest.raises(HTTPException) as e:
        auth.session(request())
    assert e.value.status_code == 401


def test_claim_validation(monkeypatch):
    class Key:
        key = "key"
    monkeypatch.setattr(auth._jwks, "get_signing_key_from_jwt", lambda t: Key())
    claims = {"nonce": "nonce", "email": "test@example.com", "email_verified": True}
    monkeypatch.setattr(auth.jwt, "decode", lambda *a, **k: claims)
    assert auth.validate_id_token("token", "nonce") is claims
    with pytest.raises(ValueError):
        auth.validate_id_token("token", "wrong")
    claims["email_verified"] = False
    with pytest.raises(ValueError):
        auth.validate_id_token("token", "nonce")


def test_real_signature_audience_and_expiry(monkeypatch):
    import time
    import jwt
    from cryptography.hazmat.primitives.asymmetric import rsa
    private = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    class Key:
        key = private.public_key()
    monkeypatch.setattr(auth._jwks, "get_signing_key_from_jwt", lambda t: Key())
    monkeypatch.setattr(settings, "google_client_id", "client")
    claims = {"iss": auth.ISSUER, "aud": "client", "sub": "subject", "nonce": "nonce",
              "iat": int(time.time()), "exp": int(time.time()) + 300,
              "email": "a@example.com", "email_verified": True}
    token = lambda: jwt.encode(claims, private, algorithm="RS256")
    assert auth.validate_id_token(token(), "nonce")["sub"] == "subject"
    claims["aud"] = "attacker"
    with pytest.raises(jwt.InvalidAudienceError):
        auth.validate_id_token(token(), "nonce")
    claims["aud"] = "client"
    claims["exp"] = int(time.time()) - 100
    with pytest.raises(jwt.ExpiredSignatureError):
        auth.validate_id_token(token(), "nonce")
    claims["exp"] = int(time.time()) + 300
    claims["iat"] = int(time.time()) + 15
    assert auth.validate_id_token(token(), "nonce")["sub"] == "subject"
    claims["iat"] = int(time.time()) + 120
    with pytest.raises(jwt.ImmatureSignatureError):
        auth.validate_id_token(token(), "nonce")
    claims["iat"] = int(time.time())
    claims["nbf"] = int(time.time()) + 15
    assert auth.validate_id_token(token(), "nonce")["sub"] == "subject"
    claims["nbf"] = int(time.time()) + 120
    with pytest.raises(jwt.ImmatureSignatureError):
        auth.validate_id_token(token(), "nonce")


def test_invalid_callback_does_not_exchange_token(monkeypatch):
    from app.main import app
    from app.api import routes_identity
    monkeypatch.setattr(routes_identity, "fetch_one", lambda *a: None)
    monkeypatch.setattr(routes_identity.httpx, "post", lambda *a, **k: pytest.fail("unexpected token exchange"))
    with TestClient(app) as c:
        assert c.get("/api/auth/google/callback?state=invalid&code=x").status_code == 400


def test_rate_limit(monkeypatch):
    monkeypatch.setattr(auth, "fetch_one", lambda *a: {"attempts": 6})
    with pytest.raises(HTTPException) as e:
        auth.throttle("test")
    assert e.value.status_code == 429


def test_session_cookie_flags(monkeypatch):
    from starlette.responses import Response
    class Conn:
        def execute(self, *args):
            pass
    monkeypatch.setattr(settings, "auth_cookie_secure", True)
    r = Response()
    auth.create_session(Conn(), r, 1)
    cookie = r.headers["set-cookie"]
    assert "HttpOnly" in cookie and "Secure" in cookie and "SameSite=lax" in cookie


@pytest.mark.parametrize("provider_error", ["invalid_client", "invalid_grant", "redirect_uri_mismatch"])
def test_callback_exchange_error_is_safe(monkeypatch, provider_error):
    import httpx
    from cryptography.fernet import Fernet
    from app.main import app
    from app.api import routes_identity as routes
    monkeypatch.setattr(settings, "auth_encryption_key", Fernet.generate_key().decode())
    tx = {"verifier": auth.cipher().encrypt(b"verifier").decode(), "nonce": "nonce"}
    monkeypatch.setattr(routes, "fetch_one", lambda *a: tx)
    def exchange(*a, **kw):
        return httpx.Response(400, json={"error": provider_error, "error_description": "SECRET_SENTINEL"},
                              request=httpx.Request("POST", "https://oauth2.googleapis.com/token"))
    monkeypatch.setattr(routes.httpx, "post", exchange)
    with TestClient(app) as c:
        response = c.get("/api/auth/google/callback?state=s&code=SECRET_CODE")
    assert response.status_code == 400
    assert response.json()["detail"]["reason"] == provider_error
    assert response.json()["detail"]["stage"] == "token_exchange"
    assert "SECRET" not in response.text


def test_callback_id_token_error_is_safe(monkeypatch):
    import httpx
    import jwt
    from cryptography.fernet import Fernet
    from app.main import app
    from app.api import routes_identity as routes
    monkeypatch.setattr(settings, "auth_encryption_key", Fernet.generate_key().decode())
    monkeypatch.setattr(routes, "fetch_one", lambda *a: {
        "verifier": auth.cipher().encrypt(b"verifier").decode(), "nonce": "nonce"})
    monkeypatch.setattr(routes.httpx, "post", lambda *a, **k: httpx.Response(
        200, json={"id_token": "SECRET_TOKEN"}, request=httpx.Request("POST", "https://example.com")))
    def invalid(*a):
        raise jwt.InvalidAudienceError("SECRET_SENTINEL")
    monkeypatch.setattr(auth, "validate_id_token", invalid)
    with TestClient(app) as c:
        response = c.get("/api/auth/google/callback?state=s&code=c")
    assert response.json()["detail"]["reason"] == "InvalidAudienceError"
    assert response.json()["detail"]["stage"] == "validate_id_token"
    assert "SECRET" not in response.text
