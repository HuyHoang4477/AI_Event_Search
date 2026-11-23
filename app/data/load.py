"""Nạp log thô vào ClickHouse qua quy tắc ánh xạ YAML.

Toàn bộ đường đi trong một lệnh:

    file log thô  ->  bóc tách  ->  ánh xạ  ->  kiểm chất lượng  ->  ClickHouse
                                                                        |
                                              materialized view tự cộng vào
                                                                        v
                                                     bảng đếm sẵn gold_*

Dùng:

    python -m app.data.load --mapping mappings/sources/sshd_auth.yaml \
        --input datasets/raw/linux-auth/sample_auth.log --tenant acme

    python -m app.data.load --all --tenant acme        # chạy hết theo cấu hình
    python -m app.data.load ... --dry-run              # xem trước, không ghi

Tính idempotent: nạp lại = XOÁ PHÂN VÙNG rồi ghi lại, không cộng chồng. Nhờ
`PARTITION BY (tenant_id, source_system, toYYYYMM(timestamp))` nên chỉ đụng
đúng ô của nguồn đó, không ảnh hưởng nguồn khác hay khách hàng khác.
"""

from __future__ import annotations

from app.data.mapping.engine import split_lines
import argparse
import datetime as dt
import json
import pathlib
import sys
from typing import Any, Iterable

from app.config import settings
from app.data import pipeline, quality
from app.data.mapping import spec
from app.data.schema import COLUMNS, TABLE

REPO = pathlib.Path(__file__).resolve().parents[2]
MAPPINGS = REPO / "mappings" / "sources"

# Nguồn mặc định khi chạy --all.
# Mỗi dòng: (file YAML, file log, khách hàng, gợi ý năm).
#
# Khách hàng gắn theo TỪNG NGUỒN, không phải một cờ chung cho cả lệnh: trong
# thực tế mỗi nguồn log thuộc về đúng một khách hàng. Dữ liệu Windows ở đây là
# của globex (máy DC-01, miền GLOBEX), còn Linux và web là của acme.
#
# Gợi ý năm cần cho syslog BSD vì định dạng đó KHÔNG ghi năm trong dòng log.
DEFAULT_SOURCES = [
    ("sshd_auth.yaml", "datasets/raw/linux-auth/sample_auth.log", "acme", 2026),
    ("apache_access.yaml", "datasets/raw/apache/sample_access.log", "acme", None),
    ("winsec_logon.yaml", "datasets/raw/windows-security/sample_security.jsonl",
     "globex", None),
    # Nguồn do KHÁCH HÀNG tự nạp (mục 3B.3): định dạng syslog+key=value của
    # pfSense, hệ thống chưa từng thấy trước đó. Để trong danh sách mặc định
    # để `--all` dựng lại được TOÀN BỘ trạng thái — thiếu nó thì bảng gold và
    # bảng gốc lệch nhau sau mỗi lần nạp lại, và đó đúng là cách một nguồn
    # biến mất khỏi bảng nối chuỗi mà không ai để ý.
    ("pfsense_fw.yaml", "datasets/raw/_customer_upload/firewall.log",
     "acme", 2026),
]



def read_input(path: pathlib.Path, fmt: str) -> Iterable:
    text = path.read_text(encoding="utf-8", errors="replace")
    if fmt == "jsonl":
        for line in split_lines(text):
            if line.strip():
                yield json.loads(line)
    else:
        yield from split_lines(text)


# Bốn thứ dưới đây TỪNG được định nghĩa lại ở đây. Nay dùng chung với
# `pipeline.py` — xem ghi chú trong `pipeline.to_utc` để biết vì sao bản sao
# nguy hiểm: hai bản lệch nhau thì cùng một file log nạp bằng hai đường ra hai
# mốc thời gian khác nhau, và không có lỗi nào báo.
INSERT_COLUMNS = pipeline.INSERT_COLUMNS
to_utc = pipeline.to_utc
to_row_tuple = pipeline.to_row_tuple
partitions_of = pipeline.partitions_of


