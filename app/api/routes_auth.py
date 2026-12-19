from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from app.api.deps import CurrentUser, authenticated_account, current_user
from app.config import settings
from app.db.engine import fetch_all, fetch_one

router = APIRouter(prefix="/api", tags=["auth"])


@router.post("/auth/login")
def login():
    raise HTTPException(410, "Đăng nhập demo đã tắt; sử dụng Google OIDC + TOTP")


@router.get("/auth/users")
def list_login_options():
    raise HTTPException(410, "Danh sách tài khoản demo đã tắt")


@router.get("/auth/me")
def me(user: CurrentUser = Depends(authenticated_account)) -> dict:
    u = fetch_one(
        "SELECT id, tenant_id, email, display_name, role FROM users "
        "WHERE id = %s AND tenant_id IS NOT DISTINCT FROM %s", (user.user_id, user.tenant_id))
    if u is None:
        # Token trỏ tới người dùng không tồn tại — coi như chưa đăng nhập.
        raise HTTPException(401, "phiên không hợp lệ")
    t = fetch_one("SELECT name FROM tenants WHERE id = %s", (u["tenant_id"],))
    profile = dict(u)
    if not settings.auth_required:
        profile.update(email=user.email, role=user.role)
    return {**profile, "is_platform_admin": user.is_platform_admin,
            "tenant_active": user.tenant_active, "tenant_name": t["name"] if t else u["tenant_id"]}


@router.get("/schema/values")
def schema_values(column: str, limit: int = 30,
                  user: CurrentUser = Depends(current_user)) -> dict:
    """Giá trị thực tế của một cột — nuôi bộ dựng bộ lọc bấm chọn.

    Dùng lại ĐÚNG hàng rào của công cụ `get_distinct_values` mà tác tử dùng:
    từ chối cột vai trò `text` và `identifier`. Không phải vì con người không
    được xem — mà vì nếu hai đường có hai luật khác nhau thì luật lỏng hơn
    mới là luật thật, và lúc đó lớp kiểm duyệt chỉ còn là trang trí.
    """
    from app.query.catalog import get_catalog
    from app.query.executor import QueryError, run_rows

    cat = get_catalog()
    col = cat.column("soc_unified_events", column)
    if col is None:
        raise HTTPException(400, f"không có cột '{column}'")
    if col.role in {"text", "meta"}:
        raise HTTPException(
            400,
            f"cột '{column}' vai trò '{col.role}' — không liệt kê giá trị được. "
            f"Cột văn bản có mỗi dòng một giá trị khác nhau, nên liệt kê nó "
            f"chính là trả về toàn bộ dữ liệu.")

    limit = max(1, min(limit, 100))
    tenant = user.tenant_id.replace("'", "''")
    try:
        r = run_rows(
            f"SELECT toString({column}) AS v, count() AS n "
            f"FROM soc.soc_unified_events "
            f"WHERE tenant_id = '{tenant}' AND {column} != '' "
            f"GROUP BY v ORDER BY n DESC LIMIT {limit}", user.tenant_id)
    except QueryError as e:
        raise HTTPException(400, str(e)[:200]) from None

    return {"column": column, "role": col.role,
            "items": [{"value": str(x[0]), "count": int(x[1])} for x in r.rows]}
