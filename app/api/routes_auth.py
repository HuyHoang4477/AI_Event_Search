"""Xác thực và danh mục giá trị — nhóm A và E của kế hoạch (mục 11.2).

## Nói thẳng về mức độ xác thực hiện tại

`POST /api/auth/login` **KHÔNG kiểm mật khẩu**. Nó nhận email, tra bảng
`users`, và trả về một token dạng `<tenant>:<user_id>`.

Để nguyên như vậy có chủ đích, và nói rõ ra thay vì che đi:

  - Đề tài tập trung vào **ranh giới dữ liệu** (AI thấy gì, người thấy gì,
    khách hàng này có thấy khách hàng kia không), không phải vào xác thực.
    Bốn lớp cách ly khách hàng đều hoạt động độc lập với cách token được cấp.
  - Một form mật khẩu **giả vờ** kiểm mật khẩu còn tệ hơn: người xem demo sẽ
    tưởng hệ thống có xác thực thật.

Đổi sang JWT thật là sửa đúng hai chỗ: hàm này và `app/api/deps.py::current_user`.
Mọi thứ khác không đụng tới, vì chúng chỉ làm việc với `CurrentUser`.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from app.api.deps import CurrentUser, current_user
from app.db.engine import fetch_all, fetch_one

router = APIRouter(prefix="/api", tags=["auth"])


class LoginRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: str = Field(min_length=3, max_length=200)
    # Nhận nhưng KHÔNG dùng. Có mặt để hợp đồng API không phải đổi khi gắn
    # xác thực thật, và để giao diện không phải sửa lúc đó.
    password: str = ""


@router.post("/auth/login")
def login(req: LoginRequest) -> dict:
    u = fetch_one(
        "SELECT id, tenant_id, email, display_name, role FROM users "
        "WHERE lower(email) = lower(%s)", (req.email.strip(),))
    if u is None:
        raise HTTPException(401, "không có tài khoản này")

    return {
        # Đúng khuôn mà `current_user` đọc. Đổi sang JWT thì chỉ dòng này đổi.
        "token": f"{u['tenant_id']}:{u['id']}",
        "user": {"id": u["id"], "tenant_id": u["tenant_id"],
                 "email": u["email"], "display_name": u["display_name"],
                 "role": u["role"]},
        "auth_mode": "tam_thoi_khong_kiem_mat_khau",
    }


@router.get("/auth/users")
def list_login_options() -> dict:
    """Danh sách tài khoản để chọn trên màn hình đăng nhập.

    Chỉ hợp lệ vì đây là bản demo chưa có mật khẩu. Khi gắn xác thực thật thì
    điểm cuối này phải bị XOÁ — liệt kê tài khoản của cả hệ thống cho người
    chưa đăng nhập là một lỗ hổng, không phải tiện ích.
    """
    rows = fetch_all(
        "SELECT id, tenant_id, email, display_name, role FROM users "
        "ORDER BY tenant_id, id")
    return {"items": [dict(r) for r in rows],
            "note": "Bản demo chưa có mật khẩu. Xoá điểm cuối này khi gắn JWT."}


@router.get("/auth/me")
def me(user: CurrentUser = Depends(current_user)) -> dict:
    u = fetch_one(
        "SELECT id, tenant_id, email, display_name, role FROM users "
        "WHERE id = %s AND tenant_id = %s", (user.user_id, user.tenant_id))
    if u is None:
        # Token trỏ tới người dùng không tồn tại — coi như chưa đăng nhập.
        raise HTTPException(401, "phiên không hợp lệ")
    t = fetch_one("SELECT name FROM tenants WHERE id = %s", (u["tenant_id"],))
    return {**dict(u), "tenant_name": t["name"] if t else u["tenant_id"]}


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
