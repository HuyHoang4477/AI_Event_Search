"""Company lifecycle management for the Google-authenticated platform administrator."""
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from app.api.deps import CurrentUser, authenticated_account
from app.auth import issue_invitation
from app.db.engine import connection, fetch_all
from app.tenants import create_tenant


def platform_admin(account: CurrentUser = Depends(authenticated_account)):
    if not account.is_platform_admin:
        raise HTTPException(403, "Cần quyền quản trị hệ thống")
    return account


router = APIRouter(prefix="/api/platform/companies", tags=["platform"],
                   dependencies=[Depends(platform_admin)])


class AdminInvite(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    email: str = Field(max_length=200, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class NewCompany(AdminInvite):
    id: str = Field(pattern=r"^[a-z][a-z0-9_-]{0,99}$")
    name: str = Field(min_length=1, max_length=200)


class CompanyStatus(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: Literal["active", "suspended"]


@router.get("")
def companies():
    return {"items": fetch_all(
        "SELECT id,name,status,provisioning IS NOT NULL AS pending FROM tenants ORDER BY name,id")}


@router.post("", status_code=201)
def create(body: NewCompany, actor: CurrentUser = Depends(platform_admin)):
    try:
        url = create_tenant(body.id, body.name, body.email, actor_id=actor.user_id)
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from None
    if not url:
        raise HTTPException(409, "Công ty đã hoạt động. Chọn công ty trong danh sách để tạo lời mời.")
    return {"id": body.id, "url": url}


def lock_company(conn, tenant):
    row = conn.execute("SELECT status, provisioning IS NOT NULL AS pending FROM tenants "
                       "WHERE id=%s FOR UPDATE", (tenant,)).fetchone()
    if not row:
        raise HTTPException(404, "Không tìm thấy công ty")
    if row["pending"]:
        raise HTTPException(409, "Công ty đang cấp phát. Gửi lại biểu mẫu tạo với thông tin ban đầu.")
    return row


@router.patch("/{tenant}/status")
def change_status(tenant: str, body: CompanyStatus, actor: CurrentUser = Depends(platform_admin)):
    with connection() as conn:
        row = lock_company(conn, tenant)
        if row["status"] != body.status:
            conn.execute("UPDATE tenants SET status=%s WHERE id=%s", (body.status, tenant))
            conn.execute("INSERT INTO audit_log(tenant_id,user_id,action,prompt) VALUES "
                         "(%s,%s,'tenant_status_changed',%s)", (tenant, actor.user_id, body.status))
    return {"status": body.status}


@router.post("/{tenant}/admin-invitations", status_code=201)
def invite(tenant: str, body: AdminInvite, actor: CurrentUser = Depends(platform_admin)):
    with connection() as conn:
        if lock_company(conn, tenant)["status"] != "active":
            raise HTTPException(409, "Kích hoạt công ty trước khi mời quản trị viên.")
        email = body.email.lower()
        if conn.execute("SELECT 1 FROM users u JOIN auth_identities i ON i.user_id=u.id "
                        "WHERE lower(u.email)=%s LIMIT 1", (email,)).fetchone():
            raise HTTPException(409, "Email đã liên kết tài khoản. Việc đổi vai trò thực hiện trong công ty.")
        url = issue_invitation(conn, tenant, email, "admin")
        conn.execute("INSERT INTO audit_log(tenant_id,user_id,action,prompt) VALUES "
                     "(%s,%s,'tenant_admin_invited',%s)", (tenant, actor.user_id, email))
    return {"url": url}
