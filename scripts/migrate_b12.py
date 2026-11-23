"""Nâng CSDL ClickHouse ĐANG CHẠY lên B12 (docs/plan_ingestion_v2.md mục 13).

    python scripts/migrate_b12.py            # trong container: -e PYTHONPATH=/app

Các bước (chạy lại nhiều lần vô hại):
  1. Gỡ MATERIALIZED VIEW mv_* nếu bảng gold còn kiểu IPv4 — chúng đọc
     source_ip để ghi vào bảng gold, đổi kiểu cột khi chúng còn thì mọi lần nạp
     sau đó hỏng.
  2. 08_b12_columns_ipv6.sql: thêm 6 cột, đổi source_ip/destination_ip sang
     IPv6, lấp lại IPv6 cũ từ source_address.
  3. Dựng lại ba bảng gold từ 04_gold.sql (khoá sắp xếp có source_ip nên
     không ALTER được kiểu) và NẠP BÙ từ bảng chính bằng chính thân câu của MV.
  4. 05_grants.sql (cấp quyền + row policy cho bảng mới — idempotent).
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


def statements(path: pathlib.Path) -> list[str]:
    """Tách file SQL thành từng câu. Bỏ chú thích `--` trước khi tách theo `;`."""
    text = "\n".join(re.sub(r"--.*$", "", ln) for ln in path.read_text().splitlines())
    return [s.strip() for s in text.split(";") if s.strip()]


def gold_is_ipv4(c) -> bool:
    rows = c.query(
        "SELECT type FROM system.columns WHERE database = 'soc' "
        "AND table = 'gold_scan_1m' AND name = 'source_ip'").result_rows
    return bool(rows) and "IPv4" in rows[0][0]


def main() -> int:
    from app.data.pipeline import admin_client

    c = admin_client()
    rebuild = gold_is_ipv4(c)

    if rebuild:
        print("1. gỡ view v_* và MATERIALIZED VIEW mv_* (bảng gold còn kiểu IPv4)")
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
