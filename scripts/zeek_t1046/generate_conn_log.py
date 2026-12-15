#!/usr/bin/env python3
"""Trình mô phỏng hành vi tấn công MITRE ATT&CK T1046 (Network Service Discovery)
an toàn trên nguồn log Zeek (`conn.log`) để kiểm thử mô hình Machine Learning &
pipeline phát hiện (SIEM / AI Event Search).

Lưu ý an toàn:
- Script KHÔNG thực hiện kết nối mạng hay rà quét vào bất kỳ hệ thống thật nào.
- Script chỉ sinh dữ liệu log Zeek `conn.log` tổng hợp (TSV chuẩn Zeek & JSONL)
  cùng nhãn ground-truth và bảng đặc trưng 60 giây (15 đặc trưng chuẩn T1046)
  để kiểm thử ánh xạ YAML và đánh giá mô hình ML.
- Toàn bộ IP kẻ tấn công sử dụng dải địa chỉ tài liệu chuẩn RFC 5737
  (192.0.2.0/24, 198.51.100.0/24, 203.0.113.0/24) và dải nội bộ 10.0.0.0/24.

5 đặc trưng hành vi T1046 được mô phỏng trên Zeek `conn.log`:
  1. many_ports_single_ip       : Một IP kết nối đến nhiều port khác nhau (Vertical Port Scan)
  2. many_hosts_short_time      : Một IP kết nối đến nhiều host trong thời gian ngắn (Horizontal Sweep)
  3. failed_connections_burst   : Nhiều kết nối có trạng thái thất bại (S0/REJ/RSTO/RSTOS0)
  4. connection_volume_spike    : Số lượng kết nối tăng đột biến so với baseline của chính IP đó
  5. baseline_service_deviation : Hành vi truy cập dịch vụ/port khác biệt đáng kể so với baseline
  + benign                      : Lưu lượng nền bình thường (để đo False Positive Rate)

Đầu ra mặc định (`datasets/raw/t1046_sim/`):
  - zeek_conn.log               (Zeek TSV chuẩn `#fields`, tương thích `mappings/sources/zeek_conn.yaml`)
  - zeek_conn.jsonl             (Zeek JSONL, tương thích `mappings/templates/zeek_json.yaml`)
  - t1046_ground_truth.jsonl    (nhãn ground-truth từng kết nối)
  - t1046_features_60s.csv      (15 đặc trưng cửa sổ 60 giây khớp `app/ml/features/t1046.py`)

Cách chạy:
    uv run python scripts/zeek_t1046/generate_conn_log.py --verify-mappings
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import ipaddress
import json
import math
import pathlib
import random
import secrets
import statistics
import string
import sys
from collections import defaultdict
from dataclasses import dataclass
from typing import Any, Sequence

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
DEFAULT_OUT_DIR = REPO_ROOT / "datasets" / "raw" / "t1046_sim"
UTC = dt.timezone.utc
WINDOW_SECONDS = 60

_UID_ALPHABET = string.ascii_letters + string.digits

# ══════════════════════════════════════════════════════════════════════════
# Dải IP mô phỏng an toàn (RFC 5737 + dải nội bộ 10.0.0.0/24)
# ══════════════════════════════════════════════════════════════════════════

IP_VERTICAL_SCANNER = "203.0.113.50"   # Kịch bản 1: 1 IP kết nối nhiều port khác nhau
IP_HORIZONTAL_SCANNER = "198.51.100.42"  # Kịch bản 2: 1 IP kết nối nhiều host trong thời gian ngắn
IP_FAILED_BURST = "198.51.100.77"      # Kịch bản 3: Nhiều kết nối có trạng thái thất bại
IP_VOLUME_SPIKE = "192.0.2.101"        # Kịch bản 4: Số lượng kết nối tăng đột biến so với baseline
IP_BASELINE_DEV = "203.0.113.99"       # Kịch bản 5: Truy cập dịch vụ/port khác biệt hẳn baseline

ATTACKER_IPS: tuple[str, ...] = (
    IP_VERTICAL_SCANNER,
    IP_HORIZONTAL_SCANNER,
    IP_FAILED_BURST,
    IP_VOLUME_SPIKE,
    IP_BASELINE_DEV,
)

# 40 máy nội bộ lành tính (10.0.0.20..59); không bao giờ tấn công -> dùng đo FP=0.
BENIGN_IPS: list[str] = [f"10.0.0.{i}" for i in range(20, 60)]
# 5 máy lành tính có mật độ kết nối >= 5/phút để vượt guardrail min_events>=5 và test FP thật của ML.
ACTIVE_BENIGN_IPS: tuple[str, ...] = tuple(BENIGN_IPS[:5])

INTERNAL_TARGETS: tuple[str, ...] = tuple(f"10.0.0.{i}" for i in range(10, 38))  # 28 host đích
VERTICAL_TARGET_IP = "10.0.0.10"
DNS_SERVER_IP = "10.0.0.2"
NTP_SERVER_IP = "10.0.0.3"
SSH_BASTION_IP = "10.0.0.10"
EXTERNAL_WEB_IPS: tuple[str, ...] = (
    "192.0.2.40", "192.0.2.41", "192.0.2.42", "192.0.2.43",
)

# ══════════════════════════════════════════════════════════════════════════
# Chuẩn cột Zeek conn.log TSV (21 cột chuẩn + hỗ trợ ip_proto của Zeek 9.x)
# ══════════════════════════════════════════════════════════════════════════

ZEEK_TSV_FIELDS: tuple[str, ...] = (
    "ts",
    "uid",
    "id.orig_h",
    "id.orig_p",
    "id.resp_h",
    "id.resp_p",
    "proto",
    "service",
    "duration",
    "orig_bytes",
    "resp_bytes",
    "conn_state",
    "local_orig",
    "local_resp",
    "missed_bytes",
    "history",
    "orig_pkts",
    "orig_ip_bytes",
    "resp_pkts",
    "resp_ip_bytes",
    "tunnel_parents",
)

ZEEK_TSV_TYPES: tuple[str, ...] = (
    "time",
    "string",
    "addr",
    "port",
    "addr",
    "port",
    "enum",
    "string",
    "interval",
    "count",
    "count",
    "string",
    "bool",
    "bool",
    "count",
    "string",
    "count",
    "count",
    "count",
    "count",
    "set[string]",
)

FAILED_CONN_STATES: frozenset[str] = frozenset({
    "S0", "REJ", "RSTO", "RSTOS0", "RSTRH", "SH", "SHR", "blocked", "failed",
})
UDP_PORTS: frozenset[int] = frozenset({53, 67, 69, 123, 137, 138, 161, 162, 500, 514, 623})
PROTO_NUMBERS: dict[str, str] = {"tcp": "6", "udp": "17", "icmp": "1"}

# 64 cổng mục tiêu cho Vertical Port Scan (bao gồm TCP & UDP phổ biến)
VERTICAL_SCAN_PORTS: tuple[int, ...] = (
    21, 22, 23, 25, 53, 67, 69, 80, 88, 110,
    111, 123, 135, 137, 138, 139, 143, 161, 162, 389,
    443, 445, 465, 500, 514, 587, 623, 636, 873, 993,
    995, 1080, 1433, 1434, 1521, 1723, 2049, 2181, 2375, 2376,
    3000, 3128, 3306, 3389, 4444, 5000, 5432, 5601, 5672, 5900,
    5985, 5986, 6379, 6443, 7001, 8000, 8080, 8081, 8443, 8888,
    9000, 9090, 9200, 9300,
)

HORIZONTAL_PORTS: tuple[tuple[int, str, str], ...] = (
    (22, "tcp", "ssh"),
    (80, "tcp", "http"),
    (443, "tcp", "ssl"),
    (445, "tcp", "smb"),
)

# Cổng & dịch vụ nền của IP_BASELINE_DEV: CHỈ {53, 80, 443}
BASELINE_DEV_NORMAL_SERVICES: tuple[tuple[int, str, str], ...] = (
    (53, "udp", "dns"),
    (80, "tcp", "http"),
    (443, "tcp", "ssl"),
)

# 26 cổng dịch vụ bất thường — TÁCH BIỆT 100% khỏi baseline {53, 80, 443}
ANOMALOUS_SERVICES: tuple[tuple[int, str, str], ...] = (
    (21, "tcp", "ftp"),
    (22, "tcp", "ssh"),
    (23, "tcp", "telnet"),
    (25, "tcp", "smtp"),
    (111, "tcp", "rpcbind"),
    (135, "tcp", "dce_rpc"),
    (139, "tcp", "netbios-ssn"),
    (161, "udp", "snmp"),
    (389, "tcp", "ldap"),
    (445, "tcp", "smb"),
    (514, "udp", "syslog"),
    (623, "udp", "ipmi"),
    (1433, "tcp", "tds"),
    (1521, "tcp", "oracle"),
    (2049, "tcp", "nfs"),
    (2375, "tcp", "docker"),
    (3306, "tcp", "mysql"),
    (3389, "tcp", "rdp"),
    (5432, "tcp", "postgresql"),
    (5900, "tcp", "rfb"),
    (5985, "tcp", "winrm"),
    (6379, "tcp", "redis"),
    (6443, "tcp", "k8s-api"),
    (9200, "tcp", "elasticsearch"),
    (11211, "tcp", "memcached"),
    (27017, "tcp", "mongodb"),
)

PORT_SERVICE_NAMES: dict[int, str] = {
    21: "ftp", 22: "ssh", 23: "telnet", 25: "smtp", 53: "dns", 80: "http",
    88: "krb_tcp", 110: "pop3", 123: "ntp", 135: "dce_rpc", 139: "netbios-ssn",
    143: "imap", 161: "snmp", 389: "ldap", 443: "ssl", 445: "smb",
    636: "ldaps", 1433: "tds", 2375: "docker", 3306: "mysql", 3389: "rdp",
    5432: "postgresql", 5900: "rfb", 5985: "winrm", 6379: "redis",
    6443: "k8s-api", 8080: "http", 8443: "ssl", 9200: "elasticsearch",
    11211: "memcached", 27017: "mongodb",
}

ALL_ATTACK_SCENARIOS: tuple[str, ...] = (
    "many_ports_single_ip",
    "many_hosts_short_time",
    "failed_connections_burst",
    "connection_volume_spike",
    "baseline_service_deviation",
)

# Đúng 15 đặc trưng theo thứ tự khớp 100% với app/ml/registry.py:T1046_FEATURES
T1046_FEATURE_COLUMNS: tuple[str, ...] = (
    "conn_count",
    "unique_dst_ip_count",
    "unique_dst_port_count",
    "unique_service_count",
    "failed_conn_count",
    "failed_conn_ratio",
    "conn_rate",
    "avg_conn_duration",
    "total_orig_bytes",
    "total_resp_bytes",
    "unique_dst_ip_port_count",
    "dst_port_entropy",
    "dst_ip_entropy",
    "new_dst_port_ratio",
    "conn_count_zscore",
)


@dataclass
class ConnEvent:
    """Sự kiện kết nối mạng chuẩn hoá trung gian để sinh Zeek conn.log (TSV & JSONL)."""

    timestamp: dt.datetime
    uid: str
    source_ip: str
    source_port: int
    destination_ip: str
    destination_port: int
    proto: str                 # tcp | udp
    service: str | None        # dns | http | ssl | ssh | ... | None
    duration: float | None
    orig_bytes: int
    resp_bytes: int
    conn_state: str            # SF | S0 | REJ | RSTO | RSTOS0
    local_orig: bool
    local_resp: bool
    missed_bytes: int
    history: str
    orig_pkts: int
    orig_ip_bytes: int
    resp_pkts: int
    resp_ip_bytes: int
    scenario: str              # benign | 5 kịch bản T1046
    is_attack: int             # 0 hoặc 1

    @property
    def ts(self) -> float:
        return self.timestamp.timestamp()

    def _tsv_field_map(self) -> dict[str, str]:
        return {
            "ts": f"{self.ts:.6f}",
            "uid": self.uid,
            "id.orig_h": self.source_ip,
            "id.orig_p": str(self.source_port),
            "id.resp_h": self.destination_ip,
            "id.resp_p": str(self.destination_port),
            "proto": self.proto,
            "service": self.service if self.service else "-",
            "duration": f"{self.duration:.6f}" if self.duration is not None else "-",
            "orig_bytes": str(self.orig_bytes),
            "resp_bytes": str(self.resp_bytes),
            "conn_state": self.conn_state,
            "local_orig": "T" if self.local_orig else "F",
            "local_resp": "T" if self.local_resp else "F",
            "missed_bytes": str(self.missed_bytes),
            "history": self.history if self.history else "-",
            "orig_pkts": str(self.orig_pkts),
            "orig_ip_bytes": str(self.orig_ip_bytes),
            "resp_pkts": str(self.resp_pkts),
            "resp_ip_bytes": str(self.resp_ip_bytes),
            "tunnel_parents": "(empty)",
            # Hỗ trợ cột mở rộng của Zeek 6/7/9 (ví dụ zeek-lts 9.0.2)
            "ip_proto": PROTO_NUMBERS.get(self.proto.lower(), "-"),
        }

    def to_tsv_line(self, fields: Sequence[str] | None = None) -> str:
        fmap = self._tsv_field_map()
        cols = fields if fields else ZEEK_TSV_FIELDS
        return "\t".join(fmap.get(col, "-") for col in cols)

    def to_json_dict(self) -> dict[str, Any]:
        doc: dict[str, Any] = {
            "ts": round(self.ts, 6),
            "uid": self.uid,
            "id.orig_h": self.source_ip,
            "id.orig_p": int(self.source_port),
            "id.resp_h": self.destination_ip,
            "id.resp_p": int(self.destination_port),
            "proto": self.proto,
        }
        if self.service:
            doc["service"] = self.service
        if self.duration is not None:
            doc["duration"] = round(self.duration, 6)
        doc["orig_bytes"] = int(self.orig_bytes)
        doc["resp_bytes"] = int(self.resp_bytes)
        doc["conn_state"] = self.conn_state
        doc["local_orig"] = bool(self.local_orig)
        doc["local_resp"] = bool(self.local_resp)
        doc["missed_bytes"] = int(self.missed_bytes)
        if self.history:
            doc["history"] = self.history
        doc["orig_pkts"] = int(self.orig_pkts)
        doc["orig_ip_bytes"] = int(self.orig_ip_bytes)
        doc["resp_pkts"] = int(self.resp_pkts)
        doc["resp_ip_bytes"] = int(self.resp_ip_bytes)
        return doc


def ts_iso(t: dt.datetime) -> str:
    """ISO-8601 UTC."""
    return t.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"


def is_local_ip(ip: str) -> bool:
    """True nếu là IP nội bộ RFC1918 (loại trừ 3 dải tài liệu RFC 5737)."""
    try:
        addr = ipaddress.ip_address(ip)
        for doc_net in (
            ipaddress.ip_network("192.0.2.0/24"),
            ipaddress.ip_network("198.51.100.0/24"),
            ipaddress.ip_network("203.0.113.0/24"),
        ):
            if addr in doc_net:
                return False
        return addr.is_private or addr.is_loopback or addr.is_link_local
    except ValueError:
        return False


def _new_uid(rng: random.Random | None = None) -> str:
    if rng is None:
        return "C" + "".join(secrets.choice(_UID_ALPHABET) for _ in range(17))
    return "C" + "".join(rng.choice(_UID_ALPHABET) for _ in range(17))


def _make_success(
    rng: random.Random,
    timestamp: dt.datetime,
    src_ip: str,
    dst_ip: str,
    dst_port: int,
    proto: str,
    service: str,
    scenario: str,
    is_attack: int,
    *,
    short_probe: bool = False,
) -> ConnEvent:
    if short_probe:
        orig_bytes = rng.randint(64, 180)
        resp_bytes = rng.randint(100, 320)
        orig_pkts = rng.randint(3, 5)
        resp_pkts = rng.randint(2, 4)
        duration = round(rng.uniform(0.008, 0.045), 6)
    elif proto == "udp":
        orig_bytes = rng.randint(48, 120)
        resp_bytes = rng.randint(64, 420)
        orig_pkts = rng.randint(1, 2)
        resp_pkts = orig_pkts
        duration = round(rng.uniform(0.004, 0.045), 6)
    else:
        orig_bytes = rng.randint(480, 4600)
        resp_bytes = rng.randint(2400, 42000)
        orig_pkts = rng.randint(6, 36)
        resp_pkts = max(4, orig_pkts + rng.randint(-1, 6))
        duration = round(rng.uniform(0.65, 5.5), 6)

    hdr = 28 if proto == "udp" else 52
    history = "Dd" if proto == "udp" else rng.choice(("ShADadFf", "ShADadfF"))
    return ConnEvent(
        timestamp=timestamp,
        uid=_new_uid(rng),
        source_ip=src_ip,
        source_port=rng.randint(32768, 60999),
        destination_ip=dst_ip,
        destination_port=dst_port,
        proto=proto,
        service=service,
        duration=duration,
        orig_bytes=orig_bytes,
        resp_bytes=resp_bytes,
        conn_state="SF",
        local_orig=is_local_ip(src_ip),
        local_resp=is_local_ip(dst_ip),
        missed_bytes=0,
        history=history,
        orig_pkts=orig_pkts,
        orig_ip_bytes=orig_bytes + orig_pkts * hdr,
        resp_pkts=resp_pkts,
        resp_ip_bytes=resp_bytes + resp_pkts * hdr,
        scenario=scenario,
        is_attack=is_attack,
    )


def _make_failed(
    rng: random.Random,
    timestamp: dt.datetime,
    src_ip: str,
    dst_ip: str,
    dst_port: int,
    proto: str,
    conn_state: str,
    scenario: str,
    is_attack: int,
) -> ConnEvent:
    syn_bytes = 28 + rng.randint(8, 24) if proto == "udp" else 60
    if proto == "udp":
        conn_state = "S0"
        history = "D"
        orig_pkts, resp_pkts = 1, 0
        orig_ip_bytes, resp_ip_bytes = syn_bytes, 0
        duration = None
    elif conn_state == "S0":
        history = "S"
        orig_pkts, resp_pkts = 1, 0
        orig_ip_bytes, resp_ip_bytes = syn_bytes, 0
        duration = None
    elif conn_state == "REJ":
        history = "Sr"
        orig_pkts, resp_pkts = 1, 1
        orig_ip_bytes, resp_ip_bytes = syn_bytes, 40
        duration = round(rng.uniform(0.0002, 0.0045), 6)
    elif conn_state == "RSTO":
        history = "ShR"
        orig_pkts, resp_pkts = 2, 1
        orig_ip_bytes, resp_ip_bytes = syn_bytes + 40, 44
        duration = round(rng.uniform(0.0004, 0.008), 6)
    else:
        conn_state = "RSTOS0"
        history = "SR"
        orig_pkts, resp_pkts = 2, 0
        orig_ip_bytes, resp_ip_bytes = syn_bytes + 40, 0
        duration = round(rng.uniform(0.0002, 0.003), 6)

    return ConnEvent(
        timestamp=timestamp,
        uid=_new_uid(rng),
        source_ip=src_ip,
        source_port=rng.randint(32768, 60999),
        destination_ip=dst_ip,
        destination_port=dst_port,
        proto=proto,
        service=None,
        duration=duration,
        orig_bytes=0,
        resp_bytes=0,
        conn_state=conn_state,
        local_orig=is_local_ip(src_ip),
        local_resp=is_local_ip(dst_ip),
        missed_bytes=0,
        history=history,
        orig_pkts=orig_pkts,
        orig_ip_bytes=orig_ip_bytes,
        resp_pkts=resp_pkts,
        resp_ip_bytes=resp_ip_bytes,
        scenario=scenario,
        is_attack=is_attack,
    )


def _benign_target(rng: random.Random, port: int) -> str:
    if port == 53:
        return DNS_SERVER_IP
    if port == 123:
        return NTP_SERVER_IP
    if port == 22:
        return SSH_BASTION_IP
    return rng.choice(EXTERNAL_WEB_IPS)


def generate_events(
    base_time: dt.datetime,
    seed: int = 42,
    scale: float = 1.0,
) -> list[ConnEvent]:
    """Sinh toàn bộ chuỗi kết nối Zeek conn.log (baseline 60 phút + 5 kịch bản T1046)."""
    rng = random.Random(seed)
    events: list[ConnEvent] = []

    def n_scaled(n: int, *, minimum: int = 5) -> int:
        return max(minimum, int(round(n * scale)))

    # ------------------------------------------------------------------
    # 0. BASELINE LÀNH TÍNH (60 phút: 08:00 -> 09:00)
    #    - 5 máy nội bộ tích cực (10.0.0.20..24): 6-10 kết nối SF/phút (vượt
    #      guardrail min_events>=5 để test FP thật của mô hình ML).
    #    - 35 máy nội bộ rải rác (10.0.0.25..59): 1-3 kết nối/phút + thỉnh thoảng
    #      1 kết nối REJ/S0 bình thường.
    #    - Baseline lịch sử cho IP_VOLUME_SPIKE (08:00..08:39) và IP_BASELINE_DEV
    #      (08:00..08:49) để các đặc trưng `conn_count_zscore` & `new_dst_port_ratio`
    #      tính đúng theo lịch sử thực của từng IP.
    # ------------------------------------------------------------------
    benign_services = (
        (53, "udp", "dns"),
        (80, "tcp", "http"),
        (443, "tcp", "ssl"),
        (123, "udp", "ntp"),
        (22, "tcp", "ssh"),
    )
    benign_weights = (18, 25, 45, 4, 8)

    for minute in range(60):
        win_base = base_time + dt.timedelta(minutes=minute)

        # 0a. Các máy lành tính hoạt động thường xuyên (6-10 kết nối/phút)
        for host_idx, ip in enumerate(ACTIVE_BENIGN_IPS):
            # Phút 0 chạm sẵn bộ cổng nền chuẩn để new_dst_port_ratio các phút sau ổn định
            if minute == 0:
                chosen_svcs = list(benign_services) + rng.choices(
                    benign_services, weights=benign_weights, k=3
                )
            else:
                n_conn = rng.randint(6, 10)
                chosen_svcs = rng.choices(benign_services, weights=benign_weights, k=n_conn)
            for idx, (port, proto, svc) in enumerate(chosen_svcs):
                sec = (idx * 5.2 + host_idx * 0.4 + rng.uniform(0.0, 0.8)) % 56.0
                t = win_base + dt.timedelta(seconds=sec)
                dst = _benign_target(rng, port)
                events.append(_make_success(rng, t, ip, dst, port, proto, svc, "benign", 0))

        # 0b. Các máy lành tính rải rác (10.0.0.25..59) + vài lỗi kết nối lẻ tẻ
        sparse_ips = rng.sample(BENIGN_IPS[5:], k=8)
        for ip in sparse_ips:
            n_conn = rng.randint(1, 3)
            for idx in range(n_conn):
                sec = rng.uniform(1.0, 56.0)
                t = win_base + dt.timedelta(seconds=sec)
                port, proto, svc = rng.choices(benign_services, weights=benign_weights, k=1)[0]
                dst = _benign_target(rng, port)
                # 6% kết nối lỗi bình thường (timeout/port tạm đóng) để kiểm thử FP
                if idx == 0 and rng.random() < 0.06:
                    events.append(
                        _make_failed(rng, t, ip, dst, port, proto, "REJ", "benign", 0)
                    )
                else:
                    events.append(
                        _make_success(rng, t, ip, dst, port, proto, svc, "benign", 0)
                    )

        # 0c. Baseline lịch sử cho IP_VOLUME_SPIKE (phút 0..39: 2-4 kết nối SF/phút)
        if minute < 40:
            n_base = rng.randint(2, 4)
            for idx in range(n_base):
                t = win_base + dt.timedelta(seconds=idx * 12.0 + rng.uniform(0.5, 4.0))
                port, proto, svc = rng.choice(BASELINE_DEV_NORMAL_SERVICES)
                dst = _benign_target(rng, port)
                events.append(
                    _make_success(rng, t, IP_VOLUME_SPIKE, dst, port, proto, svc, "benign", 0)
                )

        # 0d. Baseline lịch sử cho IP_BASELINE_DEV (phút 0..49: CHỈ dùng {53, 80, 443})
        if minute < 50:
            svcs_this_min = (
                list(BASELINE_DEV_NORMAL_SERVICES)
                if minute == 0
                else [rng.choice(BASELINE_DEV_NORMAL_SERVICES) for _ in range(rng.randint(2, 4))]
            )
            for idx, (port, proto, svc) in enumerate(svcs_this_min):
                t = win_base + dt.timedelta(seconds=idx * 12.0 + rng.uniform(0.5, 4.0))
                dst = _benign_target(rng, port)
                events.append(
                    _make_success(rng, t, IP_BASELINE_DEV, dst, port, proto, svc, "benign", 0)
                )

    # ------------------------------------------------------------------
    # 1. MỘT IP KẾT NỐI ĐẾN NHIỀU PORT KHÁC NHAU (08:10:00 -> 08:10:48)
    #    Vertical Port Scan: 203.0.113.50 quét 64 cổng khác nhau trên 10.0.0.10
    # ------------------------------------------------------------------
    t1_start = base_time + dt.timedelta(minutes=10)
    port_count = n_scaled(64, minimum=25)
    ports_1 = list(VERTICAL_SCAN_PORTS[: min(port_count, len(VERTICAL_SCAN_PORTS))])
    extra_p = 10000
    while len(ports_1) < port_count:
        if extra_p not in ports_1:
            ports_1.append(extra_p)
        extra_p += 1
    rng.shuffle(ports_1)

    open_ports_1 = {22, 80, 443}
    step1 = 46.0 / max(len(ports_1), 1)
    for idx, port in enumerate(ports_1):
        t = t1_start + dt.timedelta(seconds=idx * step1 + rng.uniform(0.0, step1 * 0.25))
        proto = "udp" if port in UDP_PORTS else "tcp"
        if port in open_ports_1 and proto == "tcp":
            events.append(
                _make_success(
                    rng, t, IP_VERTICAL_SCANNER, VERTICAL_TARGET_IP,
                    port, "tcp", PORT_SERVICE_NAMES.get(port, "http"),
                    "many_ports_single_ip", 1, short_probe=True,
                )
            )
        else:
            state = rng.choices(("S0", "REJ", "RSTO"), weights=(60, 30, 10), k=1)[0]
            events.append(
                _make_failed(
                    rng, t, IP_VERTICAL_SCANNER, VERTICAL_TARGET_IP,
                    port, proto, state, "many_ports_single_ip", 1,
                )
            )

    # ------------------------------------------------------------------
    # 2. MỘT IP KẾT NỐI ĐẾN NHIỀU HOST TRONG THỜI GIAN NGẮN (08:20:00 -> 08:20:45)
    #    Horizontal Host Sweep: 198.51.100.42 quét 28 host nội bộ x 4 cổng
    # ------------------------------------------------------------------
    t2_start = base_time + dt.timedelta(minutes=20)
    host_count = min(220, n_scaled(28, minimum=18))
    hosts_2 = [f"10.0.0.{o}" for o in range(10, 10 + host_count)]
    pairs_2 = [(host, port, proto, svc) for port, proto, svc in HORIZONTAL_PORTS for host in hosts_2]
    step2 = 44.0 / max(len(pairs_2), 1)
    for idx, (host, port, proto, svc) in enumerate(pairs_2):
        t = t2_start + dt.timedelta(seconds=idx * step2 + rng.uniform(0.0, step2 * 0.25))
        if idx % 15 == 0:
            events.append(
                _make_success(
                    rng, t, IP_HORIZONTAL_SCANNER, host, port, proto, svc,
                    "many_hosts_short_time", 1, short_probe=True,
                )
            )
        else:
            state = rng.choices(("S0", "REJ", "RSTO"), weights=(55, 35, 10), k=1)[0]
            events.append(
                _make_failed(
                    rng, t, IP_HORIZONTAL_SCANNER, host, port, proto, state,
                    "many_hosts_short_time", 1,
                )
            )

    # ------------------------------------------------------------------
    # 3. NHIỀU KẾT NỐI CÓ TRẠNG THÁI THẤT BẠI (08:30:00 -> 08:30:45)
    #    Failed Connections Burst: 198.51.100.77 gửi 90 kết nối thất bại liên tiếp
    #    phủ đủ trạng thái lỗi Zeek (S0, REJ, RSTO, RSTOS0), tỷ lệ lỗi >= 95%
    # ------------------------------------------------------------------
    t3_start = base_time + dt.timedelta(minutes=30)
    count3 = n_scaled(90, minimum=30)
    targets_3 = [f"10.0.0.{o}" for o in (10, 11, 12, 13, 14, 15)]
    ports_3 = list(VERTICAL_SCAN_PORTS[:30])
    forced_states = ("S0", "REJ", "RSTO", "RSTOS0")
    step3 = 44.0 / max(count3, 1)
    for idx in range(count3):
        t = t3_start + dt.timedelta(seconds=idx * step3 + rng.uniform(0.0, step3 * 0.2))
        port = ports_3[idx % len(ports_3)]
        dst = targets_3[idx % len(targets_3)]
        proto = "udp" if port in UDP_PORTS else "tcp"
        if idx in (17, 63) and proto == "tcp":
            events.append(
                _make_success(
                    rng, t, IP_FAILED_BURST, dst, port, "tcp",
                    PORT_SERVICE_NAMES.get(port, "http"),
                    "failed_connections_burst", 1, short_probe=True,
                )
            )
        else:
            # Bảo đảm đủ cả 4 trạng thái lỗi (S0, REJ, RSTO, RSTOS0) trên TCP
            if proto == "tcp" and idx < 8:
                state = forced_states[idx % len(forced_states)]
            else:
                state = rng.choices(forced_states, weights=(45, 30, 15, 10), k=1)[0]
            events.append(
                _make_failed(
                    rng, t, IP_FAILED_BURST, dst, port, proto, state,
                    "failed_connections_burst", 1,
                )
            )

    # ------------------------------------------------------------------
    # 4. SỐ LƯỢNG KẾT NỐI TĂNG ĐỘT BIẾN (08:42:00 -> 08:42:48)
    #    Volume Spike: 192.0.2.101 sau 40 phút nền 2-4 conn/phút đột ngột bùng
    #    nổ 180 kết nối trong 1 phút (conn_count_zscore >> 8)
    # ------------------------------------------------------------------
    t4_start = base_time + dt.timedelta(minutes=42)
    count4 = n_scaled(180, minimum=60)
    targets_4 = [f"10.0.0.{o}" for o in range(10, 22)]  # 12 host đích
    ports_4 = list(VERTICAL_SCAN_PORTS[:40])
    step4 = 46.0 / max(count4, 1)
    for idx in range(count4):
        t = t4_start + dt.timedelta(seconds=idx * step4 + rng.uniform(0.0, step4 * 0.2))
        port = ports_4[idx % len(ports_4)]
        dst = targets_4[idx % len(targets_4)]
        proto = "udp" if port in UDP_PORTS else "tcp"
        if idx % 16 == 0 and proto == "tcp":
            events.append(
                _make_success(
                    rng, t, IP_VOLUME_SPIKE, dst, port, "tcp",
                    PORT_SERVICE_NAMES.get(port, "http"),
                    "connection_volume_spike", 1, short_probe=True,
                )
            )
        else:
            state = rng.choices(("S0", "REJ", "RSTO"), weights=(55, 35, 10), k=1)[0]
            events.append(
                _make_failed(
                    rng, t, IP_VOLUME_SPIKE, dst, port, proto, state,
                    "connection_volume_spike", 1,
                )
            )

    # ------------------------------------------------------------------
    # 5. HÀNH VI TRUY CẬP DỊCH VỤ KHÁC BIỆT ĐÁNG KỂ SO VỚI BASELINE (08:52:00 -> 08:52:48)
    #    Baseline Deviation: 203.0.113.99 suốt 50 phút nền chỉ dùng {53, 80, 443}
    #    (dns, http, ssl), đột ngột thăm dò 26 cổng dịch vụ lạ hoàn toàn tách biệt
    #    (ftp, ssh, telnet, smb, rdp, mysql, postgresql, redis, docker, k8s-api...)
    #    -> new_dst_port_ratio = 1.00, 100% dịch vụ mới, tỷ lệ lỗi ~96%
    # ------------------------------------------------------------------
    t5_start = base_time + dt.timedelta(minutes=52)
    reps_5 = max(2, int(round(3 * scale)))
    targets_5 = [f"10.0.0.{o}" for o in (10, 11, 12, 13, 14, 15)]
    probes_5 = [
        (port, proto, svc, rep)
        for port, proto, svc in ANOMALOUS_SERVICES
        for rep in range(reps_5)
    ]
    step5 = 46.0 / max(len(probes_5), 1)
    for idx, (port, proto, svc, rep) in enumerate(probes_5):
        t = t5_start + dt.timedelta(seconds=idx * step5 + rng.uniform(0.0, step5 * 0.2))
        dst = targets_5[idx % len(targets_5)]
        # 3 lần chạm dịch vụ lạ phản hồi ngắn (ssh, smb, redis) để có cả dịch vụ mới ngoài baseline
        if rep == 0 and port in (22, 445, 6379):
            events.append(
                _make_success(
                    rng, t, IP_BASELINE_DEV, dst, port, proto, svc,
                    "baseline_service_deviation", 1, short_probe=True,
                )
            )
        else:
            state = rng.choices(("S0", "REJ", "RSTO"), weights=(55, 35, 10), k=1)[0]
            events.append(
                _make_failed(
                    rng, t, IP_BASELINE_DEV, dst, port, proto, state,
                    "baseline_service_deviation", 1,
                )
            )

    events.sort(key=lambda e: e.timestamp)
    return events


# ══════════════════════════════════════════════════════════════════════════
# BỘ ĐỊNH DẠNG LOG ZEEK CONN.LOG (TSV & JSONL) + APPEND AN TOÀN CHO COLLECTOR
# ══════════════════════════════════════════════════════════════════════════

def build_tsv_header(opened_at: dt.datetime | None = None) -> list[str]:
    when = (opened_at or dt.datetime.now(UTC)).astimezone(UTC)
    return [
        "#separator \\x09",
        "#set_separator\t,",
        "#empty_field\t(empty)",
        "#unset_field\t-",
        "#path\tconn",
        f"#open\t{when.strftime('%Y-%m-%d-%H-%M-%S')}",
        "#fields\t" + "\t".join(ZEEK_TSV_FIELDS),
        "#types\t" + "\t".join(ZEEK_TSV_TYPES),
    ]


def render_zeek_tsv(
    events: Sequence[ConnEvent],
    *,
    opened_at: dt.datetime | None = None,
    fields: Sequence[str] | None = None,
    include_header: bool = True,
) -> list[str]:
    """Xuất log Zeek conn.log TSV tương thích mappings/sources/zeek_conn.yaml & collector/zeek.py."""
    lines: list[str] = []
    if include_header:
        anchor = opened_at or (events[0].timestamp if events else dt.datetime.now(UTC))
        lines.extend(build_tsv_header(anchor))
    for e in events:
        lines.append(e.to_tsv_line(fields))
    return lines


def render_zeek_jsonl(events: Sequence[ConnEvent]) -> list[str]:
    """Xuất log Zeek conn.log JSONL tương thích mappings/templates/zeek_json.yaml."""
    return [json.dumps(e.to_json_dict(), separators=(",", ":"), ensure_ascii=False) for e in events]


def read_existing_tsv_fields(path: pathlib.Path) -> list[str] | None:
    """Đọc dòng `#fields` của file Zeek conn.log hiện có (hỗ trợ cả Zeek 9.x có ip_proto)."""
    if not path.exists() or path.stat().st_size == 0:
        return None
    try:
        with path.open("r", encoding="utf-8", errors="replace") as fh:
            for _ in range(40):
                line = fh.readline()
                if not line:
                    break
                if line.startswith("#fields"):
                    parts = [v.strip() for v in line.rstrip("\r\n").split("\t")[1:] if v.strip()]
                    if len(parts) < 2:
                        parts = line.strip().split()[1:]
                    return parts or None
                if not line.startswith("#"):
                    break
    except OSError:
        return None
    return None


def append_to_zeek_log(
    target_path: pathlib.Path,
    events: Sequence[ConnEvent],
    *,
    shift_to_now: bool = True,
) -> tuple[int, list[str]]:
    """Nối các dòng Zeek TSV vào file conn.log của máy Linux chạy `aes-collector-zeek`.

    Tự động đọc `#fields` sẵn có (kể cả Zeek 9.x có thêm cột `ip_proto`) để căn
    chỉnh 100% số cột, và làm mới UID để tránh bị khử trùng khi chạy lặp lại.
    """
    target_path.parent.mkdir(parents=True, exist_ok=True)
    existing_fields = read_existing_tsv_fields(target_path)
    need_header = not target_path.exists() or target_path.stat().st_size == 0

    delta = dt.timedelta(0)
    if shift_to_now and events:
        latest = max(e.timestamp for e in events)
        now_utc = dt.datetime.now(UTC) - dt.timedelta(seconds=5)
        delta = now_utc - latest

    cols = existing_fields or list(ZEEK_TSV_FIELDS)
    written = 0
    with target_path.open("a", encoding="utf-8", newline="\n") as fh:
        if need_header:
            for hdr in build_tsv_header():
                fh.write(hdr + "\n")
        for e in events:
            shifted = ConnEvent(
                timestamp=e.timestamp + delta,
                uid=_new_uid(None),
                source_ip=e.source_ip,
                source_port=e.source_port,
                destination_ip=e.destination_ip,
                destination_port=e.destination_port,
                proto=e.proto,
                service=e.service,
                duration=e.duration,
                orig_bytes=e.orig_bytes,
                resp_bytes=e.resp_bytes,
                conn_state=e.conn_state,
                local_orig=e.local_orig,
                local_resp=e.local_resp,
                missed_bytes=e.missed_bytes,
                history=e.history,
                orig_pkts=e.orig_pkts,
                orig_ip_bytes=e.orig_ip_bytes,
                resp_pkts=e.resp_pkts,
                resp_ip_bytes=e.resp_ip_bytes,
                scenario=e.scenario,
                is_attack=e.is_attack,
            )
            fh.write(shifted.to_tsv_line(cols) + "\n")
            written += 1
        fh.flush()
    return written, cols


# ══════════════════════════════════════════════════════════════════════════
# TRÍCH XUẤT 15 ĐẶC TRƯNG CỬA SỔ 60 GIÂY (KHỚP app/ml/features/t1046.py)
# ══════════════════════════════════════════════════════════════════════════

def _shannon_entropy(values: Sequence[Any]) -> float:
    n = len(values)
    if n <= 1:
        return 0.0
    counts: dict[Any, int] = defaultdict(int)
    for v in values:
        counts[v] += 1
    ent = -sum((c / n) * math.log2(c / n) for c in counts.values())
    return ent if math.isfinite(ent) and ent > 0.0 else 0.0


def extract_ml_features(events: Sequence[ConnEvent]) -> list[dict[str, Any]]:
    """Tổng hợp đúng 15 đặc trưng cửa sổ 60s khớp `app/ml/features/t1046.py` + nhãn ground-truth."""
    buckets: dict[tuple[str, dt.datetime], list[ConnEvent]] = defaultdict(list)
    for e in events:
        epoch = int(e.ts)
        win_start = dt.datetime.fromtimestamp(epoch - (epoch % WINDOW_SECONDS), tz=UTC)
        buckets[(e.source_ip, win_start)].append(e)

    seen_ports: dict[str, set[int]] = {}
    seen_services: dict[str, set[str]] = {}
    past_counts: dict[str, list[float]] = {}

    rows: list[dict[str, Any]] = []
    for (src_ip, win_start), evs in sorted(buckets.items(), key=lambda x: (x[0][0], x[0][1])):
        n = len(evs)
        dst_ips = [e.destination_ip for e in evs]
        dst_ports = [e.destination_port for e in evs]
        services = [(e.service or "unknown").lower() for e in evs]
        named_services = {e.service.lower() for e in evs if e.service}

        failed = sum(1 for e in evs if e.conn_state in FAILED_CONN_STATES)
        durations = [float(e.duration) if e.duration is not None else 0.0 for e in evs]
        total_orig = float(sum(e.orig_ip_bytes for e in evs))
        total_resp = float(sum(e.resp_ip_bytes for e in evs))
        unique_pairs = len(set(zip(dst_ips, dst_ports)))

        cur_ports = set(dst_ports)
        prev_ports = seen_ports.get(src_ip)
        if prev_ports is None:
            new_port_ratio = 0.0
            seen_ports[src_ip] = set(cur_ports)
        else:
            new_port_ratio = len(cur_ports - prev_ports) / max(len(cur_ports), 1)
            prev_ports.update(cur_ports)

        prev_svcs = seen_services.get(src_ip)
        if prev_svcs is None:
            new_service_count = 0
            seen_services[src_ip] = set(named_services)
        else:
            new_service_count = len(named_services - prev_svcs)
            prev_svcs.update(named_services)

        past = past_counts.get(src_ip)
        if not past:
            zscore = 0.0
            past_counts[src_ip] = [float(n)]
        else:
            if len(past) >= 2:
                std = statistics.pstdev(past)
                zscore = (n - statistics.mean(past)) / std if std > 0 else 0.0
            else:
                zscore = 0.0
            past.append(float(n))

        attack_scenarios = sorted({e.scenario for e in evs if e.is_attack == 1})
        label = 1 if attack_scenarios else 0
        scenario = "|".join(attack_scenarios) if attack_scenarios else "benign"

        rows.append({
            "source_system": "zeek_conn",
            "window_start": win_start.strftime("%Y-%m-%dT%H:%M:00Z"),
            "source_ip": src_ip,
            "conn_count": float(n),
            "unique_dst_ip_count": float(len(set(dst_ips))),
            "unique_dst_port_count": float(len(cur_ports)),
            "unique_service_count": float(len(set(services))),
            "failed_conn_count": float(failed),
            "failed_conn_ratio": round(failed / max(n, 1), 6),
            "conn_rate": round(n / float(WINDOW_SECONDS), 6),
            "avg_conn_duration": round(sum(durations) / max(n, 1), 6),
            "total_orig_bytes": total_orig,
            "total_resp_bytes": total_resp,
            "unique_dst_ip_port_count": float(unique_pairs),
            "dst_port_entropy": round(_shannon_entropy(dst_ports), 6),
            "dst_ip_entropy": round(_shannon_entropy(dst_ips), 6),
            "new_dst_port_ratio": round(new_port_ratio, 6),
            "conn_count_zscore": round(zscore, 6),
            "distinct_new_services": new_service_count,
            "label": label,
            "scenario": scenario,
        })

    return rows


# ══════════════════════════════════════════════════════════════════════════
# KIỂM THỬ ÁNH XẠ YAML CỦA AI_EVENT_SEARCH & ĐÁNH GIÁ 5 DẤU HIỆU HÀNH VI
# ══════════════════════════════════════════════════════════════════════════

def verify_with_project_mappings(out_dir: pathlib.Path) -> bool:
    """Chạy thử log Zeek vừa sinh qua đúng mapping engine & ZeekConnSource của AI_Event_Search."""
    if str(REPO_ROOT) not in sys.path:
        sys.path.insert(0, str(REPO_ROOT))
    import tempfile

    from app.data import pipeline, quality
    from app.data.mapping import engine, spec
    from collector import zeek as collector_zeek
    from collector.common import Backfill, Config

    all_ok = True
    print("\n=== KIỂM THỬ ÁNH XẠ YAML (AI_Event_Search Mapping Engine) ===")

    # 1. Native Zeek TSV qua đúng collector/zeek.py (ZeekConnSource) + mappings/sources/zeek_conn.yaml
    tsv_path = out_dir / "zeek_conn.log"
    tsv_rule = spec.load(REPO_ROOT / "mappings" / "sources" / "zeek_conn.yaml")
    with tempfile.TemporaryDirectory() as tmp_dir:
        cfg = Config(
            url="http://localhost:8000",
            token="verify",
            source="zeek_conn",
            state_dir=pathlib.Path(tmp_dir),
            zeek_log_file=tsv_path,
            backfill=Backfill(None),
        )
        src = collector_zeek.ZeekConnSource()
        state: dict[str, Any] = {"backfill": {"done": True}}
        tsv_rows: list[dict[str, Any]] = []
        tsv_unparsed: list[str] = []
        while True:
            chunk = src.read(state, cfg, limit=1000)
            if chunk.items:
                rows, unparsed, _ = pipeline.map_rows(tsv_rule, chunk.items, "acme")
                tsv_rows.extend(rows)
                tsv_unparsed.extend(unparsed)
                state.update(chunk.marks[-1])
            state.update(chunk.tail)
            if not chunk.more:
                break

    total_tsv = len(tsv_rows) + len(tsv_unparsed)
    tsv_rate = (len(tsv_rows) / total_tsv) if total_tsv else 0.0
    tsv_q = quality.run_checks(tsv_rule, tsv_rows, tsv_rate)
    tsv_blocking = [q for q in tsv_q if q.is_blocking]
    tsv_ok = (not tsv_blocking) and len(tsv_unparsed) == 0 and len(tsv_rows) > 0
    if not tsv_ok:
        all_ok = False
    print(
        f"  [{'PASS' if tsv_ok else 'FAIL'}] {'zeek_conn.yaml':20s} | file={tsv_path.name:20s} | "
        f"rows={len(tsv_rows):4d} | unparsed={len(tsv_unparsed)} | "
        f"parse_rate={tsv_rate * 100:5.1f}% | blocking_errors={len(tsv_blocking)}"
    )
    for b in tsv_blocking:
        print(f"         -> BLOCKING: {b}")

    # 2. Zeek JSONL qua mappings/templates/zeek_json.yaml
    jsonl_path = out_dir / "zeek_conn.jsonl"
    jsonl_rule = spec.load(REPO_ROOT / "mappings" / "templates" / "zeek_json.yaml")
    jsonl_lines = [ln for ln in jsonl_path.read_text(encoding="utf-8").splitlines() if ln.strip()]
    records = [json.loads(ln) for ln in jsonl_lines]
    j_rows, j_unparsed, j_st = engine.run_records(jsonl_rule, records)
    j_q = quality.run_checks(jsonl_rule, j_rows, j_st.parse_rate)
    j_blocking = [q for q in j_q if q.is_blocking]
    j_ok = (not j_blocking) and len(j_unparsed) == 0 and len(j_rows) > 0
    if not j_ok:
        all_ok = False
    print(
        f"  [{'PASS' if j_ok else 'FAIL'}] {'zeek_json.yaml':20s} | file={jsonl_path.name:20s} | "
        f"rows={len(j_rows):4d} | unparsed={len(j_unparsed)} | "
        f"parse_rate={j_st.parse_rate * 100:5.1f}% | blocking_errors={len(j_blocking)}"
    )
    for b in j_blocking:
        print(f"         -> BLOCKING: {b}")

    return all_ok


def evaluate_rule_baseline(feature_rows: Sequence[dict[str, Any]]) -> dict[str, Any]:
    """Đánh giá nhanh bằng bộ ngưỡng 5 đặc trưng hành vi T1046 để kiểm tra tính tách biệt dữ liệu."""
    tp = fp = tn = fn = 0
    scenario_hits: dict[str, list[int]] = defaultdict(lambda: [0, 0])  # [detected, total]

    for r in feature_rows:
        # 5 dấu hiệu hành vi T1046
        sig1_many_ports = r["unique_dst_port_count"] >= 20
        sig2_many_hosts = r["unique_dst_ip_count"] >= 15
        sig3_failed_burst = r["failed_conn_count"] >= 20 and r["failed_conn_ratio"] >= 0.80
        sig4_volume_spike = r["conn_count_zscore"] >= 8.0 and r["conn_count"] >= 30
        sig5_baseline_dev = (
            r["new_dst_port_ratio"] >= 0.80
            and r["unique_dst_port_count"] >= 10
            and r["conn_count"] >= 15
        )

        pred = 1 if (
            sig1_many_ports
            or sig2_many_hosts
            or sig3_failed_burst
            or sig4_volume_spike
            or sig5_baseline_dev
        ) else 0
        y = int(r["label"])

        if pred == 1 and y == 1:
            tp += 1
        elif pred == 1 and y == 0:
            fp += 1
        elif pred == 0 and y == 0:
            tn += 1
        else:
            fn += 1

        for sc in str(r["scenario"]).split("|"):
            scenario_hits[sc][1] += 1
            if pred == 1:
                scenario_hits[sc][0] += 1

    precision = tp / (tp + fp) if (tp + fp) else 0.0
    recall = tp / (tp + fn) if (tp + fn) else 0.0
    f1 = 2 * precision * recall / (precision + recall) if (precision + recall) else 0.0

    print("\n=== KIỂM TRA 5 ĐẶC TRƯNG HÀNH VI T1046 (Baseline Sanity Check) ===")
    print(f"  TP={tp}  FP={fp}  TN={tn}  FN={fn}")
    print(f"  Precision={precision:.4f}  Recall={recall:.4f}  F1={f1:.4f}")
    print("  Chi tiết theo từng kịch bản:")
    for sc, (det, tot) in sorted(scenario_hits.items()):
        rate = (det / tot * 100) if tot else 0.0
        print(f"    - {sc:28s}: {det:3d}/{tot:3d} ({rate:5.1f}% flagged)")

    return {
        "tp": tp, "fp": fp, "tn": tn, "fn": fn,
        "precision": precision, "recall": recall, "f1": f1,
        "scenario_hits": {k: tuple(v) for k, v in scenario_hits.items()},
    }


def main(argv: Sequence[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass

    parser = argparse.ArgumentParser(
        description=(
            "Sinh dữ liệu Zeek conn.log mô phỏng MITRE ATT&CK T1046 (Network Service Discovery) "
            "để kiểm thử ánh xạ YAML và mô hình ML."
        )
    )
    parser.add_argument(
        "--out-dir",
        type=pathlib.Path,
        default=DEFAULT_OUT_DIR,
        help=f"Thư mục lưu file đầu ra (mặc định: {DEFAULT_OUT_DIR})",
    )
    parser.add_argument("--seed", type=int, default=42, help="Random seed để tái lập kết quả")
    parser.add_argument("--scale", type=float, default=1.0, help="Hệ số nhân số lượng kết nối tấn công")
    parser.add_argument(
        "--verify-mappings",
        action="store_true",
        help="Kiểm thử các file Zeek conn.log qua mapping engine & ZeekConnSource của AI_Event_Search",
    )
    parser.add_argument(
        "--append-to",
        type=pathlib.Path,
        default=None,
        help=(
            "Tuỳ chọn E2E (Linux): nối thẳng dữ liệu Zeek TSV (dịch mốc thời gian về hiện tại UTC, "
            "tự khớp cột #fields kể cả Zeek 9.x) vào file conn.log mà aes-collector-zeek đang theo dõi."
        ),
    )
    args = parser.parse_args(argv)
    if args.scale <= 0:
        parser.error("--scale phải > 0")

    base_time = dt.datetime(2026, 3, 7, 8, 0, 0, tzinfo=UTC)
    events = generate_events(base_time=base_time, seed=args.seed, scale=args.scale)

    out_dir: pathlib.Path = args.out_dir
    out_dir.mkdir(parents=True, exist_ok=True)

    tsv_lines = render_zeek_tsv(events, opened_at=base_time)
    jsonl_lines = render_zeek_jsonl(events)
    outputs = [
        (out_dir / "zeek_conn.log", tsv_lines),
        (out_dir / "zeek_conn.jsonl", jsonl_lines),
    ]

    print(f"=== SINH DỮ LIỆU MÔ PHỎNG T1046 ZEEK CONN.LOG ({len(events)} kết nối) ===")
    for path, lines in outputs:
        path.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
        print(f"  [v] {path} ({len(lines)} dòng)")

    # Xuất ground truth từng kết nối
    gt_path = out_dir / "t1046_ground_truth.jsonl"
    with gt_path.open("w", encoding="utf-8", newline="\n") as f:
        for e in events:
            f.write(json.dumps({
                "timestamp": ts_iso(e.timestamp),
                "uid": e.uid,
                "source_ip": e.source_ip,
                "source_port": e.source_port,
                "destination_ip": e.destination_ip,
                "destination_port": e.destination_port,
                "proto": e.proto,
                "service": e.service or "",
                "conn_state": e.conn_state,
                "scenario": e.scenario,
                "label": e.is_attack,
            }, ensure_ascii=False) + "\n")
    print(f"  [v] {gt_path} ({len(events)} dòng)")

    # Xuất bảng 15 đặc trưng cửa sổ 60s cho ML
    feature_rows = extract_ml_features(events)
    feat_path = out_dir / "t1046_features_60s.csv"
    if feature_rows:
        with feat_path.open("w", encoding="utf-8", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=list(feature_rows[0].keys()), lineterminator="\n")
            writer.writeheader()
            writer.writerows(feature_rows)
    print(f"  [v] {feat_path} ({len(feature_rows)} cửa sổ 60s)")

    evaluate_rule_baseline(feature_rows)

    if args.verify_mappings:
        ok = verify_with_project_mappings(out_dir)
        if not ok:
            return 1

    if args.append_to is not None:
        written, cols = append_to_zeek_log(args.append_to, events, shift_to_now=True)
        print(
            f"\n[E2E] Đã nối {written} dòng Zeek TSV ({len(cols)} cột khớp #fields) "
            f"vào {args.append_to} (mốc thời gian hiện tại UTC)."
        )

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
