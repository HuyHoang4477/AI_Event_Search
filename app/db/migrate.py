"""Chạy các file SQL của PostgreSQL theo thứ tự tên.

Khác ClickHouse: psycopg nhận nhiều câu lệnh trong một lần gọi, nên không cần
tự tách câu. Các file đều dùng IF NOT EXISTS / ON CONFLICT nên chạy lại vô hại.

    python -m app.db.migrate
    python -m app.db.migrate --reset     # XOA toan bo schema roi dung lai
"""

from __future__ import annotations

import argparse
import pathlib
import sys

import psycopg

from app.config import settings

REPO = pathlib.Path(__file__).resolve().parents[2]
SQL_DIR = REPO / "database" / "postgres"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--reset", action="store_true",
                    help="XOA toan bo schema public roi dung lai")
    ap.add_argument("--dsn", default=settings.postgres_dsn)
    args = ap.parse_args()

    try:
        conn = psycopg.connect(args.dsn, autocommit=True)
    except psycopg.Error as e:
        print(f" Khong ket noi duoc PostgreSQL: {str(e).strip()[:160]}")
        return 1

    with conn:
        ver = conn.execute("SELECT version()").fetchone()[0]
        print(f"\n {ver.split(',')[0]}\n")

        if args.reset:
            conn.execute("DROP SCHEMA public CASCADE; CREATE SCHEMA public;")
            print(" [v] xoa schema public")

        files = sorted(SQL_DIR.glob("*.sql"))
        if not files:
            print(f" Khong tim thay file .sql nao trong {SQL_DIR}")
            return 1

        failed = 0
        for f in files:
            try:
                conn.execute(f.read_text(encoding="utf-8"))
                print(f" [v] {f.name}")
            except psycopg.Error as e:
                failed += 1
                print(f" [X] {f.name}")
                print(f"     {str(e).strip().splitlines()[0][:160]}")

        n = conn.execute(
            "SELECT count(*) FROM information_schema.tables "
            "WHERE table_schema = 'public'").fetchone()[0]
        print(f"\n soc_meta co {n} bang")
        if failed:
            print(f" {failed} file hong")
        return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
