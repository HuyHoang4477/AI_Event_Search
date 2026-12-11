"""Linux Zeek conn.log reader (native TSV with #fields header)."""
from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

from .common import Chunk, Config, from_iso


class ZeekConnSource:
    key = "zeek_conn"

    def supported(self) -> bool:
        import os
        return os.name != "nt"

    def read(self, state: dict, cfg: Config, limit: int) -> Chunk:
        path = cfg.zeek_log_file
        if not path.exists():
            if state.get("zeek_inode") is not None:
                return Chunk()
            raise FileNotFoundError(f"Không thấy Zeek conn.log tại {path}")

        current = path.stat()
        saved_inode = state.get("zeek_inode")
        offset = int(state.get("zeek_offset", 0))
        fields = state.get("zeek_fields")
        header = state.get("zeek_header")

        # Nếu Zeek vừa rotate conn.log, đọc tiếp file .1 cũ trước (khi inode khớp),
        # rồi chuyển sang file hiện tại ở chu kỳ kế tiếp.
        target = path
        if saved_inode is not None and saved_inode != current.st_ino:
            old = path.with_name(path.name + ".1")
            if old.exists() and old.stat().st_ino == saved_inode and old.stat().st_size > offset:
                target = old
            else:
                saved_inode, offset, fields, header = current.st_ino, 0, None, None
        elif saved_inode is None:
            saved_inode, offset = current.st_ino, 0
        elif current.st_size < offset:
            saved_inode, offset, fields, header = current.st_ino, 0, None, None

        bf = state.get("backfill") or {}
        since = from_iso(bf.get("since")) if not bf.get("done") else None
        until = from_iso(bf.get("until")) if not bf.get("done") else None
        chunk = Chunk()
        records: list[str] = []
        consumed_offset = offset
        reached_eof = True
        event_count = 0

        with target.open("rb") as fh:
            fh.seek(offset)
            while True:
                raw = fh.readline()
                if not raw:
                    break
                if not raw.endswith(b"\n"):
                    break
                line = raw.decode("utf-8", "replace").rstrip("\r\n")
                consumed_offset += len(raw)
                if line.startswith("#separator"):
                    # Collector MVP chỉ hỗ trợ delimiter TSV mặc định của Zeek.
                    if "\\x09" not in line and "\\t" not in line:
                        raise ValueError(f"Zeek separator không hỗ trợ: {line[:80]}")
                    continue
                if line.startswith("#fields"):
                    parts = line.split("\t")
                    fields = [v.strip() for v in parts[1:] if v.strip()]
                    if len(fields) < 2:
                        fields = line.split()[1:]
                    if not fields:
                        raise ValueError("Không đọc được header #fields của Zeek conn.log")
                    header = line
                    continue
                if not line or line.startswith("#"):
                    continue
                if not fields or not header:
                    raise ValueError("Zeek conn.log chưa có header #fields")
                cells = line.split("\t")
                if len(cells) != len(fields):
                    # Gửi để pipeline ghi nhận unparsed; không ghép sai cột tại collector.
                    records.append(line)
                    event_count += 1
                else:
                    values = dict(zip(fields, cells))
                    raw_ts = values.get("ts", "")
                    try:
                        event_time = datetime.fromtimestamp(float(raw_ts), timezone.utc)
                    except (ValueError, OverflowError, OSError):
                        event_time = None
                    if until and event_time and event_time > until:
                        chunk.reached_until = True
                        reached_eof = False
                        consumed_offset -= len(raw)
                        break
                    if not since or not event_time or event_time >= since:
                        records.append(line)
                        event_count += 1
                if event_count >= max(1, min(limit, 1000) - 1):
                    chunk.more = True
                    reached_eof = False
                    break

        if records and header:
            # Server nhận text theo mapping TSV; kèm #fields mỗi batch để batch độc lập.
            chunk.items = [header, *records]
            chunk.marks = [{} for _ in chunk.items]
            chunk.marks[-1] = {"zeek_inode": saved_inode, "zeek_offset": consumed_offset,
                               "zeek_fields": fields, "zeek_header": header}
        chunk.tail = {"zeek_inode": saved_inode, "zeek_offset": consumed_offset,
                      "zeek_fields": fields, "zeek_header": header}

        if target != path and reached_eof and not chunk.reached_until:
            # Hết phần còn lại của file đã rotate; chuyển sang file mới ngay.
            chunk.tail = {"zeek_inode": current.st_ino, "zeek_offset": 0,
                          "zeek_fields": None, "zeek_header": None}
            chunk.more = True
        return chunk
