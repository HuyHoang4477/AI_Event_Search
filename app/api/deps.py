"""Phu thuoc dung chung cho cac router.

Diem quan trong nhat: `tenant_id` LUON lay tu phien dang nhap, khong bao gio
tu than yeu cau. Day la lop chan thu nhat trong bon lop cach ly khach hang
(muc 2G.5) — ba lop con lai: danh muc dat tenant_id la `meta` nen AI khong loc
duoc, bo dich SQL tu chen, va ROW POLICY cua ClickHouse.
"""

from __future__ import annotations

from dataclasses import dataclass

from fastapi import Depends, Header, HTTPException

from app.agents.graph import GraphContext
from app.config import settings
from app.query.catalog import get_catalog


@dataclass
class CurrentUser:
    user_id: int
    tenant_id: str
    email: str
    role: str


def current_user(authorization: str | None = Header(default=None)) -> CurrentUser:
    """Xac dinh nguoi dung tu token.

    TAM THOI: chua co dang nhap that, doc tu header `Authorization: Bearer
    <tenant>:<user_id>`. Doi sang JWT that la doi duy nhat ham nay.
    """
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(401, "thieu header Authorization")
    token = authorization.split(" ", 1)[1].strip()
    parts = token.split(":")
    if len(parts) != 2:
        raise HTTPException(401, "token khong hop le")
    tenant, uid = parts
    try:
        user_id = int(uid)
    except ValueError:
        raise HTTPException(401, "token khong hop le") from None
    return CurrentUser(user_id=user_id, tenant_id=tenant,
                       email="", role="analyst")


def graph_context() -> GraphContext:
    """Boi canh mac dinh, dung lam Depends() cua FastAPI.

    Khong nhan tham so: moi tham so o day se thanh QUERY PARAM cua moi endpoint
    dung no. Lua chon mo hinh den tu THAN yeu cau, nen di qua
    `build_graph_context()` ben duoi.
    """
    return build_graph_context()


def build_graph_context(kind: str | None = None,
                        model: str | None = None) -> GraphContext:
    """Dung boi canh chay cho mot luot.

    `kind`/`model` la lua chon cua NGUOI DUNG tren giao dien; bo trong thi
    dung cau hinh trong .env. Khoa API khong di qua duong nay — registry tu
    tra trong .env theo `kind`.
    """
    from app.llm.registry import build_provider

    provider = build_provider(model=model, kind=kind)
    # Mo hinh rieng cho tac tu an ninh chi ap khi nguoi dung KHONG tu chon.
    # Ho chon gemini ma he thong van goi deepseek-reasoner cho phan ket luan
    # thi bang so sanh giua cac nha cung cap thanh vo nghia — mot nua luot
    # chay la mo hinh khac.
    sec_model = settings.security_llm_model if not (kind or model) else None
    return GraphContext(
        provider=provider,
        security_provider=(build_provider(model=sec_model) if sec_model
                           else provider),
        catalog=get_catalog(),
        cfg=settings,
    )
