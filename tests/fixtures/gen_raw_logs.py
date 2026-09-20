"""Sinh log thô mẫu đúng quy mô câu chuyện ở mục 1 của kế hoạch.

Công ty acme, đêm 07/03/2026, IP 203.0.113.45:

    03:05   rà quét 412 đường dẫn web, 389 trả về 404      -> T1046
    03:12   87 lần đăng nhập SSH thất bại vào jhall        -> T1110
    03:14   1 lần đăng nhập THÀNH CÔNG tài khoản jhall     -> T1078

Đây là log THÔ (đúng định dạng sshd và Apache), không phải bảng đã chuẩn hoá —
nên nó chạy qua đúng bộ máy ánh xạ YAML như log thật.

    python tests/fixtures/gen_raw_logs.py
"""

import datetime as dt
import pathlib
import random

RAW = pathlib.Path(__file__).resolve().parents[2] / "datasets" / "raw"
ATTACKER = "203.0.113.45"
random.seed(7)  # để chạy lại ra đúng file cũ


def ts_syslog(t: dt.datetime) -> str:
    """Syslog BSD: 'Mar  7 03:12:41' — ngày căn phải, KHÔNG có năm."""
    return f"{t.strftime('%b')} {t.day:2d} {t.strftime('%H:%M:%S')}"


def gen_auth_log() -> list[str]:
    lines: list[str] = []
    base = dt.datetime(2026, 3, 7, 3, 12, 41)
    pid = 24187

    # Giai đoạn 2 — dò mật khẩu: 87 lần thất bại.
    # Hai lần đầu là "invalid user" (dò tên), phần còn lại sai mật khẩu trên
    # MỘT tài khoản -> chữ ký T1110 cổ điển, KHÔNG phải rải mật khẩu.
    for i in range(87):
        t = base + dt.timedelta(seconds=i * 2)
        port = 41928 + i * 2
        pid += 2
        if i < 2:
            user = ["admin", "root"][i]
            lines.append(f"{ts_syslog(t)} mail sshd[{pid}]: Failed password for "
                         f"invalid user {user} from {ATTACKER} port {port} ssh2")
        else:
            lines.append(f"{ts_syslog(t)} mail sshd[{pid}]: Failed password for "
                         f"jhall from {ATTACKER} port {port} ssh2")

    # Giai đoạn 3 — đăng nhập THÀNH CÔNG bằng credential vừa dò được.
    t = dt.datetime(2026, 3, 7, 3, 14, 2)
    lines.append(f"{ts_syslog(t)} mail sshd[24242]: Accepted password for jhall "
                 f"from {ATTACKER} port 42104 ssh2")
    lines.append(f"{ts_syslog(t)} mail sshd[24242]: pam_unix(sshd:session): "
                 f"session opened for user jhall")
    lines.append(f"{ts_syslog(t + dt.timedelta(minutes=2))} mail sshd[24242]: "
                 f"Received disconnect from {ATTACKER} port 42104:11: "
                 f"disconnected by user")

    # Nhiễu lành tính: nhân viên đăng nhập bình thường từ mạng nội bộ, dùng
    # khoá công khai. Không có nhiễu thì bảng đếm sẵn chỉ toàn tấn công và
    # ngưỡng phát hiện trở nên vô nghĩa.
    for i in range(40):
        t = dt.datetime(2026, 3, 7, 8, 0) + dt.timedelta(minutes=i * 7)
        user = ["alice", "bob", "carol"][i % 3]
        lines.append(f"{ts_syslog(t)} mail sshd[{30000 + i}]: Accepted publickey "
                     f"for {user} from 10.0.0.{100 + i % 20} port {50000 + i} ssh2")

    # Một IP khác dò TÊN tài khoản (không phải mật khẩu) — để Security Agent
    # có cái phân biệt với kịch bản chính.
    for i in range(3):
        t = dt.datetime(2026, 3, 7, 9, 15, 22) + dt.timedelta(seconds=i * 4)
        lines.append(f"{ts_syslog(t)} mail sshd[{31002 + i}]: Invalid user "
                     f"{['oracle', 'postgres', 'jenkins'][i]} from "
                     f"198.51.100.77 port {60001 + i}")
    return lines


def gen_apache_log() -> list[str]:
    lines: list[str] = []
    base = dt.datetime(2026, 3, 7, 3, 5, 12)

    # Giai đoạn 1 — rà quét web: 412 đường dẫn khác nhau, 389 trả 404.
    # User-Agent để lộ công cụ quét, đúng như thực tế.
    paths = ([f"/wp-content/plugins/p{i}/readme.txt" for i in range(200)]
             + [f"/admin/{i}.php" for i in range(120)]
             + [f"/backup/{i}.sql" for i in range(92)])
    for i, path in enumerate(paths):
        t = base + dt.timedelta(milliseconds=i * 300)
        status, size = (404, 209) if i < 389 else (200, 4021)
        ua = "WPScan v3.8.20" if i % 3 else "Mozilla/5.0 (dirb 2.22)"
        lines.append(
            f'{ATTACKER} - - [{t.strftime("%d/%b/%Y:%H:%M:%S")} +0000] '
            f'"GET {path} HTTP/1.1" {status} {size} "-" "{ua}"')

    # Nhiễu lành tính, và cố ý dùng định dạng `common` (không có referer +
    # user-agent) để chứng minh một quy tắc YAML xử lý được cả hai định dạng.
    for i in range(25):
        t = dt.datetime(2026, 3, 7, 10, 20) + dt.timedelta(minutes=i * 3)
        page = ["/index.html", "/about.html", "/contact.html"][i % 3]
        lines.append(
            f'10.0.0.{50 + i % 10} - - [{t.strftime("%d/%b/%Y:%H:%M:%S")} +0000] '
            f'"GET {page} HTTP/1.1" 200 {8000 + i * 37}')
    return lines


if __name__ == "__main__":
    jobs = [
        (RAW / "linux-auth/sample_auth.log", gen_auth_log()),
        (RAW / "apache/sample_access.log", gen_apache_log()),
    ]
    for path, lines in jobs:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        print(f"[v] {path.relative_to(RAW.parent.parent)} ({len(lines)} dong)")
