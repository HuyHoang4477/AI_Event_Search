"""Kiểu dùng chung của collector: cấu hình backfill, lô đọc, nguồn log.

Thiết kế mở rộng: mỗi nguồn (`sshd_auth`, sau này `sudo`, `auditd`...) là một
đối tượng có `read(state, cfg, limit) -> Chunk`. Thêm nguồn = viết một lớp và
đăng ký vào `SOURCES` ở `collector/agent.py`; vòng lặp gửi/checkpoint không đổi.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Protocol

UTC = timezone.utc


def iso(t: datetime | None) -> str | None:
    return t.astimezone(UTC).isoformat() if t else None


def from_iso(s: str | None) -> datetime | None:
    if not s:
        return None
    t = datetime.fromisoformat(s.replace("Z", "+00:00"))
    return t if t.tzinfo else t.replace(tzinfo=UTC)


@dataclass(frozen=True)
class Backfill:
    """Khoảng thời gian nạp lùi lần đầu. `since=None` nghĩa là toàn bộ.

    `until` chỉ có với khoảng tuỳ chọn; sau `until` agent chuyển sang chạy liên tục.
    """
    since: datetime | None
    until: datetime | None = None

    @staticmethod
    def parse(text: str, now: datetime | None = None) -> "Backfill":
        now = now or datetime.now(UTC)
        s = (text or "24h").strip().lower()
        if s == "all":
            return Backfill(None)
        m = re.fullmatch(r"(\d+)\s*([hd])", s)
        if m:
            n, unit = int(m.group(1)), m.group(2)
            return Backfill(now - (timedelta(hours=n) if unit == "h" else timedelta(days=n)))
        if s.startswith("custom:"):
            a, _, b = text.strip()[7:].partition("..")
            since, until = from_iso(a.strip() or None), from_iso(b.strip() or None)
            if since and until and until <= since:
                raise ValueError("custom: 'until' phải sau 'since'")
            return Backfill(since, until)
        raise ValueError(f"AES_BACKFILL không hợp lệ: {text!r} "
                         "(dùng 24h | 7d | 30d | all | custom:<từ>..<đến>)")


@dataclass
class Config:
    url: str
    token: str
    source: str
    state_dir: Path
    poll_sec: int = 15
    batch_size: int = 1000            # = giới hạn của server (events <= 1000)
    backfill: Backfill = field(default_factory=lambda: Backfill(None))
    linux_mode: str = "journald"      # journald | file
    syslog_file: Path = Path("/var/log/auth.log")
    zeek_log_file: Path = Path("/opt/zeek/logs/current/conn.log")
    win_net_skip_loopback: bool = True
    verify_tls: bool = True
    timeout: float = 30.0


@dataclass
class Chunk:
    """Một lần đọc từ nguồn.

    `items[i]` được gửi đi; `marks[i]` là phần cập nhật state SAU KHI item i đã
    được server nhận. `tail` là phần cập nhật sau khi cả lô xong (kể cả các
    dòng bị lọc bỏ). `more=True` nghĩa là còn dữ liệu — đọc tiếp ngay.
    `reached_until=True` khi đã chạm cuối khoảng backfill tuỳ chọn.
    """
    items: list[Any] = field(default_factory=list)
    marks: list[dict] = field(default_factory=list)
    tail: dict = field(default_factory=dict)
    more: bool = False
    reached_until: bool = False


class Source(Protocol):
    key: str
    def supported(self) -> bool: ...
    def read(self, state: dict, cfg: Config, limit: int) -> Chunk: ...
