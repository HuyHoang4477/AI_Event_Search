"""Hàng rào cho đường "nối tới CSDL có sẵn" — chống SSRF.

## Lỗ hổng đã đo được

Backend nối tới BẤT KỲ địa chỉ nào người dùng gõ vào ô chuỗi kết nối, kể cả
máy chủ nội bộ của chính hệ thống. Thử thật:

    clickhouse://soc_admin:soc_pass@clickhouse:8123/soc
      -> SELECT count(), uniqExact(tenant_id) FROM soc.soc_unified_events
      -> 2386 sự kiện của CẢ 2 khách hàng

Một chuyên viên của khách A biết mật khẩu mặc định là đọc được log của khách
B — vượt qua toàn bộ các lớp cách ly khách hàng (row policy, tài khoản AI riêng,
lọc tenant ở tầng ứng dụng), vì truy vấn đi thẳng bằng tài khoản quản trị.

## Ba lớp chặn

1. Tên máy nằm trong danh sách dịch vụ nội bộ (`clickhouse`, `postgres`,
   `localhost`...) -> chặn, kể cả khi không phân giải được.
2. Phân giải tên -> mọi IP. Chặn nếu IP là loopback / link-local (gồm
   169.254.169.254 metadata đám mây) / multicast / dự trữ / không xác định,
   hoặc trùng IP của một dịch vụ nội bộ. IP mạng riêng chỉ cho qua khi nằm
   trong `INGEST_DB_ALLOWED_NETWORKS`.
3. GHIM IP đã kiểm: kết nối đi tới đúng IP vừa duyệt, không phân giải lại —
   chặn DNS rebinding (tên trả IP công khai lúc kiểm, IP nội bộ lúc nối).
"""

from __future__ import annotations

import ipaddress
import socket
from dataclasses import dataclass
from functools import lru_cache
from urllib.parse import unquote, urlsplit

from app.config import Settings, settings as default_settings

# Tên dịch vụ trong docker-compose và các tên trỏ về chính máy chủ.
INTERNAL_NAMES = {
    "localhost", "localhost.localdomain", "ip6-localhost", "ip6-loopback",
    "clickhouse", "postgres", "backend", "frontend", "cloudbeaver",
    "host.docker.internal", "gateway.docker.internal", "metadata",
    "metadata.google.internal",
}


class BlockedTarget(ValueError):
    """Đích kết nối không được phép. Thông điệp hiển thị thẳng cho người dùng."""


@dataclass(frozen=True)
class Target:
    host: str          # tên máy người dùng gõ (giữ cho TLS/SNI)
    ip: str            # IP đã kiểm — kết nối PHẢI đi tới đây
    port: int | None


def _resolve(host: str) -> list[str]:
    try:
        infos = socket.getaddrinfo(host, None, proto=socket.IPPROTO_TCP)
    except socket.gaierror:
        raise BlockedTarget(f"Không phân giải được tên máy '{host}'.") from None
    return sorted({i[4][0] for i in infos})


@lru_cache(maxsize=1)
def _internal_ips_cached(key: tuple) -> frozenset[str]:
    out: set[str] = set()
    for h in key:
        try:
            out |= {i[4][0] for i in socket.getaddrinfo(h, None)}
        except OSError:
            continue
    return frozenset(out)


def _internal_ips(cfg: Settings) -> frozenset[str]:
    """IP của các dịch vụ nội bộ — gồm cả host trong cấu hình hiện tại."""
    return _internal_ips_cached(tuple(sorted(
        INTERNAL_NAMES | {cfg.clickhouse_host, cfg.postgres_host})))


def _allowed_networks(cfg: Settings) -> list[ipaddress._BaseNetwork]:
    nets = []
    for part in (cfg.ingest_db_allowed_networks or "").split(","):
        part = part.strip()
        if part:
            nets.append(ipaddress.ip_network(part, strict=False))
    return nets


