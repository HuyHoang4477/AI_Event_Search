"""Diem cuoi trang thai va danh muc (muc 11.2 nhom E)."""

from __future__ import annotations

from fastapi import APIRouter, Depends

from app.api.deps import CurrentUser, current_user
from app.query.catalog import TABLES, get_catalog

router = APIRouter(prefix="/api", tags=["meta"])


@router.get("/schema")
def schema(table: str = "soc_unified_events") -> dict:
    """Danh muc cot cho bo chon truong cua giao dien."""
    cat = get_catalog()
    cols = cat.columns_of(table)
    return {
        "table": table,
        "description": TABLES.get(table, ""),
        "tables": TABLES,
        "columns": [
            {"name": c.name, "type": c.ch_type, "role": c.role,
             "description": c.description,
             "allowed_aggs": list(c.allowed_aggs),
             "filter_ops": list(c.filter_ops),
             "enum_values": list(c.enum_values) or None,
             "examples": list(c.examples) or None}
            for c in sorted(cols, key=lambda x: (x.role, x.name))],
    }


@router.get("/meta/provider")
def provider_info() -> dict:
    """Nuoi badge model trong app-shell.jsx — hien dang HARDCODE 'Qwen 2.5-3B'."""
    from app.llm.base import LLMError
    from app.llm.registry import build_provider
    from app.llm.registry import provider_info as info

    try:
        return {"available": True, **info(build_provider())}
    except LLMError as e:
        return {"available": False, "error": str(e)[:200],
                "provider": None, "model": None}


@router.get("/meta/providers")
def liet_ke_providers() -> dict:
    """Danh muc nha cung cap cho nguoi dung chon tren giao dien.

    Khoa API KHONG BAO GIO ra khoi may chu — endpoint nay chi noi nha cung
    cap nao dung duoc, khong noi khoa la gi.
    """
    from app.llm.registry import liet_ke

    items = liet_ke()
    return {
        "items": items,
        # Nha cung cap chua bat duoc van hien ra, chi la bam khong duoc: mot
        # danh sach ngan bi mat khong giai thich thi kho hon mot dong chu
        # "chua duoc bat".
        # KHONG co huong dan sua cau hinh o day: nguoi doc man hinh nay la
        # chuyen vien SOC, khong phai nguoi van hanh he thong. Ten bien can
        # them nam o `admin_hint` cua tung muc, danh cho nguoi van hanh.
    }


@router.get("/meta/models")
def liet_ke_models() -> dict:
    """Danh sach PHANG tung model mot — de giao dien lam mot hop chon duy nhat.

    Model nao chua bat duoc thi `available: false`. Model VAN HIEN RA chu
    khong bi an: an di thi nguoi dung khong biet he thong ho tro no.

    Hai truong giai thich, cho HAI NGUOI doc:
      `reason`     — cho chuyen vien SOC: trang thai va phai hoi ai.
      `admin_hint` — cho nguoi van hanh: ten bien moi truong can them.

    Khoa API khong bao gio ra khoi may chu — endpoint nay chi noi CO hay CHUA,
    khong noi khoa la gi.
    """
    from app.llm.registry import liet_ke_model

    items = liet_ke_model()
    return {
        "items": items,
        "available_count": sum(1 for x in items if x["available"]),
        "total": len(items),
        # KHONG co huong dan sua .env o day: nguoi doc man hinh nay la
        # chuyen vien SOC, khong phai nguoi van hanh he thong. Ten bien can
        # them nam o `admin_hint` cua tung muc, danh cho nguoi van hanh.
    }


@router.get("/meta/time-bounds")
def time_bounds(user: CurrentUser = Depends(current_user)) -> dict:
    """Su kien cu nhat/moi nhat — mac dinh cho bo chon thoi gian.

    Du lieu la log lich su, nen "24 gio qua" tinh theo gio may tinh se tra ve
    RONG. Giao dien phai biet moc nay de hien dung.
    """
    from app.config import settings
    from app.query.executor import QueryError, run_aggregate

    try:
        r = run_aggregate(
            "SELECT min(timestamp) AS lo, max(timestamp) AS hi, count() AS n "
            "FROM soc.soc_unified_events", user.tenant_id, verified=True)
    except QueryError as e:
        return {"available": False, "error": str(e)[:200]}
    lo, hi, n = r.rows[0] if r.rows else (None, None, 0)
    return {"available": lo is not None,
            "min": lo.isoformat() if lo else None,
            "max": hi.isoformat() if hi else None,
            "event_count": n,
            "time_anchor_mode": settings.time_anchor_mode}


@router.get("/health")
def health() -> dict:
    return {"status": "ok"}
