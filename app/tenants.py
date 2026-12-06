"""Provision a company and its first administrator."""
import hashlib
import re
from contextlib import closing

import clickhouse_connect
from clickhouse_connect.driver.binding import quote_identifier
from psycopg.types.json import Jsonb

from app.config import settings
from app.data.pipeline import admin_client
from app.db.engine import connection
from app.auth import issue_invitation


# Cùng phạm vi với database/clickhouse/05_grants.sql.
SHARED = ("soc_unified_events", "gold_scan_1m", "gold_auth_1m",
          "gold_session_1m", "soc_ml_shadow_scores")
RAW = ("event_raw", "raw_staging")
VIEWS = ("v_scan_1m", "v_auth_1m", "v_session_1m")
AI_LIMITS = ("readonly=1, max_execution_time=30, max_result_rows=5000, "
             "max_result_bytes=20000000, result_overflow_mode='throw', "
             "max_rows_to_read=50000000, max_memory_usage=2000000000")
EXPLORER_LIMITS = "readonly=1, max_execution_time=60, max_result_rows=10000"


def _reserve(admin, tenant, name, spec):
    """Commit the reservation before any ClickHouse DDL so retries know what they own."""
    with connection() as conn:
        conn.execute("SELECT pg_advisory_xact_lock(hashtext('scripts.create_tenant'))")
        row = conn.execute(
            "SELECT name, status, provisioning FROM tenants WHERE id=%s", (tenant,)
        ).fetchone()
        if row:
            if row["status"] == "active" and row["name"] == name:
                return False
            if (row["status"] == "suspended" and row["name"] == name
                    and row["provisioning"] == spec):
                return True
            raise ValueError("Mã tenant đã tồn tại. Kiểm tra tên, trạng thái và thông tin cấp phát.")

        accounts = spec["accounts"]
        if conn.execute(
            "SELECT 1 FROM tenants WHERE (provisioning->'accounts') ?| %s::text[] LIMIT 1",
            (accounts,),
        ).fetchone() or admin.query(
            "SELECT name FROM system.users WHERE name IN {names:Array(String)} LIMIT 1",
            parameters={"names": accounts},
        ).result_rows:
            raise ValueError("Tên tài khoản ClickHouse đã được sử dụng. Kiểm tra mẫu tên trong cấu hình.")
        policy_names = [f"tenant_{tenant}_{table}" for table in SHARED + RAW]
        if admin.query(
            "SELECT 1 FROM system.row_policies WHERE database={db:String} "
            "AND short_name IN {names:Array(String)} LIMIT 1",
            parameters={"db": spec["database"], "names": policy_names},
        ).result_rows:
            raise ValueError("Tên row policy đã tồn tại trên ClickHouse. Kiểm tra trước khi cấp phát.")
        if conn.execute(
            "SELECT 1 FROM users u JOIN auth_identities i ON i.user_id=u.id "
            "WHERE lower(u.email)=%s LIMIT 1", (spec["email"],),
        ).fetchone():
            raise ValueError("Email này đã liên kết với một tài khoản Google trong hệ thống.")
        conn.execute(
            "INSERT INTO tenants(id, name, status, provisioning) VALUES (%s,%s,'suspended',%s)",
            (tenant, name, Jsonb(spec)),
        )
        return True


