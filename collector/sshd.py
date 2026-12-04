"""Nguồn `sshd_auth` (Linux): journald hoặc file auth.log.

Mọi sự kiện được CHUẨN HOÁ thành một dòng có timestamp ISO 8601 UTC, kèm chuỗi
thời gian gốc để đối chiếu:

    2026-03-07T03:12:41+00:00 host sshd[123]: Failed password ... aes_raw_ts="Mar  7 03:12:41"

Dòng này khớp mapping `sshd_auth` phiên bản >= 2.
"""
from __future__ import annotations

import json
import platform
import re
import subprocess
from datetime import datetime, timedelta, tzinfo
from pathlib import Path

from .common import UTC, Chunk, Config, from_iso, iso

_BSD = re.compile(r"^([A-Z][a-z]{2})\s+(\d{1,2})\s+(\d{2}):(\d{2}):(\d{2})\s+(.*)$", re.S)
_ISO = re.compile(r"^(\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:?\d{2}))\s+(.*)$", re.S)
_SSH_TAGS = ("sshd", "sshd-session", "sshd-auth", "ssh")
_SSHD = re.compile(r"^\S+\s+(?:" + "|".join(_SSH_TAGS) + r")\[\d+\]:")
# Dòng khởi động/dừng daemon thuần tuý (không phải phiên hay xác thực của người dùng).
_DAEMON_NOISE = re.compile(
    r":\s+(?:Server listening on |Received signal \d+; terminating|Reloading sshd)"
)
_MONTHS = {m: i for i, m in enumerate(
    ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"], 1)}


def bsd_to_utc(mon: str, day: int, hh: int, mm: int, ss: int, now: datetime,
               tz: tzinfo | None = None) -> datetime | None:
    """Syslog BSD không có năm: suy năm, đổi giờ địa phương sang UTC.

    Nếu kết quả nằm trong TƯƠNG LAI (quá 1 ngày) thì là năm trước — dòng
    "Dec 31" đọc sau 0h ngày 1/1 không bị gắn sang năm sau.
    """
    month = _MONTHS.get(mon)
    if month is None:
        return None
    for year in (now.year, now.year - 1, now.year - 2):
        try:
            naive = datetime(year, month, day, hh, mm, ss)
        except ValueError:          # 29/2 của năm không nhuận
            continue
        t = naive.replace(tzinfo=tz).astimezone(UTC) if tz else naive.astimezone(UTC)
        if t <= now + timedelta(days=1):
            return t
    return None


def normalize_line(line: str, now: datetime, tz: tzinfo | None = None):
    """-> (dòng chuẩn hoá, thời điểm UTC | None, có phải sshd không)."""
    m = _ISO.match(line)
    if m:
        raw, rest = m.group(1), m.group(2)
        t = from_iso(raw)
    else:
        m = _BSD.match(line)
        if not m:
            return line, None, False
        mon, d, hh, mm, ss, rest = m.groups()
        raw = f"{mon} {int(d):2d} {hh}:{mm}:{ss}"
        t = bsd_to_utc(mon, int(d), int(hh), int(mm), int(ss), now, tz)
    if t is None:
        is_ev = bool(_SSHD.match(rest)) and not bool(_DAEMON_NOISE.search(" " + rest))
        return line, None, is_ev
    rest = rest.replace("\n", " ")
    is_ev = bool(_SSHD.match(rest)) and not bool(_DAEMON_NOISE.search(" " + rest))
    return f'{iso(t)} {rest} aes_raw_ts="{raw}"', t, is_ev


def journal_record_line(item: dict) -> tuple[str, datetime]:
    t = datetime.fromtimestamp(int(item["__REALTIME_TIMESTAMP"]) / 1e6, UTC)
    msg = item.get("MESSAGE", "")
    if isinstance(msg, list):
        msg = bytes(msg).decode("utf-8", "replace")
    msg = str(msg).replace("\n", " ")
    host = item.get("_HOSTNAME") or platform.node()
    pid = item.get("SYSLOG_PID") or item.get("_PID") or "0"
    tag = item.get("SYSLOG_IDENTIFIER")
    if tag not in _SSH_TAGS:
        tag = "sshd"
    loc = t.astimezone()
    raw = f"{loc.strftime('%b')} {loc.day:2d} {loc.strftime('%H:%M:%S')}"
    return f'{iso(t)} {host} {tag}[{pid}]: {msg} aes_raw_ts="{raw}"', t


def read_journal(state: dict, limit: int, popen=subprocess.Popen) -> Chunk:
    """Đọc journald: `limit` bản ghi ĐẦU TIÊN sau cursor (không dùng `-n`, vốn lấy đuôi).

    `--since` và `--after-cursor` không đi chung được, nên: chưa có cursor thì
    dùng `--since`; có cursor thì chỉ dùng cursor. `until` lọc ở phía Python.
    """
    bf = state.get("backfill") or {}
    since, until = from_iso(bf.get("since")), from_iso(bf.get("until"))
    args = ["journalctl", "-o", "json", "--no-pager"]
    for tag in _SSH_TAGS:
        args.extend(("-t", tag))
    if state.get("cursor"):
        args += ["--after-cursor", state["cursor"]]
    elif since:
        args += ["--utc", "--since", since.strftime("%Y-%m-%d %H:%M:%S")]
    chunk = Chunk()
    proc = popen(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    killed = False
    try:
        for raw in proc.stdout:
            try:
                item = json.loads(raw)
            except json.JSONDecodeError:
                continue
            cur = item.get("__CURSOR")
            try:
                line, t = journal_record_line(item)
            except (KeyError, ValueError):
                if cur:
                    chunk.tail["cursor"] = cur
                continue
            if _DAEMON_NOISE.search(line):
                if cur:
                    chunk.tail["cursor"] = cur
                continue
            if until and t > until and not bf.get("done"):
                chunk.reached_until = True
                break
            chunk.items.append(line)
            chunk.marks.append({"cursor": cur} if cur else {})
            if cur:
                chunk.tail["cursor"] = cur
            if len(chunk.items) >= limit:
                chunk.more = True
                killed = True
                proc.kill()
                break
    finally:
        if not killed:
            err = proc.stderr.read() if proc.stderr else ""
        else:
            err = ""
        proc.wait()
        for f in (proc.stdout, proc.stderr):
            try:
                f.close()
            except Exception:  # noqa: BLE001,S110
                pass
    if not killed and not chunk.reached_until and proc.returncode not in (0, None):
        raise RuntimeError(f"journalctl lỗi ({proc.returncode}): {err.strip()[:300]}")
    return chunk


def read_file(state: dict, path: Path, limit: int, now: datetime | None = None,
              tz: tzinfo | None = None) -> Chunk:
    """Đọc auth.log: chỉ nhận dòng ĐÃ có `\\n`, theo dõi xoay vòng log."""
    now = now or datetime.now(UTC)
    bf = state.get("backfill") or {}
    since, until = from_iso(bf.get("since")), from_iso(bf.get("until"))
    if not path.exists():
        if state.get("file_inode") is None:
            # Chưa từng thấy file: cấu hình sai đường dẫn → báo lỗi (LOG_NOT_FOUND) thay vì
            # im lặng "đọc thành công" mà không có gì.
            raise FileNotFoundError(f"Không thấy file log {path}")
        return Chunk()                              # đang xoay vòng log: file mới chưa tạo
    cur = path.stat()
    ino, off = state.get("file_inode"), int(state.get("file_offset", 0))
    target, finishing_old = path, False
    if ino is None:
        ino = cur.st_ino
    elif ino != cur.st_ino:
        old = path.with_name(path.name + ".1")      # logrotate đổi tên file cũ
        if old.exists() and old.stat().st_ino == ino and old.stat().st_size > off:
            target, finishing_old = old, True
        else:
            ino, off = cur.st_ino, 0
    elif cur.st_size < off:                         # bị cắt ngắn (copytruncate)
        off = 0
    chunk = Chunk(tail={"file_inode": ino, "file_offset": off})
    consumed = 0
    with target.open("rb") as fh:
        fh.seek(off)
        eof = True
        for _ in range(limit * 20):                 # chặn vòng lặp vô hạn khi bị lọc hết
            data = fh.readline()
            if not data:
                break
            if not data.endswith(b"\n"):            # dòng đang được ghi dở
                break
            line = data.decode("utf-8", "replace").rstrip("\r\n")
            new_line, t, is_sshd = normalize_line(line, now, tz)
            if until and t and t > until and not bf.get("done"):
                chunk.reached_until = True
                eof = False
                break
            off += len(data)
            consumed += 1
            chunk.tail = {"file_inode": ino, "file_offset": off}
            if not line.strip() or not is_sshd:
                continue
            if since and t and t < since:
                continue
            chunk.items.append(new_line)
            chunk.marks.append({"file_inode": ino, "file_offset": off})
            if len(chunk.items) >= limit:
                chunk.more = True
                eof = False
                break
        else:                                       # hết lượt đọc mà chưa tới cuối file
            chunk.more = True
            eof = False
    if finishing_old and eof and not chunk.reached_until:
        chunk.tail = {"file_inode": cur.st_ino, "file_offset": 0}
        chunk.more = True                            # còn file mới để đọc ngay
    return chunk


class SshdSource:
    key = "sshd_auth"

    def supported(self) -> bool:
        import os
        return os.name != "nt"

    def read(self, state: dict, cfg: Config, limit: int) -> Chunk:
        if cfg.linux_mode == "file":
            return read_file(state, cfg.syslog_file, limit)
        return read_journal(state, limit)
