"""Trình mô phỏng hành vi tấn công MITRE ATT&CK T1110 (Brute Force) an toàn
để kiểm thử mô hình Machine Learning & pipeline phát hiện (SIEM / AI Event Search).

Lưu ý an toàn:
- Script KHÔNG thực hiện kết nối mạng hay tấn công vào bất kỳ hệ thống thật nào.
- Script chỉ sinh dữ liệu log tổng hợp (synthetic raw logs) ở đúng định dạng thật
  cùng nhãn ground-truth và bảng đặc trưng (features) để đánh giá mô hình ML.
- Toàn bộ IP giả lập sử dụng dải địa chỉ tài liệu chuẩn RFC 5737
  (192.0.2.0/24, 198.51.100.0/24, 203.0.113.0/24) và dải nội bộ 10.0.0.0/24.

5 đặc trưng hành vi T1110 được mô phỏng trên cả 3 nguồn log:
  1. single_ip_many_fails   : Nhiều lần đăng nhập thất bại từ cùng một IP (T1110.001)
  2. single_account_targeted: Một tài khoản nhận nhiều lần thử xác thực (từ 1 IP & phân tán nhiều IP)
  3. password_spraying      : Nhiều tài khoản có chuỗi thất bại từ cùng một nguồn IP (T1110.003)
  4. failure_rate_spike     : Tần suất đăng nhập thất bại tăng đột biến so với baseline
  5. fail_then_success      : Đăng nhập thành công ngay sau chuỗi thất bại (T1110 -> T1078)
  + benign                  : Lưu lượng nền bình thường (để đo False Positive Rate)

3 nguồn log đầu ra:
  - Linux auth.log               (tương thích mappings/sources/sshd_auth.yaml)
  - Windows Security Event Logs  (tương thích mappings/sources/winsec_logon.yaml, Event 4624/4625)
  - Web Authentication Logs      (Apache combined log tương thích apache_access.yaml + JSONL chuẩn)

Cách chạy:
    uv run python scripts/simulate_t1110_bruteforce.py --verify-mappings
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import json
import math
import pathlib
import random
import statistics
import sys
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Any

REPO_ROOT = pathlib.Path(__file__).resolve().parents[1]
DEFAULT_OUT_DIR = REPO_ROOT / "datasets" / "raw" / "t1110_sim"

# Dải IP tài liệu chuẩn RFC 5737 (không trỏ tới máy chủ thật nào)
IP_SINGLE_BRUTE = "203.0.113.50"       # Kịch bản 1: 1 IP thử nhiều lần
IP_SPRAYER = "198.51.100.42"           # Kịch bản 3: 1 IP rải mật khẩu nhiều tài khoản
IP_SPIKE_BOTS = [                      # Kịch bản 4: đột biến tần suất
    "192.0.2.101", "192.0.2.102", "192.0.2.103",
]
IP_COMPROMISE = "203.0.113.99"         # Kịch bản 5: thất bại liên tiếp -> thành công
IP_DISTRIBUTED = [                     # Kịch bản 2: nhiều IP nhắm 1 tài khoản
    "198.51.100.11", "198.51.100.12", "198.51.100.13",
    "198.51.100.14", "198.51.100.15", "198.51.100.16",
]
BENIGN_IPS = [f"10.0.0.{i}" for i in range(20, 60)]

BENIGN_USERS = [
    "alice", "bob", "carol", "dave", "eve", "frank", "grace", "heidi",
    "ivan", "judy", "mallory", "oscar",
]
SPRAY_USERS = [
    "admin", "administrator", "root", "svc_backup", "svc_sql", "svc_deploy",
    "finance01", "hr_admin", "it_support", "jsmith", "jhall", "mtran",
    "nnguyen", "pham_an", "devops", "jenkins", "oracle", "postgres",
    "webadmin", "helpdesk", "ceo_office", "audit01", "vpn_user", "guest", "test",
]

BS = chr(92)  # Dấu gạch chéo ngược cho đường dẫn Windows
SVCHOST = f"C:{BS}Windows{BS}System32{BS}svchost.exe"
LSASS = f"C:{BS}Windows{BS}System32{BS}lsass.exe"
WINLOGON = f"C:{BS}Windows{BS}System32{BS}winlogon.exe"


@dataclass
class AuthEvent:
    """Sự kiện xác thực chuẩn hoá trung gian để sinh ra cả 3 định dạng log."""
    timestamp: dt.datetime
    source_type: str          # linux_auth | windows_security | web_auth
    source_ip: str
    source_port: int
    user_name: str
    outcome: str              # success | failure
    failure_reason: str       # bad_password | unknown_user | locked | ""
    scenario: str             # benign | single_ip_many_fails | single_account_targeted | password_spraying | failure_rate_spike | fail_then_success
    is_attack: int            # 0 hoặc 1
    host_name: str = ""
    auth_method: str = ""
    user_agent: str = ""
    http_status: int = 200
    endpoint: str = "/api/auth/login"


def ts_syslog(t: dt.datetime) -> str:
    """Syslog BSD: 'Mar  7 03:12:41' (ngày căn phải 2 ký tự, không có năm)."""
    return f"{t.strftime('%b')} {t.day:2d} {t.strftime('%H:%M:%S')}"


def ts_apache(t: dt.datetime) -> str:
    """Apache CLF timestamp: '07/Mar/2026:03:12:41 +0000'."""
    return t.strftime("%d/%b/%Y:%H:%M:%S +0000")


def ts_iso(t: dt.datetime) -> str:
    """ISO-8601 UTC."""
    return t.strftime("%Y-%m-%dT%H:%M:%SZ")


def generate_events(
    base_time: dt.datetime,
    seed: int = 42,
    scale: float = 1.0,
) -> list[AuthEvent]:
    """Sinh toàn bộ chuỗi sự kiện (baseline + 5 kịch bản T1110) cho 3 nguồn log."""
    rng = random.Random(seed)
    events: list[AuthEvent] = []

    def n_scaled(n: int) -> int:
        return max(3, int(round(n * scale)))

    sources = [
        ("linux_auth", "ssh-gw-01"),
        ("windows_security", "DC-01"),
        ("web_auth", "web-portal-01"),
    ]

    for source_type, host in sources:
        # ------------------------------------------------------------------
        # 0. BASELINE LÀNH TÍNH (60 phút: 08:00 -> 09:00)
        #    Bao gồm đăng nhập thành công bình thường và vài lần gõ nhầm mật khẩu
        #    (1-2 lần sai rồi đúng ngay) để test False Positive của model ML.
        # ------------------------------------------------------------------
        for minute in range(60):
            # 2-4 lượt đăng nhập thành công mỗi phút (giây khác nhau để tránh trùng event_id)
            n_benign = rng.randint(2, 4)
            sec_slots = sorted(rng.sample(range(0, 42), n_benign))
            for sec in sec_slots:
                t = base_time + dt.timedelta(minutes=minute, seconds=sec)
                user = rng.choice(BENIGN_USERS)
                ip = rng.choice(BENIGN_IPS)
                port = rng.randint(40000, 60000)

                # 12% khả năng nhân viên gõ nhầm mật khẩu 1 lần trước khi đúng
                if rng.random() < 0.12:
                    events.append(AuthEvent(
                        timestamp=t,
                        source_type=source_type,
                        source_ip=ip,
                        source_port=port,
                        user_name=user,
                        outcome="failure",
                        failure_reason="bad_password",
                        scenario="benign",
                        is_attack=0,
                        host_name=host,
                        auth_method="password",
                        user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/131.0",
                        http_status=401,
                    ))
                    t = t + dt.timedelta(seconds=rng.randint(4, 12))
                    port += 1

                events.append(AuthEvent(
                    timestamp=t,
                    source_type=source_type,
                    source_ip=ip,
                    source_port=port,
                    user_name=user,
                    outcome="success",
                    failure_reason="",
                    scenario="benign",
                    is_attack=0,
                    host_name=host,
                    auth_method="publickey" if source_type == "linux_auth" else "Kerberos",
                    user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/131.0",
                    http_status=200,
                ))

        # ------------------------------------------------------------------
        # 1. NHIỀU LẦN ĐĂNG NHẬP THẤT BẠI TỪ CÙNG MỘT IP (08:10 -> 08:12)
        #    T1110.001 Password Guessing: 1 IP thử 60 lần liên tiếp vào 1-2 tài khoản
        # ------------------------------------------------------------------
        t1_start = base_time + dt.timedelta(minutes=10)
        count1 = n_scaled(60)
        for i in range(count1):
            t = t1_start + dt.timedelta(seconds=i * 2)
            user = "admin" if i < count1 - 5 else "root"
            events.append(AuthEvent(
                timestamp=t,
                source_type=source_type,
                source_ip=IP_SINGLE_BRUTE,
                source_port=41000 + i,
                user_name=user,
                outcome="failure",
                failure_reason="bad_password",
                scenario="single_ip_many_fails",
                is_attack=1,
                host_name=host,
                auth_method="password",
                user_agent="python-requests/2.32.3",
                http_status=401,
            ))

        # ------------------------------------------------------------------
        # 2. MỘT TÀI KHOẢN NHẬN NHIỀU LẦN THỬ XÁC THỰC (08:20 -> 08:22)
        #    Distributed Brute Force: 6 IP khác nhau cùng nhắm vào 'svc_finance'
        #    (Mỗi IP chỉ thử 5 lần/phút -> lách ngưỡng theo IP, nhưng tài khoản
        #    nhận 30 lần/phút -> model gom theo user sẽ bắt được)
        # ------------------------------------------------------------------
        t2_start = base_time + dt.timedelta(minutes=20)
        count2 = n_scaled(60)
        for i in range(count2):
            t = t2_start + dt.timedelta(seconds=i * 2)
            ip = IP_DISTRIBUTED[i % len(IP_DISTRIBUTED)]
            events.append(AuthEvent(
                timestamp=t,
                source_type=source_type,
                source_ip=ip,
                source_port=45000 + i,
                user_name="svc_finance",
                outcome="failure",
                failure_reason="bad_password",
                scenario="single_account_targeted",
                is_attack=1,
                host_name=host,
                auth_method="password",
                user_agent="curl/8.7.1",
                http_status=401,
            ))

        # ------------------------------------------------------------------
        # 3. NHIỀU TÀI KHOẢN CÓ CHUỖI THẤT BẠI TỪ CÙNG NGUỒN (08:30 -> 08:34)
        #    T1110.003 Password Spraying: 1 IP thử 25 tài khoản khác nhau (mỗi tài khoản 2 lần)
        # ------------------------------------------------------------------
        t3_start = base_time + dt.timedelta(minutes=30)
        idx = 0
        for round_num in range(2):
            for user in SPRAY_USERS:
                t = t3_start + dt.timedelta(seconds=idx * 4)
                reason = "unknown_user" if user in {"guest", "test", "oracle", "postgres", "jenkins", "ceo_office"} else "bad_password"
                events.append(AuthEvent(
                    timestamp=t,
                    source_type=source_type,
                    source_ip=IP_SPRAYER,
                    source_port=48000 + idx,
                    user_name=user,
                    outcome="failure",
                    failure_reason=reason,
                    scenario="password_spraying",
                    is_attack=1,
                    host_name=host,
                    auth_method="password",
                    user_agent="Hydra/9.5 (simulated-ml-test)",
                    http_status=401,
                ))
                idx += 1

        # ------------------------------------------------------------------
        # 4. TẦN SUẤT ĐĂNG NHẬP THẤT BẠI TĂNG BẤT THƯỜNG (08:42 -> 08:44)
        #    Burst spike: 90 lần thất bại dồn nén trong 90 giây (~60 fails/phút
        #    so với baseline ~0-2 fails/phút)
        # ------------------------------------------------------------------
        t4_start = base_time + dt.timedelta(minutes=42)
        count4 = n_scaled(90)
        for i in range(count4):
            t = t4_start + dt.timedelta(seconds=i)
            ip = IP_SPIKE_BOTS[i % len(IP_SPIKE_BOTS)]
            user = SPRAY_USERS[i % 10]
            events.append(AuthEvent(
                timestamp=t,
                source_type=source_type,
                source_ip=ip,
                source_port=51000 + i,
                user_name=user,
                outcome="failure",
                failure_reason="bad_password",
                scenario="failure_rate_spike",
                is_attack=1,
                host_name=host,
                auth_method="password",
                user_agent="Go-http-client/1.1",
                http_status=429 if i > count4 * 0.7 else 401,
            ))

        # ------------------------------------------------------------------
        # 5. ĐĂNG NHẬP THÀNH CÔNG SAU MỘT CHUỖI THẤT BẠI (08:52 -> 08:54)
        #    T1110 -> T1078 Valid Accounts: 40 lần sai liên tiếp vào 'jhall'
        #    rồi đăng nhập THÀNH CÔNG từ cùng IP!
        # ------------------------------------------------------------------
        t5_start = base_time + dt.timedelta(minutes=52)
        count5 = n_scaled(40)
        for i in range(count5):
            t = t5_start + dt.timedelta(seconds=i * 2)
            events.append(AuthEvent(
                timestamp=t,
                source_type=source_type,
                source_ip=IP_COMPROMISE,
                source_port=55000 + i,
                user_name="jhall",
                outcome="failure",
                failure_reason="bad_password",
                scenario="fail_then_success",
                is_attack=1,
                host_name=host,
                auth_method="password",
                user_agent="Mozilla/5.0 (X11; Linux x86_64) Gecko/20100101 Firefox/128.0",
                http_status=401,
            ))
        # Lần đăng nhập THÀNH CÔNG ngay sau chuỗi thất bại
        t5_success = t5_start + dt.timedelta(seconds=count5 * 2 + 3)
        events.append(AuthEvent(
            timestamp=t5_success,
            source_type=source_type,
            source_ip=IP_COMPROMISE,
            source_port=55000 + count5 + 1,
            user_name="jhall",
            outcome="success",
            failure_reason="",
            scenario="fail_then_success",
            is_attack=1,
            host_name=host,
            auth_method="password",
            user_agent="Mozilla/5.0 (X11; Linux x86_64) Gecko/20100101 Firefox/128.0",
            http_status=200,
        ))

    events.sort(key=lambda e: e.timestamp)
    return events


# ==========================================================================
# BỘ ĐỊNH DẠNG 3 NGUỒN LOG THÔ
# ==========================================================================

def render_linux_auth(events: list[AuthEvent]) -> list[str]:
    """Xuất log Linux auth.log tương thích mappings/sources/sshd_auth.yaml."""
    lines: list[str] = []
    pid = 21000
    for e in events:
        if e.source_type != "linux_auth":
            continue
        pid += 1
        ts = ts_syslog(e.timestamp)
        if e.outcome == "failure":
            if e.failure_reason == "unknown_user":
                lines.append(
                    f"{ts} {e.host_name} sshd[{pid}]: Failed password for "
                    f"invalid user {e.user_name} from {e.source_ip} port {e.source_port} ssh2"
                )
            else:
                lines.append(
                    f"{ts} {e.host_name} sshd[{pid}]: Failed password for "
                    f"{e.user_name} from {e.source_ip} port {e.source_port} ssh2"
                )
        else:
            method = "publickey" if e.auth_method == "publickey" else "password"
            lines.append(
                f"{ts} {e.host_name} sshd[{pid}]: Accepted {method} for "
                f"{e.user_name} from {e.source_ip} port {e.source_port} ssh2"
            )
            lines.append(
                f"{ts} {e.host_name} sshd[{pid}]: pam_unix(sshd:session): "
                f"session opened for user {e.user_name}"
            )
    return lines


def render_windows_security(events: list[AuthEvent]) -> list[str]:
    """Xuất Windows Security Event Logs (JSONL 4624/4625) tương thích winsec_logon.yaml."""
    lines: list[str] = []
    for e in events:
        if e.source_type != "windows_security":
            continue
        if e.outcome == "failure":
            substatus = {
                "bad_password": "0xC000006A",
                "unknown_user": "0xC0000064",
                "locked": "0xC0000234",
            }.get(e.failure_reason, "0xC000006A")
            rec = {
                "EventCode": "4625",
                "TimeCreated": ts_iso(e.timestamp),
                "Computer": e.host_name,
                "TargetUserName": e.user_name,
                "TargetDomainName": "CORP",
                "LogonType": "3" if e.scenario != "single_ip_many_fails" else "10",
                "IpAddress": e.source_ip,
                "IpPort": str(e.source_port),
                "Status": "0xC000006D",
                "SubStatus": substatus,
                "AuthenticationPackageName": "NTLM",
                "WorkstationName": "EXT-HOST" if e.is_attack else "WS-OFFICE",
                "ProcessName": SVCHOST,
            }
        else:
            rec = {
                "EventCode": "4624",
                "TimeCreated": ts_iso(e.timestamp),
                "Computer": e.host_name,
                "TargetUserName": f"CORP{BS}{e.user_name}",
                "TargetDomainName": "CORP",
                "LogonType": "3" if e.is_attack else "2",
                "IpAddress": e.source_ip,
                "IpPort": str(e.source_port),
                "AuthenticationPackageName": "NTLM" if e.is_attack else "Kerberos",
                "WorkstationName": "EXT-HOST" if e.is_attack else "WS-OFFICE",
                "ProcessName": LSASS if e.is_attack else WINLOGON,
            }
        lines.append(json.dumps(rec, ensure_ascii=False))
    return lines


def render_web_apache(events: list[AuthEvent]) -> list[str]:
    """Xuất Web Authentication Log theo định dạng Apache Combined (apache_access.yaml)."""
    lines: list[str] = []
    for e in events:
        if e.source_type != "web_auth":
            continue
        size = 512 if e.outcome == "success" else 184
        # Đưa username vào query (hoặc remote_user khi success) để dễ phân tích
        remote_user = e.user_name if e.outcome == "success" else "-"
        lines.append(
            f'{e.source_ip} - {remote_user} [{ts_apache(e.timestamp)}] '
            f'"POST {e.endpoint}?user={e.user_name} HTTP/1.1" '
            f'{e.http_status} {size} "https://portal.corp.local/login" "{e.user_agent}"'
        )
    return lines


def render_web_jsonl(events: list[AuthEvent]) -> list[str]:
    """Xuất Web Authentication Log dạng JSONL cấu trúc (phổ biến cho ứng dụng web/API)."""
    lines: list[str] = []
    for e in events:
        if e.source_type != "web_auth":
            continue
        rec = {
            "timestamp": ts_iso(e.timestamp),
            "host": e.host_name,
            "source_ip": e.source_ip,
            "source_port": e.source_port,
            "http_method": "POST",
            "endpoint": e.endpoint,
            "user_name": e.user_name,
            "http_status": e.http_status,
            "event_outcome": e.outcome,
            "auth_failure_reason": e.failure_reason,
            "user_agent": e.user_agent,
        }
        lines.append(json.dumps(rec, ensure_ascii=False))
    return lines


# ==========================================================================
# TRÍCH XUẤT ĐẶC TRƯNG CỬA SỔ 1 PHÚT CHO MÔ HÌNH ML
# ==========================================================================

def extract_ml_features(events: list[AuthEvent]) -> list[dict[str, Any]]:
    """Tổng hợp đặc trưng theo cửa sổ 1 phút + nguồn log để test mô hình ML.

    Mỗi dòng đại diện cho 1 cặp (source_type, window_1m, source_ip) kèm đầy đủ
    5 nhóm đặc trưng hành vi T1110 + nhãn ground-truth.
    """
    # Tính baseline tần suất thất bại theo (source_type, window_1m)
    fails_per_min: dict[tuple[str, str], int] = defaultdict(int)
    user_fails_per_min: dict[tuple[str, str, str], int] = defaultdict(int)
    user_unique_ips: dict[tuple[str, str, str], set[str]] = defaultdict(set)

    buckets: dict[tuple[str, str, str], list[AuthEvent]] = defaultdict(list)

    for e in events:
        win = e.timestamp.strftime("%Y-%m-%dT%H:%M:00Z")
        buckets[(e.source_type, win, e.source_ip)].append(e)
        if e.outcome == "failure":
            fails_per_min[(e.source_type, win)] += 1
            user_fails_per_min[(e.source_type, win, e.user_name)] += 1
            user_unique_ips[(e.source_type, win, e.user_name)].add(e.source_ip)

    # Thống kê mean/std của tổng số lần thất bại mỗi phút theo từng nguồn
    source_min_counts: dict[str, list[int]] = defaultdict(list)
    all_windows = sorted({e.timestamp.strftime("%Y-%m-%dT%H:%M:00Z") for e in events})
    all_sources = sorted({e.source_type for e in events})
    for src in all_sources:
        for win in all_windows:
            source_min_counts[src].append(fails_per_min.get((src, win), 0))

    baseline_stats: dict[str, tuple[float, float]] = {}
    for src, vals in source_min_counts.items():
        # Dùng median & MAD (hoặc trimmed stats) để không bị kéo lệch bởi chính burst
        med = statistics.median(vals)
        mad = statistics.median([abs(v - med) for v in vals]) or 1.0
        baseline_stats[src] = (med, mad * 1.4826)

    # Theo dõi lịch sử chuỗi thất bại gần nhất theo (source_type, source_ip, user_name)
    # để bắt chính xác pattern 5 (thành công ngay sau chuỗi thất bại, kể cả vắt qua ranh giới phút)
    fail_streak_by_pair: dict[tuple[str, str, str], int] = defaultdict(int)
    success_after_streak_windows: set[tuple[str, str, str]] = set()
    max_streak_before_success: dict[tuple[str, str, str], int] = defaultdict(int)

    for e in events:
        pair = (e.source_type, e.source_ip, e.user_name)
        win = e.timestamp.strftime("%Y-%m-%dT%H:%M:00Z")
        if e.outcome == "failure":
            fail_streak_by_pair[pair] += 1
        elif e.outcome == "success":
            if fail_streak_by_pair[pair] >= 5:
                key = (e.source_type, win, e.source_ip)
                success_after_streak_windows.add(key)
                max_streak_before_success[key] = max(
                    max_streak_before_success[key], fail_streak_by_pair[pair]
                )
            fail_streak_by_pair[pair] = 0

    rows: list[dict[str, Any]] = []
    for (src, win, ip), evs in sorted(buckets.items()):
        total = len(evs)
        fails = sum(1 for x in evs if x.outcome == "failure")
        succs = total - fails
        fail_ratio = round(fails / total, 4) if total else 0.0
        uniq_users_failed = len({x.user_name for x in evs if x.outcome == "failure"})
        unknown_user_fails = sum(
            1 for x in evs if x.outcome == "failure" and x.failure_reason == "unknown_user"
        )

        # Max số lần thất bại nhắm vào 1 user (tính gộp mọi IP trong cùng phút -> bắt Distributed Brute Force)
        max_user_fails_global = max(
            (user_fails_per_min[(src, win, x.user_name)] for x in evs if x.outcome == "failure"),
            default=0,
        )
        max_user_unique_ips = max(
            (len(user_unique_ips[(src, win, x.user_name)]) for x in evs if x.outcome == "failure"),
            default=0,
        )

        # Z-score tần suất thất bại của toàn nguồn trong phút đó
        med, std = baseline_stats[src]
        win_total_fails = fails_per_min.get((src, win), 0)
        fail_rate_zscore = round((win_total_fails - med) / max(std, 1.0), 3)

        # Cờ đăng nhập thành công sau chuỗi thất bại (>= 5 lần sai trước đó)
        key = (src, win, ip)
        has_success_after_streak = 1 if key in success_after_streak_windows else 0
        streak_len = max_streak_before_success.get(key, 0)

        # Nhãn ground-truth
        attack_scenarios = sorted({x.scenario for x in evs if x.is_attack == 1})
        label = 1 if attack_scenarios else 0
        scenario = "|".join(attack_scenarios) if attack_scenarios else "benign"

        rows.append({
            "source_type": src,
            "window_1m": win,
            "source_ip": ip,
            "total_attempts": total,
            "failed_attempts": fails,
            "success_attempts": succs,
            "fail_ratio": fail_ratio,
            "unique_users_failed_from_ip": uniq_users_failed,
            "unknown_user_fails": unknown_user_fails,
            "max_target_user_fails_1m": max_user_fails_global,
            "max_target_user_unique_ips_1m": max_user_unique_ips,
            "window_total_fails": win_total_fails,
            "fail_rate_zscore": fail_rate_zscore,
            "success_after_fail_streak": has_success_after_streak,
            "fail_streak_before_success": streak_len,
            "label": label,
            "scenario": scenario,
        })

    return rows


# ==========================================================================
# KIỂM THỬ TÍCH HỢP VỚI BỘ ÁNH XẠ YAML CỦA DỰ ÁN & BỘ PHÁT HIỆN MẪU
# ==========================================================================

def verify_with_project_mappings(out_dir: pathlib.Path, year_hint: int) -> bool:
    """Chạy thử 3 file log vừa sinh qua đúng mapping engine của AI_Event_Search."""
    sys.path.insert(0, str(REPO_ROOT))
    from app.data import quality
    from app.data.mapping import engine, spec

    checks = [
        ("sshd_auth.yaml", out_dir / "linux_auth.log", "text"),
        ("winsec_logon.yaml", out_dir / "windows_security.jsonl", "jsonl"),
        ("apache_access.yaml", out_dir / "web_auth_apache.log", "text"),
    ]

    all_ok = True
    print("\n=== KIỂM THỬ ÁNH XẠ YAML (AI_Event_Search Mapping Engine) ===")
    for yaml_name, log_path, fmt in checks:
        rule = spec.load(REPO_ROOT / "mappings" / "sources" / yaml_name)
        lines = log_path.read_text(encoding="utf-8").splitlines()
        if fmt == "jsonl":
            records = [json.loads(line) for line in lines if line.strip()]
            rows, unparsed, st = engine.run_records(rule, records, year_hint=year_hint)
        else:
            rows, unparsed, st = engine.run_text(rule, lines, year_hint=year_hint)

        q_results = quality.run_checks(rule, rows, st.parse_rate)
        blocking = [q for q in q_results if q.is_blocking]
        status = "PASS" if (not blocking and len(unparsed) == 0) else "FAIL"
        if status != "PASS":
            all_ok = False
        print(
            f"  [{status}] {yaml_name:20s} | file={log_path.name:24s} | "
            f"rows={len(rows):4d} | unparsed={len(unparsed)} | "
            f"parse_rate={st.parse_rate * 100:5.1f}% | blocking_errors={len(blocking)}"
        )
        for b in blocking:
            print(f"         -> BLOCKING: {b}")
    return all_ok


def evaluate_rule_baseline(feature_rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Đánh giá nhanh bằng bộ ngưỡng 5 đặc trưng T1110 để kiểm tra tính tách biệt dữ liệu."""
    tp = fp = tn = fn = 0
    scenario_hits: dict[str, list[int]] = defaultdict(lambda: [0, 0])  # [detected, total]

    for r in feature_rows:
        # 5 dấu hiệu hành vi T1110
        sig1_ip_fails = r["failed_attempts"] >= 10
        sig2_acct_targeted = r["max_target_user_fails_1m"] >= 10
        sig3_spray = r["unique_users_failed_from_ip"] >= 5
        sig4_spike = r["fail_rate_zscore"] >= 8.0 and r["failed_attempts"] >= 3
        sig5_compromise = r["success_after_fail_streak"] == 1

        pred = 1 if (sig1_ip_fails or sig2_acct_targeted or sig3_spray or sig4_spike or sig5_compromise) else 0
        y = r["label"]

        if pred == 1 and y == 1:
            tp += 1
        elif pred == 1 and y == 0:
            fp += 1
        elif pred == 0 and y == 0:
            tn += 1
        else:
            fn += 1

        for sc in r["scenario"].split("|"):
            scenario_hits[sc][1] += 1
            if pred == 1:
                scenario_hits[sc][0] += 1

    precision = tp / (tp + fp) if (tp + fp) else 0.0
    recall = tp / (tp + fn) if (tp + fn) else 0.0
    f1 = 2 * precision * recall / (precision + recall) if (precision + recall) else 0.0

    print("\n=== KIỂM TRA 5 ĐẶC TRƯNG HÀNH VI T1110 (Baseline Sanity Check) ===")
    print(f"  TP={tp}  FP={fp}  TN={tn}  FN={fn}")
    print(f"  Precision={precision:.4f}  Recall={recall:.4f}  F1={f1:.4f}")
    print("  Chi tiết theo từng kịch bản:")
    for sc, (det, tot) in sorted(scenario_hits.items()):
        rate = (det / tot * 100) if tot else 0.0
        print(f"    - {sc:26s}: {det:3d}/{tot:3d} ({rate:5.1f}% flagged)")

    return {
        "tp": tp, "fp": fp, "tn": tn, "fn": fn,
        "precision": precision, "recall": recall, "f1": f1,
    }


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Sinh dữ liệu log mô phỏng T1110 Brute Force (Linux/Windows/Web) để test model ML."
    )
    parser.add_argument(
        "--out-dir",
        type=pathlib.Path,
        default=DEFAULT_OUT_DIR,
        help=f"Thư mục lưu file đầu ra (mặc định: {DEFAULT_OUT_DIR})",
    )
    parser.add_argument("--seed", type=int, default=42, help="Random seed để tái lập kết quả")
    parser.add_argument("--scale", type=float, default=1.0, help="Hệ số nhân số lượng sự kiện tấn công")
    parser.add_argument(
        "--verify-mappings",
        action="store_true",
        help="Kiểm thử các file log thô qua mapping engine của AI_Event_Search",
    )
    args = parser.parse_args()

    base_time = dt.datetime(2026, 3, 7, 8, 0, 0, tzinfo=dt.timezone.utc)
    events = generate_events(base_time=base_time, seed=args.seed, scale=args.scale)

    out_dir: pathlib.Path = args.out_dir
    out_dir.mkdir(parents=True, exist_ok=True)

    outputs = [
        (out_dir / "linux_auth.log", render_linux_auth(events)),
        (out_dir / "windows_security.jsonl", render_windows_security(events)),
        (out_dir / "web_auth_apache.log", render_web_apache(events)),
        (out_dir / "web_auth.jsonl", render_web_jsonl(events)),
    ]

    print(f"=== SINH DỮ LIỆU MÔ PHỎNG T1110 BRUTE FORCE ({len(events)} sự kiện) ===")
    for path, lines in outputs:
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        print(f"  [v] {path} ({len(lines)} dòng)")

    # Xuất ground truth từng sự kiện
    gt_path = out_dir / "t1110_ground_truth.jsonl"
    with gt_path.open("w", encoding="utf-8") as f:
        for e in events:
            f.write(json.dumps({
                "timestamp": ts_iso(e.timestamp),
                "source_type": e.source_type,
                "host_name": e.host_name,
                "source_ip": e.source_ip,
                "user_name": e.user_name,
                "outcome": e.outcome,
                "failure_reason": e.failure_reason,
                "scenario": e.scenario,
                "label": e.is_attack,
            }, ensure_ascii=False) + "\n")
    print(f"  [v] {gt_path} ({len(events)} dòng)")

    # Xuất bảng đặc trưng 1 phút cho ML
    feature_rows = extract_ml_features(events)
    feat_path = out_dir / "t1110_features_1m.csv"
    if feature_rows:
        with feat_path.open("w", encoding="utf-8", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=list(feature_rows[0].keys()))
            writer.writeheader()
            writer.writerows(feature_rows)
    print(f"  [v] {feat_path} ({len(feature_rows)} cửa sổ đặc trưng)")

    evaluate_rule_baseline(feature_rows)

    if args.verify_mappings:
        ok = verify_with_project_mappings(out_dir, year_hint=base_time.year)
        if not ok:
            return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