def check_host(host: str, port: int | None = None,
               cfg: Settings | None = None) -> Target:
    """Kiểm một tên máy/IP. Trả về đích đã ghim IP, hoặc ném BlockedTarget."""
    cfg = cfg or default_settings
    h = (host or "").strip().strip("[]").lower().rstrip(".")
    if not h:
        raise BlockedTarget("Chuỗi kết nối thiếu tên máy chủ.")
    if h.startswith("/") or "," in h:
        raise BlockedTarget("Chỉ nhận MỘT máy chủ qua TCP (không nhận socket "
                            "cục bộ hay danh sách nhiều máy).")
    if h in INTERNAL_NAMES or h.endswith(".localhost"):
        raise BlockedTarget(f"'{host}' là máy chủ nội bộ của hệ thống, không "
                            f"được phép nối tới.")

    ips = _resolve(h)
    internal = _internal_ips(cfg)
    allowed = _allowed_networks(cfg)
    for raw in ips:
        ip = ipaddress.ip_address(raw.split("%")[0])
        if getattr(ip, "ipv4_mapped", None):
            ip = ip.ipv4_mapped
        if str(ip) in internal:
            raise BlockedTarget(f"'{host}' trỏ tới máy chủ nội bộ của hệ thống "
                                f"({ip}), không được phép nối tới.")
        if (ip.is_loopback or ip.is_link_local or ip.is_multicast
                or ip.is_unspecified or ip.is_reserved):
            raise BlockedTarget(f"'{host}' trỏ tới địa chỉ đặc biệt ({ip}), "
                                f"không được phép nối tới.")
        if ip.is_private and not any(ip in n for n in allowed):
            raise BlockedTarget(
                f"'{host}' là địa chỉ mạng riêng ({ip}). Quản trị viên cần thêm "
                f"dải mạng này vào INGEST_DB_ALLOWED_NETWORKS thì mới nối được.")
    return Target(host=h, ip=ips[0].split("%")[0], port=port)


# ── Từng loại CSDL ────────────────────────────────────────────────────

def postgres_params(dsn: str, cfg: Settings | None = None) -> dict:
    """Tham số psycopg đã ghim IP, chỉ đọc, có giới hạn thời gian."""
    from psycopg.conninfo import conninfo_to_dict

    cfg = cfg or default_settings
    try:
        d = conninfo_to_dict(dsn)
    except Exception:  # noqa: BLE001
        raise BlockedTarget("Chuỗi kết nối PostgreSQL không hợp lệ.") from None
    # `hostaddr` do NGƯỜI DÙNG đặt sẽ bỏ qua tên máy -> không tin, ghi đè.
    host = str(d.get("host") or d.get("hostaddr") or "")
    raw_port = str(d.get("port") or "5432")
    if "," in host or "," in raw_port:
        raise BlockedTarget("Chỉ nhận MỘT máy chủ (không nhận danh sách nhiều máy).")
    try:
        port = int(raw_port)
    except ValueError:
        raise BlockedTarget("Cổng PostgreSQL không hợp lệ.") from None
    t = check_host(host, port, cfg)
    d["host"] = t.host
    d["hostaddr"] = t.ip
    d["port"] = port
    d["connect_timeout"] = 10
    # Chỉ đọc + giới hạn thời gian ở PHÍA máy chủ CSDL: kể cả câu truy vấn lách
    # được phép kiểm "SELECT", phiên này cũng không ghi được gì.
    ms = cfg.ingest_db_timeout_s * 1000
    d["options"] = (f"-c default_transaction_read_only=on "
                    f"-c statement_timeout={ms}")
    for k in ("service", "passfile", "sslcert", "sslkey", "sslrootcert", "sslcrl"):
        d.pop(k, None)   # không cho trỏ tới file trên máy chủ của ta
    return d


def clickhouse_params(dsn: str, cfg: Settings | None = None) -> dict:
    """Tham số clickhouse_connect đã ghim IP và có giới hạn thời gian."""
    cfg = cfg or default_settings
    u = urlsplit(dsn.strip())
    scheme = (u.scheme or "").lower()
    if scheme not in {"clickhouse", "clickhouses", "http", "https"}:
        raise BlockedTarget("Chuỗi kết nối ClickHouse phải bắt đầu bằng "
                            "clickhouse://, clickhouses://, http:// hoặc https://")
    secure = scheme in {"clickhouses", "https"}
    port = u.port or (8443 if secure else 8123)
    t = check_host(u.hostname or "", port, cfg)
    p = {
        "host": t.ip,
        "port": port,
        "username": unquote(u.username or "default"),
        "password": unquote(u.password or ""),
        "database": (u.path or "/").lstrip("/") or "default",
        "secure": secure,
        "connect_timeout": 10,
        "send_receive_timeout": cfg.ingest_db_timeout_s + 5,
        "settings": {"max_execution_time": cfg.ingest_db_timeout_s},
    }
    if secure:
        p["server_host_name"] = t.host   # kiểm chứng chỉ theo tên, không theo IP
    return p
