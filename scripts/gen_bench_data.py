"""Sinh dữ liệu TỔNG HỢP lớn để đo độ trễ (dashboard, điều tra).

Dữ liệu demo chỉ có ~584 sự kiện — quá nhỏ để thấy khác biệt khi tối ưu. Script
này sinh N dòng NGAY TRONG ClickHouse (INSERT ... SELECT FROM numbers()), vào
một nguồn riêng `bench_synth` của khách hàng `acme`.

    PYTHONPATH=. uv run python scripts/gen_bench_data.py --rows 2000000     # sinh
    PYTHONPATH=. uv run python scripts/gen_bench_data.py --status           # xem đang có gì
    PYTHONPATH=. uv run python scripts/gen_bench_data.py --clean            # DỌN, bắt buộc sau khi đo

Vì sao an toàn cho demo/eval nếu nhớ dọn:
  - Bảng chính và 3 bảng gold_* đều PARTITION BY (tenant, source_system, tháng)
    nên `DROP PARTITION` xoá gọn đúng phần bench, không đụng nguồn khác.
  - Bench kết thúc 2026-03-07 03:00 UTC, TRƯỚC sự kiện demo đầu tiên (03:04:55),
    nên `max(timestamp)` — "bây giờ" của hệ thống — vẫn do dữ liệu demo quyết
    định.
  - IP nguồn bench nằm dải 10.x.x.x (65k địa chỉ), không trùng 203.0.113.45.

BẪY: các MATERIALIZED VIEW gold_* tự cộng dữ liệu bench vào bảng đếm sẵn. Nếu
quên dọn, các phép kiểm tra MITRE và eval sẽ đọc phải dữ liệu bench.
"""

from __future__ import annotations

import argparse
import sys

from app.data.pipeline import admin_client

TENANT = "acme"
SOURCE = "bench_synth"
MAIN = "soc.soc_unified_events"
GOLD = ["soc.gold_scan_1m", "soc.gold_auth_1m", "soc.gold_session_1m"]
MONTHS = [202602, 202603]
END = "2026-03-07 03:00:00"
SPAN_SECONDS = 30 * 24 * 3600  # 30 ngày, đủ phủ cửa sổ lớn nhất của dashboard


def status(c) -> None:
    rows = c.query(
        f"SELECT source_system, count(), min(timestamp), max(timestamp) "
        f"FROM {MAIN} WHERE tenant_id = '{TENANT}' GROUP BY 1 ORDER BY 1").result_rows
    for r in rows:
        print(f"  {r[0]:<16} {r[1]:>10,}  {r[2]} -> {r[3]}")


def clean(c) -> None:
    for tbl in [MAIN, *GOLD]:
        for m in MONTHS:
            try:
                c.command(f"ALTER TABLE {tbl} DROP PARTITION "
                          f"('{TENANT}', '{SOURCE}', {m})")
            except Exception as e:  # noqa: BLE001 - phân vùng không tồn tại là bình thường
                if "no partition" not in str(e).lower() and "not found" not in str(e).lower():
                    print(f"  ! {tbl} {m}: {str(e)[:120]}")
    print("Đã dọn. Còn lại:")
    status(c)


def generate(c, rows: int) -> None:
    step = SPAN_SECONDS / rows
    sql = f"""
INSERT INTO {MAIN}
 (timestamp, event_id, tenant_id, source_system, event_kind, event_category,
  event_action, event_outcome, host_name, user_name, source_ip, destination_ip,
  destination_port, network_protocol, http_method, http_response_status_code,
  url_path, source_bytes, destination_bytes, message)
SELECT
  toDateTime64('{END}', 3, 'UTC') - toIntervalMillisecond(toInt64((({rows} - number) * {step}) * 1000)),
  concat('bench-', toString(number)),
  '{TENANT}', '{SOURCE}', 'event',
  multiIf(k < 5, 'authentication', k < 8, 'web', 'network'),
  multiIf(k < 5, 'logon', k < 8, 'http_request', 'connection'),
  multiIf(k < 5, if(r % 10 < 3, 'failure', 'success'),
          k < 8, if(r % 10 < 2, 'failure', 'success'),
          if(r % 10 < 1, 'failure', 'success')),
  concat('host-', toString(r % 50)),
  if(k < 5, concat('user', toString(r % 500)), ''),
  CAST(toIPv4(167772160 + (r % 65536)) AS IPv6),
  CAST(toIPv4(3232235776 + (r % 200)) AS IPv6),
  multiIf(k < 5, 22, k < 8, 80, [443, 8080, 3306, 53][1 + r % 4]),
  multiIf(k < 5, 'ssh', k < 8, 'http', 'tcp'),
  if(k BETWEEN 5 AND 7, 'GET', ''),
  if(k BETWEEN 5 AND 7, if(r % 10 < 2, 404, 200), NULL),
  if(k BETWEEN 5 AND 7, concat('/p/', toString(r % 3000)), ''),
  r % 5000, r % 20000,
  'synthetic'
FROM (SELECT number, number % 10 AS k, cityHash64(number) AS r FROM numbers({rows}))
"""
    c.command(sql)
    print(f"Đã sinh {rows:,} dòng vào {TENANT}/{SOURCE}.")
    status(c)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--rows", type=int, default=0)
    ap.add_argument("--clean", action="store_true")
    ap.add_argument("--status", action="store_true")
    a = ap.parse_args()
    c = admin_client()
    if a.clean:
        clean(c)
    elif a.rows > 0:
        generate(c, a.rows)
    else:
        status(c)
    return 0


if __name__ == "__main__":
    sys.exit(main())
