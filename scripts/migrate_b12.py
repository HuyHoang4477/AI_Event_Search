"""Nâng CSDL ClickHouse ĐANG CHẠY lên B12 (docs/plan_ingestion_v2.md mục 13).

    python scripts/migrate_b12.py            # trong container: -e PYTHONPATH=/app

Các bước (chạy lại nhiều lần vô hại):
  0. 06_ingest_v2.sql: đảm bảo đã có cột source_address / destination_address
     trước khi 08_b12_columns_ipv6.sql đọc các cột đó để lấp lại IPv6.
  1. Lưu lại các row policy tuỳ chỉnh (của các công ty tạo động qua giao diện,
     ngoài acme/globex) trên bảng gold_*, rồi gỡ view v_* và mv_* nếu bảng gold
     còn kiểu IPv4.
  2. 08_b12_columns_ipv6.sql: thêm 6 cột, đổi source_ip/destination_ip sang
     IPv6, lấp lại IPv6 cũ từ source_address.
  3. Dựng lại ba bảng gold từ 04_gold.sql (khoá sắp xếp có source_ip nên
     không ALTER được kiểu) và NẠP BÙ từ bảng chính bằng chính thân câu của MV.
  4. 05_grants.sql (cấp quyền + row policy mặc định) và khôi phục row policy
     của các tenant động trên bảng gold_*.
  5. 07_ecs_view.sql (view ECS có trường mới).

CSDL tạo mới từ đầu thì không cần script này: 01..08 đã đúng kiểu.
"""

from __future__ import annotations

import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
SQL = ROOT / "database" / "clickhouse"
GOLD = ("scan", "auth", "session")
GOLD_TABLES = tuple(f"gold_{g}_1m" for g in GOLD)


def statements(path: pathlib.Path) -> list[str]:
    """Tách file SQL thành từng câu (dùng chung bộ tách an toàn của migrate.py)."""
    from app.data.migrate import split_statements
    return split_statements(path.read_text(encoding="utf-8"))


def gold_needs_rebuild(c) -> bool:
    for tbl in GOLD_TABLES:
        rows = c.query(
            "SELECT type FROM system.columns WHERE database = 'soc' "
            f"AND table = '{tbl}' AND name = 'source_ip'"
        ).result_rows
        if not rows or "IPv4" in rows[0][0]:
            return True
    return False


def _custom_gold_policies(c) -> list[tuple[str, str, str, list[str]]]:
    """Đọc các row policy trên bảng gold_* không nằm trong 05_grants.sql."""
    builtin_prefixes = ("deny_default_", "acme_", "globex_")
    rows = c.query(
        "SELECT short_name, table, select_filter, apply_to_list "
        "FROM system.row_policies "
        "WHERE database = 'soc' AND table IN ('gold_scan_1m', 'gold_auth_1m', 'gold_session_1m')"
    ).result_rows
    return [
        (str(name), str(tbl), str(flt), [str(u) for u in users])
        for name, tbl, flt, users in rows
        if not str(name).startswith(builtin_prefixes) and users
    ]


def main() -> int:
    from clickhouse_connect.driver.binding import quote_identifier
    from app.data.pipeline import admin_client

    c = admin_client()
    rebuild = gold_needs_rebuild(c)
    saved_policies = _custom_gold_policies(c) if rebuild else []

    print("0. 06_ingest_v2.sql (đảm bảo có source_address / destination_address)")
    for st in statements(SQL / "06_ingest_v2.sql"):
        c.command(st, settings={"mutations_sync": 2})

    if rebuild:
        print("1. gỡ view v_* và MATERIALIZED VIEW mv_* (bảng gold cần dựng lại sang IPv6)")
        for g in GOLD:
            c.command(f"DROP VIEW IF EXISTS soc.v_{g}_1m")
            c.command(f"DROP VIEW IF EXISTS soc.mv_{g}_1m")

    print("2. 08_b12_columns_ipv6.sql")
    for st in statements(SQL / "08_b12_columns_ipv6.sql"):
        c.command(st, settings={"mutations_sync": 2})

    if rebuild:
        print("3. dựng lại bảng gold kiểu IPv6 + nạp bù từ bảng chính")
        for g in GOLD:
            c.command(f"DROP TABLE IF EXISTS soc.gold_{g}_1m")
        gold = statements(SQL / "04_gold.sql")
        for st in gold:
            c.command(st)
        for st in gold:
            m = re.match(r"CREATE MATERIALIZED VIEW IF NOT EXISTS (\S+) TO (\S+) AS\s+(.*)",
                         st, re.S)
            if m:
                c.command(f"INSERT INTO {m.group(2)} {m.group(3)}")
                n = c.query(f"SELECT count() FROM {m.group(2)}").result_rows[0][0]
                print(f"   {m.group(2)}: {n} dòng")
    else:
        print("3. bảng gold đã là IPv6 — bỏ qua")

    print("4. 05_grants.sql")
    for st in statements(SQL / "05_grants.sql"):
        c.command(st)

    if saved_policies:
        print(f"4b. khôi phục {len(saved_policies)} row policy của tenant động trên bảng gold_*")
        for name, tbl, flt, users in saved_policies:
            recipients = ", ".join(quote_identifier(u) for u in users)
            c.command(
                f"CREATE ROW POLICY IF NOT EXISTS {quote_identifier(name)} "
                f"ON soc.{quote_identifier(tbl)} USING {flt} TO {recipients}"
            )

    print("5. 07_ecs_view.sql")
    for st in statements(SQL / "07_ecs_view.sql"):
        c.command(st)

    t = c.query("SELECT type FROM system.columns WHERE database='soc' AND "
                "table='soc_unified_events' AND name='source_ip'").result_rows[0][0]
    print(f"Xong. soc_unified_events.source_ip: {t}")
    return 0


if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))
    sys.exit(main())
