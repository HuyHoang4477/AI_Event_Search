"""Tạo tenant và lời mời cho quản trị viên đầu tiên.

    python -m scripts.create_tenant --id northwind --name "Northwind" --admin-email admin@example.com
"""

import argparse
import sys

import psycopg

from app.tenants import create_tenant


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--id", required=True, help="Mã tổ chức, ví dụ northwind")
    parser.add_argument("--name", required=True, help="Tên hiển thị")
    parser.add_argument("--admin-email", required=True, help="Email Google của quản trị viên đầu tiên")
    args = parser.parse_args()
    try:
        url = create_tenant(args.id, args.name, args.admin_email)
    except ValueError as exc:
        parser.exit(1, f"{exc}\n")
    except psycopg.errors.UndefinedColumn:
        parser.exit(1, "Hãy cập nhật PostgreSQL bằng python -m app.db.migrate rồi chạy lại.\n")
    except Exception as exc:
        # Database exceptions can include credentials or a full CREATE USER statement.
        code = getattr(exc, "code", None) or getattr(exc, "sqlstate", None)
        parser.exit(1, f"Lỗi cấp phát ({type(exc).__name__}, mã {code or '—'}). "
                       "Kiểm tra kết nối, migration và quyền CSDL rồi chạy lại cùng lệnh.\n")
    if url:
        print(f"Đã kích hoạt {args.id}. Lời mời quản trị viên có hiệu lực 24 giờ:")
        print(url)
    else:
        print(f"Tenant {args.id} đã hoạt động. Để cấp lời mời mới, dùng scripts.auth_invite.")


if __name__ == "__main__":
    main()
