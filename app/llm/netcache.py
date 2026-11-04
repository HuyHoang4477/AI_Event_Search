"""Bộ nhớ đệm DNS trong tiến trình cho các lời gọi ra ngoài (LLM).

ĐO ĐƯỢC (WSL2, 04/11/2026): `socket.getaddrinfo("generativelanguage.googleapis.com")`
mất ~7,5 giây, trong khi nối IPv4 chỉ 43 ms. Mỗi kết nối HTTPS mới tới nhà cung
cấp LLM vì thế tốn ~8 giây trước khi gửi byte nào — nhiều hơn cả thời gian mô
hình suy luận (~1 giây/lượt).

Đây là lỗi môi trường (bộ phân giải DNS của WSL chậm); cách sửa gốc là đổi
`nameserver` trong `/etc/resolv.conf` (kèm `generateResolvConf = false` trong
`/etc/wsl.conf`). Bộ đệm này là lớp phòng thủ: kể cả khi DNS chậm, chỉ lần tra
cứu đầu tiên mỗi `TTL` giây trả giá.

CHỈ đệm các tên máy đã đăng ký qua `allow()` (host của nhà cung cấp LLM). Mọi
tên khác — đặc biệt `clickhouse`, `postgres` trong docker, nơi IP đổi khi tạo lại
container — đi thẳng, không bao giờ bị đệm. Kết quả tra cứu hỏng cũng không được
đệm.
"""

from __future__ import annotations

import socket
import threading
import time

TTL_SECONDS = 900.0

_orig = socket.getaddrinfo
_cache: dict[tuple, tuple[float, list]] = {}
_lock = threading.Lock()
_installed = False
_allowed: set[str] = set()


def allow(host: str | None) -> None:
    """Cho phép đệm DNS của một tên máy (chỉ nên dùng cho nhà cung cấp LLM)."""
    if host:
        _allowed.add(host.lower())


def _is_local(host) -> bool:
    if not isinstance(host, str) or not host:
        return True
    if host in {"localhost", "127.0.0.1", "::1", "0.0.0.0"}:
        return True
    # địa chỉ IP thô: không cần tra DNS
    return host.replace(".", "").isdigit() or ":" in host


def _cached(host, port, family=0, type=0, proto=0, flags=0):
    if _is_local(host) or str(host).lower() not in _allowed:
        return _orig(host, port, family, type, proto, flags)
    key = (host, port, family, type, proto, flags)
    now = time.monotonic()
    with _lock:
        hit = _cache.get(key)
    if hit and now - hit[0] < TTL_SECONDS:
        return list(hit[1])
    res = _orig(host, port, family, type, proto, flags)
    with _lock:
        _cache[key] = (now, res)
    return list(res)


def install() -> None:
    """Bật bộ đệm (idempotent)."""
    global _installed
    if not _installed:
        socket.getaddrinfo = _cached
        _installed = True


def warm(host: str, port: int = 443) -> float:
    """Tra cứu trước một tên máy; trả số giây đã tốn."""
    allow(host)
    t = time.perf_counter()
    try:
        socket.getaddrinfo(host, port)
    except OSError:
        pass
    return time.perf_counter() - t
