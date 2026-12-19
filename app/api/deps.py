"""Phu thuoc dung chung cho cac router.

Diem quan trong nhat: `tenant_id` LUON lay tu phien dang nhap, khong bao gio
tu than yeu cau. Day la lop chan thu nhat trong bon lop cach ly khach hang
(muc 2G.5) — ba lop con lai: danh muc dat tenant_id la `meta` nen AI khong loc
duoc, bo dich SQL tu chen, va ROW POLICY cua ClickHouse.
"""

from __future__ import annotations

from dataclasses import dataclass

from fastapi import Depends, Header, HTTPException, Request

from app.agents.graph import GraphContext
from app.config import settings
from app.query.catalog import get_catalog


@dataclass
class CurrentUser:
    user_id: int
    tenant_id: str | None
    email: str
    role: str
    is_platform_admin: bool = False
    tenant_active: bool = True


def authenticated_account(request: Request) -> CurrentUser:
    """Resolve a server-side session that has completed MFA."""
    if not settings.auth_required:
        from app.db.engine import fetch_one

        if settings.auth_dev_user_id == 0:
            row = fetch_one(
                "SELECT u.id FROM users u JOIN tenants t ON t.id=u.tenant_id "
                "WHERE u.tenant_id=%s AND lower(u.email)=lower(%s) AND t.status='active'",
                (settings.auth_dev_tenant_id, settings.auth_dev_email),
            )
        else:
            row = fetch_one(
                "SELECT u.id FROM users u JOIN tenants t ON t.id=u.tenant_id "
                "WHERE u.id=%s AND u.tenant_id=%s AND t.status='active'",
                (settings.auth_dev_user_id, settings.auth_dev_tenant_id),
            )
        if row is None:
            raise HTTPException(503, "Tài khoản dev chưa được tạo trong tenant đang hoạt động")
        return CurrentUser(
            user_id=row["id"],
            tenant_id=settings.auth_dev_tenant_id,
            email=settings.auth_dev_email,
            role=settings.auth_dev_role,
        )
    from app.auth import platform_email_matches, session
    s = session(request)
    return CurrentUser(user_id=s["user_id"], tenant_id=s["tenant_id"],
                       email=s["email"], role=s["role"],
                       is_platform_admin=platform_email_matches(s.get("platform_email")),
                       tenant_active=s["tenant_status"] == "active")


def current_user(account: CurrentUser = Depends(authenticated_account)) -> CurrentUser:
    if not account.tenant_id or not account.tenant_active:
        raise HTTPException(403, "Cần tư cách thành viên của một công ty đang hoạt động")
    return account


def graph_context() -> GraphContext:
    return build_graph_context()


_PROVIDERS: dict[tuple, object] = {}


def _provider(kind: str | None = None, model: str | None = None):
    """Dùng lại provider (và HTTP client bên trong) giữa các request.

    ĐO ĐƯỢC: dựng provider mới mỗi request làm lượt LLM đầu tiên mất ~9 giây
    (mở kết nối mới) thay vì ~1 giây. Provider chỉ giữ client HTTP, không giữ
    trạng thái hội thoại, nên dùng chung giữa các luồng là an toàn. `fake` có
    trạng thái (hàng đợi câu trả lời) nên không dùng chung.
    """
    from app.llm.registry import build_provider
    key = (kind, model, settings.llm_provider, settings.llm_model,
           settings.llm_base_url, settings.llm_api_key)
    p = _PROVIDERS.get(key)
    if p is None:
        p = build_provider(model=model, kind=kind)
        if getattr(p, "name", "") != "fake":
            _PROVIDERS[key] = p
    return p


def build_graph_context(kind: str | None = None, model: str | None = None) -> GraphContext:
    provider = _provider(kind, model)
    sec_model = settings.security_llm_model if not (kind or model) else None
    return GraphContext(provider=provider,
                        security_provider=_provider(None, sec_model) if sec_model else provider,
                        catalog=get_catalog(), cfg=settings)


def warm_up() -> None:
    """Làm nóng DNS + kết nối LLM lúc khởi động (chạy ở luồng nền)."""
    import logging
    from urllib.parse import urlparse
    log = logging.getLogger("aes")
    try:
        from app.llm import netcache
        netcache.install()
        p = _provider()
        host = urlparse(getattr(p, "base_url", "") or "").hostname
        if host:
            s = netcache.warm(host)
            log.info("llm.warm_up dns host=%s seconds=%.1f", host, s)
    except Exception as e:  # noqa: BLE001
        logging.getLogger("aes").warning("llm.warm_up failed: %s", str(e)[:150])