def _configure(admin, tenant, database, ai, explorer):
    db = quote_identifier(database)
    ai_user, explorer_user = (quote_identifier(account[0]) for account in (ai, explorer))
    for user, password, limits in ((ai_user, ai[1], AI_LIMITS),
                                   (explorer_user, explorer[1], EXPLORER_LIMITS)):
        # ClickHouse accepts the SHA-256 digest directly, including for passwords
        # containing quotes or other special characters.
        password_hash = hashlib.sha256(password.encode()).hexdigest()
        admin.command(f"CREATE USER IF NOT EXISTS {user} IDENTIFIED WITH sha256_hash "
                      f"BY '{password_hash}' SETTINGS {limits}")

    for table in SHARED + RAW:
        recipients = explorer_user if table in RAW else f"{ai_user}, {explorer_user}"
        policy = quote_identifier(f"tenant_{tenant}_{table}")
        # The tenant slug is validated before it is used in a DDL literal.
        admin.command(f"CREATE ROW POLICY IF NOT EXISTS {policy} ON {db}.{table} "
                      f"USING tenant_id = '{tenant}' TO {recipients}")

    # Make data readable only after every table has its filter.
    admin.command(f"GRANT tenant_ai_role TO {ai_user}")
    admin.command(f"GRANT tenant_explorer_role TO {explorer_user}")


def _verify(tenant, database, credentials, *, explorer):
    db = quote_identifier(database)
    with closing(clickhouse_connect.get_client(
        host=settings.clickhouse_host, port=settings.clickhouse_port, database=database,
        username=credentials[0], password=credentials[1],
    )) as client:
        if str(client.command("SELECT getSetting('readonly')")) != "1":
            raise ValueError("Tài khoản ClickHouse phải ở chế độ chỉ đọc.")
        forbidden = ("eval_ground_truth",) if explorer else RAW + ("eval_ground_truth",)
        for table in forbidden:
            if int(client.command(f"CHECK GRANT SELECT ON {db}.{table}")):
                raise ValueError(f"Tài khoản {credentials[0]} có quyền đọc ngoài phạm vi trên {table}.")
        tables = SHARED + VIEWS + (RAW if explorer else ())
        for table in tables:
            rows = client.query(
                f"SELECT 1 FROM {db}.{table} WHERE tenant_id != {{tenant:String}} LIMIT 1",
                parameters={"tenant": tenant},
            ).result_rows
            if rows:
                raise ValueError(f"Kiểm tra cách ly thất bại trên {table}.")


def create_tenant(tenant, name, email, *, actor_id=None):
    name, email = name.strip(), email.strip().lower()
    if not re.fullmatch(r"[a-z][a-z0-9_-]{0,99}", tenant):
        raise ValueError("Mã tenant dài 1–100 ký tự, bắt đầu bằng chữ thường, dùng a-z, 0-9, _ hoặc -.")
    if not name or not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email) or len(email) > 200:
        raise ValueError("Cần tên tổ chức và địa chỉ email quản trị viên hợp lệ.")

    ai = settings.clickhouse_ai_credentials(tenant)
    explorer = settings.clickhouse_explorer_credentials(tenant)
    accounts = [ai[0], explorer[0]]
    if len(set(accounts)) != 2 or not all(user and password for user, password in (ai, explorer)):
        raise ValueError("Cần hai tài khoản ClickHouse riêng biệt và mật khẩu cho từng tài khoản.")
    database = settings.clickhouse_database
    spec = {"email": email, "accounts": accounts, "database": database}
    with closing(admin_client()) as admin:
        if not _reserve(admin, tenant, name, spec):
            return None
        with connection() as conn:
            # Serialize retries through activation and issuing the first invitation.
            row = conn.execute("SELECT status, provisioning FROM tenants WHERE id=%s FOR UPDATE",
                               (tenant,)).fetchone()
            if row and row["status"] == "active":
                return None
            if not row or row["provisioning"] != spec or row["status"] != "suspended":
                raise ValueError("Trạng thái cấp phát đã thay đổi. Kiểm tra lại tenant.")
            _configure(admin, tenant, database, ai, explorer)
            _verify(tenant, database, ai, explorer=False)
            _verify(tenant, database, explorer, explorer=True)
            conn.execute("UPDATE tenants SET status='active', provisioning=NULL WHERE id=%s",
                         (tenant,))
            conn.execute("INSERT INTO audit_log(tenant_id,user_id,action) VALUES (%s,%s,'tenant_created')",
                         (tenant, actor_id))
            return issue_invitation(conn, tenant, email, "admin")
