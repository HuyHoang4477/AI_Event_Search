"""Tự đưa ClickHouse lên schema mới nhất mỗi lần backend khởi động.

Vì sao có file này: `docker compose up` chỉ chạy migration PostgreSQL. Ai pull
code mới mà volume ClickHouse còn schema cũ (ví dụ cột IP còn IPv4 trong khi
code đã so sánh bằng toIPv6) sẽ gặp `TYPE_MISMATCH: Expected IPv4. Got IPv6`
mà không hiểu vì sao. Gọi file này trong lệnh khởi động thì mọi máy tự đồng bộ.

    python -m app.data.auto_migrate

Chạy lại nhiều lần vô hại:
  1. Nếu bảng chính hoặc bảng gold_* còn cột IPv4 (hoặc bảng gold_* bị thiếu
     do lần nâng cấp dở trước đó) -> chạy scripts/migrate_b12.py TRƯỚC.
  2. Chạy toàn bộ database/clickhouse/*.sql (đều IF NOT EXISTS).
"""

from __future__ import annotations

import pathlib
import sys

REPO = pathlib.Path(__file__).resolve().parents[2]


def needs_b12(ch) -> bool:
    ok_main, out_main = ch.execute(
        "SELECT type FROM system.columns WHERE database = 'soc' "
        "AND table = 'soc_unified_events' AND name = 'source_ip'")
    if not ok_main or not out_main.strip():
        return False    # DB hoàn toàn mới: 01..08 bên dưới sẽ tạo bảng chuẩn IPv6
    if "IPv4" in out_main:
        return True
    for g in ("gold_scan_1m", "gold_auth_1m", "gold_session_1m"):
        ok_g, out_g = ch.execute(
            "SELECT type FROM system.columns WHERE database = 'soc' "
            f"AND table = '{g}' AND name = 'source_ip'")
        if not ok_g or not out_g.strip() or "IPv4" in out_g:
            return True
    return False


def main() -> int:
    from app.config import settings
    from app.data import migrate

    ch = migrate.ClickHouse(settings.clickhouse_host, settings.clickhouse_port,
                            settings.clickhouse_admin_user,
                            settings.clickhouse_admin_password)
    ok, msg = ch.execute("SELECT version()")
    if not ok:
        print(f"auto_migrate: không kết nối được ClickHouse: {migrate.first_line(msg)}")
        return 1

    if needs_b12(ch):
        print("auto_migrate: schema ClickHouse cũ (IPv4) -> chạy migrate_b12")
        if str(REPO) not in sys.path:
            sys.path.insert(0, str(REPO))
        from scripts import migrate_b12
        rc = migrate_b12.main()
        if rc:
            return rc

    failed = sum(migrate.run_file(ch, f, False)
                 for f in sorted(migrate.SQL_DIR.glob("*.sql")))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
