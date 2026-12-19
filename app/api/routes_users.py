"""Self-service access requests and tenant-scoped administrator management."""
from typing import Literal
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from app import auth, registration
from app.api.deps import CurrentUser, current_user
from app.config import settings
from app.db.engine import connection, fetch_all

router = APIRouter(prefix="/api", tags=["users"])
Role = Literal["analyst", "senior_analyst", "admin"]


def admin_user(user: CurrentUser = Depends(current_user)):
    if user.role != "admin":
        raise HTTPException(403, "Chỉ quản trị viên được quản lý người dùng")
    return user


def lock_admin(conn, user):
    conn.execute("SELECT id FROM tenants WHERE id=%s FOR UPDATE", (user.tenant_id,))
    actor = conn.execute("SELECT role FROM users WHERE id=%s AND tenant_id=%s",
                         (user.user_id, user.tenant_id)).fetchone()
    if not actor or (settings.auth_required and actor["role"] != "admin"):
        raise HTTPException(403, "Quyền quản trị đã thay đổi; tải lại trang")


class JoinRequest(BaseModel):
    tenant_id: str = Field(min_length=1, max_length=100)
    note: str = Field(default="", max_length=500)


@router.post("/auth/join-request")
def submit_request(body: JoinRequest, request: Request):
    s = registration.require_applicant(request)
    auth.throttle("join:" + str(s["applicant_id"]), 5)
    with connection() as conn:
        conn.execute("SELECT id FROM auth_applicants WHERE id=%s FOR UPDATE", (s["applicant_id"],))
        tenant = conn.execute("SELECT id FROM tenants WHERE id=%s AND status='active'", (body.tenant_id.strip(),)).fetchone()
        if not tenant:
            raise HTTPException(400, "Mã tổ chức không hợp lệ. Liên hệ quản trị viên để nhận mã.")
        old = conn.execute("SELECT status FROM auth_join_requests WHERE applicant_id=%s", (s["applicant_id"],)).fetchone()
        if old and old["status"] in {"approved", "pending"}:
            raise HTTPException(409, "Yêu cầu đã được gửi hoặc phê duyệt")
        conn.execute("INSERT INTO auth_join_requests(applicant_id,tenant_id,note) VALUES (%s,%s,%s) "
                     "ON CONFLICT(applicant_id) DO UPDATE SET tenant_id=excluded.tenant_id,note=excluded.note, "
                     "status='pending',created_at=now(),reviewed_at=NULL,reviewed_by=NULL",
                     (s["applicant_id"], tenant["id"], body.note))
        conn.execute("INSERT INTO audit_log(tenant_id,action) VALUES (%s,'join_requested')", (tenant["id"],))
    return {"status": "pending"}


@router.get("/admin/join-requests")
def requests(user: CurrentUser = Depends(admin_user)):
    return {"items": fetch_all("SELECT r.id,r.status,r.note,r.created_at,r.reviewed_at,a.email,a.display_name "
                               "FROM auth_join_requests r JOIN auth_applicants a ON a.id=r.applicant_id "
                               "WHERE r.tenant_id=%s ORDER BY r.created_at DESC LIMIT 200", (user.tenant_id,))}


class Review(BaseModel):
    decision: Literal["approve", "reject"]
    role: Role = "analyst"


@router.post("/admin/join-requests/{request_id}/review")
def review(request_id: int, body: Review, user: CurrentUser = Depends(admin_user)):
    with connection() as conn:
        # Serializes role/membership changes within this tenant.
        lock_admin(conn, user)
        r = conn.execute("SELECT r.*,a.issuer,a.subject,a.email,a.display_name "
                         "FROM auth_join_requests r JOIN auth_applicants a ON a.id=r.applicant_id "
                         "WHERE r.id=%s AND r.tenant_id=%s FOR UPDATE OF r,a", (request_id, user.tenant_id)).fetchone()
        if not r:
            raise HTTPException(404, "Không có yêu cầu trong tổ chức của bạn")
        if r["status"] != "pending":
            raise HTTPException(409, "Yêu cầu đã được xử lý")
        if body.decision == "approve":
            linked = conn.execute("SELECT user_id FROM auth_identities WHERE issuer=%s AND subject=%s",
                                  (r["issuer"], r["subject"])).fetchone()
            if linked:
                raise HTTPException(409, "Danh tính Google đã được liên kết; không thể cấp thêm tổ chức")
            existing = conn.execute("SELECT id,role FROM users WHERE tenant_id=%s AND lower(email)=lower(%s) FOR UPDATE",
                                    (user.tenant_id, r["email"])).fetchone()
            if existing:
                if conn.execute("SELECT 1 FROM auth_identities WHERE user_id=%s", (existing["id"],)).fetchone():
                    raise HTTPException(409, "Email đã liên kết danh tính Google khác")
                uid = existing["id"]
                conn.execute("UPDATE users SET role=%s WHERE id=%s", (body.role, uid))
            else:
                uid = conn.execute("INSERT INTO users(tenant_id,email,display_name,role) VALUES (%s,%s,%s,%s) RETURNING id",
                                   (user.tenant_id, r["email"], r["display_name"], body.role)).fetchone()["id"]
            conn.execute("INSERT INTO auth_identities VALUES (%s,%s,%s)", (uid, r["issuer"], r["subject"]))
        state = "approved" if body.decision == "approve" else "rejected"
        conn.execute("UPDATE auth_join_requests SET status=%s,reviewed_by=%s,reviewed_at=now() WHERE id=%s",
                     (state, user.user_id, request_id))
        conn.execute("INSERT INTO audit_log(tenant_id,user_id,action,prompt) VALUES (%s,%s,%s,%s)",
                     (user.tenant_id, user.user_id, "join_" + state, "request_id=" + str(request_id)))
    return {"status": state}


@router.get("/admin/users")
def users(user: CurrentUser = Depends(admin_user)):
    return {"items": fetch_all("SELECT u.id,u.email,u.display_name,u.role,u.created_at, "
                               "EXISTS(SELECT 1 FROM auth_identities i WHERE i.user_id=u.id) AS linked "
                               "FROM users u WHERE u.tenant_id=%s ORDER BY u.id LIMIT 500", (user.tenant_id,))}


class ChangeRole(BaseModel):
    role: Role


@router.patch("/admin/users/{user_id}/role")
def change_role(user_id: int, body: ChangeRole, user: CurrentUser = Depends(admin_user)):
    if user_id == user.user_id:
        raise HTTPException(409, "Không thể tự thay đổi vai trò của mình")
    with connection() as conn:
        lock_admin(conn, user)
        target = conn.execute("SELECT id,role FROM users WHERE id=%s AND tenant_id=%s FOR UPDATE", (user_id, user.tenant_id)).fetchone()
        if not target:
            raise HTTPException(404, "Không có người dùng trong tổ chức của bạn")
        conn.execute("UPDATE users SET role=%s WHERE id=%s", (body.role, user_id))
        conn.execute("INSERT INTO audit_log(tenant_id,user_id,action,prompt) VALUES (%s,%s,'user_role_changed',%s)",
                     (user.tenant_id, user.user_id, "user_id=" + str(user_id) + ";role=" + body.role))
    return {"ok": True}
