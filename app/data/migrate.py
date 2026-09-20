"""Chạy các file SQL của ClickHouse theo thứ tự, chạy lại được nhiều lần.

Vì sao không dùng docker-entrypoint-initdb.d:

    Thư mục đó CHỈ chạy khi volume dữ liệu còn rỗng. Mọi lần sửa file SQL sau
    lần `docker compose up` đầu tiên đều bị bỏ qua **âm thầm** — không báo lỗi,
    không ghi log. Trong 3 tuần phát triển bạn sẽ sửa schema hàng chục lần, nên
    đây là cái bẫy chắc chắn vấp phải.

    (Đã thử mount cả thư mục vào entrypoint: trên podman/Windows nó còn không
    chạy lần nào. Lại thêm một lý do để tự điều khiển việc này.)

Dùng:

    python -m app.data.migrate                      # chạy hết, theo thứ tự tên
    python -m app.data.migrate --fixture            # nạp thêm dữ liệu mẫu demo
    python -m app.data.migrate --reset              # XOÁ database soc rồi dựng lại
    python -m app.data.migrate --only 04_gold.sql   # chạy đúng một file

Chỉ dùng urllib, không cần thư viện ngoài.
"""

from __future__ import annotations

import argparse
import base64
import os
import pathlib
import sys
import urllib.error
import urllib.request

REPO = pathlib.Path(__file__).resolve().parents[2]
SQL_DIR = REPO / "database" / "clickhouse"
FIXTURE = REPO / "tests" / "fixtures" / "demo_attack.sql"


def strip_comments(sql: str) -> str:
    """Bỏ chú thích `--` nằm ngoài chuỗi.

    Phải làm TRƯỚC khi tách câu lệnh. Nếu không, một dấu nháy đơn hoặc dấu chấm
    phẩy trong chú thích tiếng Việt sẽ làm lệch bộ tách và mọi câu lệnh phía sau
    đều hỏng. Đây là lỗi đã vấp phải, không phải phòng xa.
    """
    out, i, n = [], 0, len(sql)
    in_str = False
    while i < n:
        ch = sql[i]
        if in_str:
            out.append(ch)
            if ch == "\\" and i + 1 < n:      # escape trong chuỗi
                out.append(sql[i + 1])
                i += 2
                continue
            if ch == "'":
                in_str = False
            i += 1
        elif ch == "'":
            in_str = True
            out.append(ch)
            i += 1
        elif ch == "-" and i + 1 < n and sql[i + 1] == "-":
            while i < n and sql[i] != "\n":   # nuốt tới hết dòng
                i += 1
        else:
            out.append(ch)
            i += 1
    return "".join(out)


def split_statements(sql: str) -> list[str]:
    """Tách file SQL thành từng câu lệnh.

    Giao diện HTTP của ClickHouse chỉ nhận MỘT câu lệnh mỗi lần gọi.
    """
    sql = strip_comments(sql)
    out, buf, in_str, i, n = [], [], False, 0, len(sql)
    while i < n:
        ch = sql[i]
        if in_str:
            buf.append(ch)
            if ch == "\\" and i + 1 < n:
                buf.append(sql[i + 1])
                i += 2
                continue
            if ch == "'":
                in_str = False
        elif ch == "'":
            in_str = True
            buf.append(ch)
        elif ch == ";":
            stmt = "".join(buf).strip()
            if stmt:
                out.append(stmt)
            buf = []
        else:
            buf.append(ch)
        i += 1
    tail = "".join(buf).strip()
    if tail:
        out.append(tail)
    return out


class ClickHouse:
    def __init__(self, host: str, port: int, user: str, password: str):
        self.url = f"http://{host}:{port}/"
        self.auth = base64.b64encode(f"{user}:{password}".encode()).decode()
        self.user = user

    def execute(self, sql: str) -> tuple[bool, str]:
        req = urllib.request.Request(self.url, data=sql.encode("utf-8"))
        req.add_header("Authorization", f"Basic {self.auth}")
        try:
            with urllib.request.urlopen(req, timeout=120) as resp:
                return True, resp.read().decode("utf-8").strip()
        except urllib.error.HTTPError as e:
            return False, e.read().decode("utf-8", "replace").strip()
        except OSError as e:
            return False, str(e)


