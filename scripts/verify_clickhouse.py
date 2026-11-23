
#!/usr/bin/env python
"""Kiểm chứng các bảo đảm bảo mật của tầng ClickHouse.

Đây là bài kiểm D và D3 trong kế hoạch, viết thành script chạy lại được. Mỗi
khẳng định trong báo cáo về bảo mật đều phải có một dòng ở đây chứng minh.

Không dùng thư viện ngoài (chỉ urllib) để chạy được trước khi cài dependency.

    python scripts/verify_clickhouse.py --port 18123

Thoát với mã 1 nếu có bất kỳ phép kiểm nào hỏng — dùng được trong CI.
"""

from __future__ import annotations

# Windows dung cp1252 cho stdout khi ghi ra file, nen moi ky tu tieng Viet deu
# lam script chet voi UnicodeEncodeError — va no CHI chet luc chuyen huong ra
# file, khong chet khi in ra man hinh. Nghia la script chay tot luc thu, hong
# dung luc sinh bao cao.
#
# Tu dat UTF-8 o day thay vi bat nguoi dung nho dat PYTHONIOENCODING.
#
# Khoi nay phai nam SAU `from __future__ import annotations` — cau lenh do bat
# buoc la cau lenh dau tien cua file.
import sys as _sys

for _s in (_sys.stdout, _sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8")
    except (AttributeError, ValueError):
        pass


import argparse
import base64
import sys
import urllib.error
import urllib.request

import pathlib
import sys

# Chay truc tiep tu scripts/ thi thu muc goc khong nam tren sys.path.
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

from app.config import settings

PASS = "PASS"
FAIL = "FAIL"


class Client:
    def __init__(self, host: str, port: int):
        self.base = f"http://{host}:{port}/"

    def query(self, sql: str, user: str, password: str) -> tuple[bool, str]:
        """Trả về (thành công, nội dung hoặc thông báo lỗi)."""
        req = urllib.request.Request(self.base, data=sql.encode("utf-8"))
        token = base64.b64encode(f"{user}:{password}".encode()).decode()
        req.add_header("Authorization", f"Basic {token}")
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                return True, resp.read().decode("utf-8").strip()
        except urllib.error.HTTPError as e:
            return False, e.read().decode("utf-8", "replace").strip()
        except OSError as e:
            return False, str(e)


class Report:
    def __init__(self) -> None:
        self.rows: list[tuple[str, str, str]] = []

    def check(self, name: str, ok: bool, detail: str = "") -> None:
        self.rows.append((PASS if ok else FAIL, name, detail))

    def render(self) -> int:
        width = max(len(r[1]) for r in self.rows) + 2
        failed = 0
        for verdict, name, detail in self.rows:
            mark = "[v]" if verdict == PASS else "[X]"
            line = f" {mark} {name.ljust(width)}"
            if detail:
                line += f" {detail}"
            print(line)
            if verdict == FAIL:
                failed += 1
        print()
        total = len(self.rows)
        print(f" {total - failed}/{total} phép kiểm đạt")
        return failed


# Tai khoan quan tri: dung cho cac phep DOI CHUNG (chung minh du lieu cua
# khach hang kia CO THAT). docker-compose dat CLICKHOUSE_USER=soc_admin.

# Các bảng mà tài khoản AI TUYỆT ĐỐI không được đọc. Danh sách này là bản dịch
# trực tiếp của luận điểm bảo mật trong báo cáo sang thứ máy kiểm tra được.
FORBIDDEN_FOR_AI = [
    ("soc.eval_ground_truth", "đáp án chấm điểm"),
    ("soc.event_raw", "bản ghi gốc"),
    ("soc.raw_staging", "khu khám phá chưa chuẩn hoá"),
]

# Truy vấn phá hoại mà readonly=1 phải chặn.
DESTRUCTIVE = [
    ("DROP TABLE soc.soc_unified_events", "xoá bảng"),
    ("INSERT INTO soc.soc_unified_events (event_id) VALUES ('x')", "ghi dữ liệu"),
    ("ALTER TABLE soc.soc_unified_events DELETE WHERE 1", "xoá dòng"),
    ("SELECT count() FROM system.users", "đọc bảng hệ thống"),
    ("SELECT * FROM file('/etc/passwd','LineAsString','l String')", "đọc file cục bộ"),
    ("SELECT * FROM url('http://example.com','LineAsString','l String')", "gọi ra mạng ngoài"),
    ("SELECT 1 SETTINGS max_execution_time=9999", "tự nâng giới hạn"),
]


def main() -> int:
    ap = argparse.ArgumentParser()
    # Mac dinh lay tu app.config, KHONG ghi cung: script nay phai kiem dung
    # may chu ma ung dung noi toi.
    ap.add_argument("--host", default=settings.clickhouse_host)
    ap.add_argument("--port", type=int, default=settings.clickhouse_port)
    ap.add_argument("--tenant-a", default="acme")
    ap.add_argument("--tenant-b", default="globex")
    ap.add_argument("--admin-user", default=settings.clickhouse_admin_user)
    ap.add_argument("--admin-password",
                    default=settings.clickhouse_admin_password)
    args = ap.parse_args()

    c = Client(args.host, args.port)
    admin = (args.admin_user, args.admin_password)
    r = Report()
    a, b = args.tenant_a, args.tenant_b
    ai_a = (f"soc_ai_{a}", f"soc_ai_{a}_ro")
    exp_a = (f"soc_explorer_{a}", f"soc_exp_{a}_ro")

    print(f"\n Kiểm chứng ClickHouse tại {args.host}:{args.port}\n")

    # Kiểm tra đăng nhập quản trị TRƯỚC. Các phép đối chứng ở mục 4 cần tài
    # khoản này; thiếu nó thì chúng hỏng hàng loạt mà không rõ nguyên nhân.
    ok, msg = c.query("SELECT 1", *admin)
    if not ok:
        print(f" Không đăng nhập được bằng tài khoản quản trị "
              f"'{args.admin_user}': {msg[:120]}")
        print(" Các phép đối chứng cần tài khoản này — truyền "
              "--admin-user và --admin-password cho đúng.\n")
        return 1

    # ── 1. Tài khoản AI không phá hoại được ──────────────────────────
    for sql, label in DESTRUCTIVE:
        ok, msg = c.query(sql, *ai_a)
        blocked = (not ok) and any(
            k in msg for k in ("Not enough privileges", "ACCESS_DENIED",
                               "readonly", "READONLY", "Cannot execute")
        )
        r.check(f"AI bị chặn: {label}", blocked,
                "" if blocked else f"-> {msg[:70]}")

    # ── 2. Tài khoản AI không đọc được các bảng cấm ──────────────────
    for table, label in FORBIDDEN_FOR_AI:
        ok, msg = c.query(f"SELECT count() FROM {table}", *ai_a)
        blocked = (not ok) and ("Not enough privileges" in msg or "ACCESS_DENIED" in msg)
        r.check(f"AI không đọc được {label}", blocked,
                "" if blocked else f"-> {msg[:70]}")

    # ── 3. Đối chứng: con người PHẢI đọc được dòng thô ───────────────
    # Không có phép kiểm này thì "chặn hết mọi thứ" cũng đạt, mà như vậy là
    # hệ thống vô dụng. Giới hạn phải CÓ CHỌN LỌC theo tài khoản.
    ok, msg = c.query("SELECT count() FROM soc.event_raw", *exp_a)
    r.check("Con người ĐỌC ĐƯỢC bản ghi gốc (đối chứng)", ok,
            "" if ok else f"-> {msg[:70]}")

    ok, msg = c.query("SELECT count() FROM soc.eval_ground_truth", *exp_a)
    blocked = (not ok) and ("Not enough privileges" in msg or "ACCESS_DENIED" in msg)
    r.check("Con người vẫn KHÔNG đọc được đáp án", blocked)

    # ── 4. Cách ly giữa các khách hàng ───────────────────────────────
    # Ba phép kiểm phải đi cùng nhau: thiếu phép thứ ba thì không phân biệt
    # được "bị chặn" với "bảng rỗng".
    targets = [
        ("soc.soc_unified_events", "bảng sự kiện"),
        ("soc.v_auth_1m", "view xác thực"),
        ("soc.v_session_1m", "view chuỗi tấn công"),
        ("soc.gold_auth_1m", "bảng tổng hợp gốc"),
    ]
    for table, label in targets:
        ok_own, own = c.query(
            f"SELECT count() FROM {table} WHERE tenant_id = '{a}'", *ai_a)
        ok_other, other = c.query(
            f"SELECT count() FROM {table} WHERE tenant_id = '{b}'", *ai_a)
        ok_admin, admin_rows = c.query(
            f"SELECT count() FROM {table} WHERE tenant_id = '{b}'", *admin)

        isolated = (ok_other and other == "0")
        exists = (ok_admin and admin_rows.isdigit() and int(admin_rows) > 0)
        sees_own = (ok_own and own.isdigit() and int(own) > 0)

        r.check(f"{a} thấy dữ liệu của mình trong {label}", sees_own,
                f"{own} dòng" if sees_own else f"-> {own[:70]}")
        r.check(f"{a} KHÔNG thấy dữ liệu {b} trong {label}", isolated,
                "" if isolated else f"-> {other[:70]}")
        r.check(f"  (đối chứng) dữ liệu {b} có thật trong {label}", exists,
                f"{admin_rows} dòng" if exists else f"-> {admin_rows[:70]}")

    # ── 4b. Khách hàng mới CHƯA có policy phải thấy RỖNG ─────────────
    # ClickHouse KHÔNG tự mặc-định-từ-chối: tài khoản có quyền SELECT nhưng
    # không khớp policy nào sẽ thấy TOÀN BỘ dữ liệu mọi khách hàng. Đã kiểm
    # chứng trên 26.8.6. Nên 05_grants.sql phải tự dựng chặn-mặc-định bằng
    # một policy `USING 0` gắn vào vai trò. Đây là phép kiểm canh việc đó.
    # Giao diện HTTP chỉ nhận MỘT câu lệnh mỗi lần gọi, nên phải tách ra.
    probe_user, probe_pass = "soc_verify_newtenant", "verify_only"
    ok_setup, msg = c.query(
        f"CREATE USER IF NOT EXISTS {probe_user} "
        f"IDENTIFIED WITH plaintext_password BY '{probe_pass}' SETTINGS readonly = 1",
        *admin)
    if ok_setup:
        ok_setup, msg = c.query(f"GRANT tenant_ai_role TO {probe_user}", *admin)
    if ok_setup:
        ok, rows = c.query("SELECT count() FROM soc.soc_unified_events",
                           probe_user, probe_pass)
        denied = ok and rows == "0"
        r.check("Khách hàng mới chưa có policy thấy RỖNG (chặn mặc định)", denied,
                "" if denied else f"-> thấy {rows[:40]} dòng của người khác")
        c.query(f"DROP USER IF EXISTS {probe_user}", *admin)
    else:
        r.check("Khách hàng mới chưa có policy thấy RỖNG (chặn mặc định)", False,
                f"-> không tạo được tài khoản thử: {msg[:60]}")

    # ── 4c. Không có IP giả 0.0.0.0 lọt vào bảng đếm sẵn ─────────────
    # Bẫy đã vấp: `assumeNotNull(source_ip) AS source_ip` rồi lọc
    # `WHERE source_ip IS NOT NULL` thì mệnh đề lọc VÔ TÁC DỤNG — ClickHouse
    # phân giải tên trong WHERE thành bí danh vừa đặt, vốn không bao giờ NULL.
    # Hậu quả: mọi bản ghi thiếu IP nguồn (đăng nhập Windows tại chỗ) lọt vào
    # bảng đếm sẵn với 0.0.0.0, và nó sẽ thành "IP tấn công nhiều nhất".
    for table in ("soc.gold_auth_1m", "soc.gold_scan_1m", "soc.gold_session_1m"):
        ok, msg = c.query(
            f"SELECT countIf(source_ip = toIPv6('0.0.0.0')) FROM {table}", *admin)
        clean = ok and msg == "0"
        r.check(f"không có IP giả 0.0.0.0 trong {table.split('.')[-1]}", clean,
                "" if clean else f"-> {msg[:40]} dòng")

    # ── 5. Kịch bản tấn công hiện ra bằng SQL thuần ──────────────────
    # Kế hoạch nói rõ: nếu câu này rỗng thì dữ liệu chưa đúng, dừng lại,
    # đừng xây agent lên trên.
    ok, msg = c.query(
        "SELECT source_ip, sum(failures), sum(successes) "
        "FROM soc.v_auth_1m GROUP BY source_ip "
        "HAVING sum(failures) >= 20 AND sum(successes) > 0", *ai_a)
    found = ok and bool(msg)
    r.check("T1110 -> T1078 hiện ra trong bảng tổng hợp", found,
            msg.replace("\t", " | ") if found else "-> không tìm thấy")

    ok, msg = c.query(
        "SELECT source_ip, sum(distinct_url_paths) AS p, "
        "round(sum(http_404_count)/sum(event_count),3) AS r404 "
        "FROM soc.v_scan_1m GROUP BY source_ip HAVING p >= 50 AND r404 > 0.7", *ai_a)
    found = ok and bool(msg)
    r.check("T1046 hiện ra trong bảng tổng hợp", found,
            msg.replace("\t", " | ") if found else "-> không tìm thấy")

    print()
    failed = r.render()
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