def main() -> int:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--mapping", help="file quy tắc ánh xạ YAML")
    ap.add_argument("--input", help="file log thô")
    ap.add_argument("--all", action="store_true",
                    help="chạy hết các nguồn mặc định")
    ap.add_argument("--tenant", default=None,
                    help="ghi đè khách hàng; bỏ trống thì dùng khai báo của "
                         "từng nguồn")
    ap.add_argument("--year", type=int,
                    help="gợi ý năm cho syslog BSD (định dạng không ghi năm)")
    ap.add_argument("--dry-run", action="store_true",
                    help="chỉ xem trước, không ghi vào ClickHouse")
    # Mặc định lấy từ app.config, không ghi cứng — và đặc biệt KHÔNG dùng
    # "localhost": trên Windows nó phân giải ra IPv6 trước và mỗi kết nối chờ
    # hết connect_timeout mới lùi về IPv4.
    ap.add_argument("--host", default=settings.clickhouse_host)
    ap.add_argument("--port", type=int, default=settings.clickhouse_port)
    ap.add_argument("--user", default=settings.clickhouse_admin_user)
    ap.add_argument("--password", default=settings.clickhouse_admin_password)
    args = ap.parse_args()

    if args.all:
        # --tenant ghi đè khách hàng khai trong DEFAULT_SOURCES, dùng khi muốn
        # dồn hết vào một khách hàng để thử nghiệm.
        jobs = [(MAPPINGS / m, REPO / i, args.tenant or t, y)
                for m, i, t, y in DEFAULT_SOURCES]
    elif args.mapping and args.input:
        jobs = [(pathlib.Path(args.mapping), pathlib.Path(args.input),
                 args.tenant or "acme", args.year)]
    else:
        ap.error("cần --mapping và --input, hoặc --all")

    client = None
    if not args.dry_run:
        import clickhouse_connect
        try:
            client = clickhouse_connect.get_client(
                host=args.host, port=args.port,
                username=args.user, password=args.password)
            client.command("SELECT 1")
        except Exception as e:  # noqa: BLE001
            print(f" Không kết nối được ClickHouse {args.host}:{args.port} — {e}")
            return 1

    total_rows = blocked = 0
    for map_path, input_path, tenant, year in jobs:
        n, bad = run_one(client, map_path, input_path, tenant, year,
                         args.dry_run)
        total_rows += n
        blocked += bad

    print(f"\n Tổng {total_rows} bản ghi"
          + (" (chạy thử, chưa ghi gì)" if args.dry_run else ""))
    if blocked:
        print(f" {blocked} nguồn bị CHẶN vì không đạt kiểm chất lượng")
    return 1 if blocked else 0


def run_one(client, map_path, input_path, tenant, year, dry_run) -> tuple[int, int]:
    """Một mẻ nạp từ dòng lệnh.

    Hàm này CHỈ lo phần dòng lệnh: đọc file, in tiến độ. Việc nạp thật giao hết
    cho `pipeline.ingest()`.

    ĐÃ VẤP: trước đây hàm này có BẢN SAO riêng của toàn bộ logic ghi — xoá phân
    vùng, chèn vào hai bảng, ghi nhật ký. Rồi `pipeline.py` được thêm cho đường
    web, và hai bản dần lệch nhau: bản ở pipeline xoá phân vùng `event_raw`,
    bản ở đây thì không. Kết quả là nạp bằng dòng lệnh làm `event_raw` nhân
    thêm một bộ đầy đủ mỗi lần, im lặng, suốt nhiều lần nạp.

    Đúng thứ tài liệu đã cảnh báo mà vẫn vấp: **khi hai đường code làm cùng một
    việc lệch nhau, đường lỏng hơn mới là đường thật.** Cách sửa không phải là
    vá thêm một dòng vào bản sao, mà là xoá bản sao đi.
    """
    print(f"\n── {map_path.name}  <-  {input_path.name} ─────────────────")

    if not input_path.exists():
        print(f"   [X] không có file {input_path}")
        return 0, 1

    rule = spec.load(map_path)
    records = read_input(input_path, rule.parse.format)

    res = pipeline.ingest(
        rule=rule, data=records, tenant=tenant, client=client,
        year_hint=year, dry_run=dry_run, input_label=str(input_path),
        rule_text=map_path.read_text(encoding="utf-8"))

    print(f"   {res.rows_in} dòng | bóc được {res.rows_in - res.rows_unparsed}"
          f" | tỉ lệ {res.parse_rate:.1%}")
    if res.pattern_hits:
        print(f"   mẫu khớp: {res.pattern_hits}")
    for line in res.unparsed_samples[:3]:
        print(f"   KHÔNG BÓC ĐƯỢC: {line[:80]}")
    if res.rows_unparsed > 3:
        print(f"   ... và {res.rows_unparsed - 3} dòng nữa không bóc được")

    print(quality.render_dicts(res.quality))

    if not res.ok:
        if res.blocking:
            print(f"   [X] CHẶN: {len(res.blocking)} phép kiểm mức error không "
                  f"đạt — không nạp nguồn này")
        else:
            print(f"   [X] {res.error}")
        return 0, 1

    if dry_run:
        print(f"   [v] {res.rows_in - res.rows_unparsed} bản ghi sẵn sàng "
              f"(chạy thử, chưa ghi)")
        return res.rows_in - res.rows_unparsed, 0

    if res.partitions:
        print(f"   đã xoá {len(res.partitions)} phân vùng cũ: {res.partitions}")
    print(f"   [v] đã nạp {res.rows_out} bản ghi")
    return res.rows_out, 0



if __name__ == "__main__":
    sys.exit(main())
