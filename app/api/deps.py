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
    tenant_id: str
    email: str
    role: str


def current_user(request: Request) -> CurrentUser:
    """Resolve a server-side session that has completed MFA."""
    if not settings.auth_required:
        return CurrentUser(
            user_id=settings.auth_dev_user_id,
            tenant_id=settings.auth_dev_tenant_id,
            email=settings.auth_dev_email,
            role=settings.auth_dev_role,
        )
    from app.auth import session
    s = session(request)
    return CurrentUser(user_id=s["user_id"], tenant_id=s["tenant_id"],
                       email=s["email"], role=s["role"])


def graph_context() -> GraphContext:
    return build_graph_context()


def build_graph_context(kind: str | None = None, model: str | None = None) -> GraphContext:
    from app.llm.registry import build_provider
    provider = build_provider(model=model, kind=kind)
    sec_model = settings.security_llm_model if not (kind or model) else None
    return GraphContext(provider=provider,
                        security_provider=build_provider(model=sec_model) if sec_model else provider,
                        catalog=get_catalog(), cfg=settings)