def first_line(text: str, limit: int = 160) -> str:
    for line in text.splitlines():
        line = line.strip()
        if line:
            return line[:limit]
    return text[:limit]


def run_file(ch: ClickHouse, path: pathlib.Path, verbose: bool) -> int:
    statements = split_statements(path.read_text(encoding="utf-8"))
    failed = 0
    for n, stmt in enumerate(statements, 1):
        ok, msg = ch.execute(stmt)
        if not ok:
            failed += 1
            head = " ".join(stmt.split())[:70]
            print(f"    [X] câu {n}/{len(statements)}: {head}")
            print(f"        {first_line(msg)}")
        elif verbose:
            head = " ".join(stmt.split())[:70]
            print(f"    [v] câu {n}/{len(statements)}: {head}")
    mark = "[X]" if failed else "[v]"
    print(f" {mark} {path.name}  ({len(statements) - failed}/{len(statements)} câu lệnh)")
    return failed


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--host", default=os.environ.get("CLICKHOUSE_HOST", "localhost"))
    ap.add_argument("--port", type=int,
                    default=int(os.environ.get("CLICKHOUSE_PORT", "8123")))
    ap.add_argument("--user", default=os.environ.get("CLICKHOUSE_USER", "soc_admin"))
    ap.add_argument("--password",
                    default=os.environ.get("CLICKHOUSE_PASSWORD", "soc_pass"))
    ap.add_argument("--reset", action="store_true",
                    help="XOÁ database soc rồi dựng lại từ đầu")
    ap.add_argument("--fixture", action="store_true",
                    help="nạp thêm dữ liệu mẫu của kịch bản demo")
    ap.add_argument("--only", help="chỉ chạy một file, ví dụ 04_gold.sql")
    ap.add_argument("-v", "--verbose", action="store_true")
    args = ap.parse_args()

    ch = ClickHouse(args.host, args.port, args.user, args.password)
    ok, msg = ch.execute("SELECT version()")
    if not ok:
        print(f" Không kết nối được ClickHouse tại {args.host}:{args.port} "
              f"bằng tài khoản '{args.user}'.\n   {first_line(msg)}")
        return 1
    print(f"\n ClickHouse {msg} tại {args.host}:{args.port} (tài khoản {args.user})\n")

    if args.reset:
        # Chỉ xoá database. KHÔNG xoá user/role/policy vì chúng nằm ngoài
        # database và 05_grants.sql dùng IF NOT EXISTS nên chạy lại vô hại.
        ok, msg = ch.execute("DROP DATABASE IF EXISTS soc SYNC")
        print(f" {'[v]' if ok else '[X]'} xoá database soc"
              + ("" if ok else f" — {first_line(msg)}"))

    files = sorted(SQL_DIR.glob("*.sql"))
    if args.only:
        files = [f for f in files if f.name == args.only]
        if not files:
            print(f" Không có file '{args.only}' trong {SQL_DIR}")
            return 1
    if not files:
        print(f" Không tìm thấy file .sql nào trong {SQL_DIR}")
        return 1

    failed = sum(run_file(ch, f, args.verbose) for f in files)

    if args.fixture:
        if FIXTURE.exists():
            print()
            failed += run_file(ch, FIXTURE, args.verbose)
        else:
            print(f"\n Không tìm thấy dữ liệu mẫu tại {FIXTURE}")
            failed += 1

    print()
    ok, tables = ch.execute(
        "SELECT count() FROM system.tables WHERE database = 'soc'")
    ok2, policies = ch.execute("SELECT count() FROM system.row_policies")
    if ok:
        print(f" soc có {tables} đối tượng, {policies if ok2 else '?'} row policy")
    if failed:
        print(f" {failed} câu lệnh hỏng — xem ở trên.")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
