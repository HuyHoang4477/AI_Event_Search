"""Nguồn `win_network` (Windows Security Filtering Platform: 5156 allowed, 5157 blocked).

Tái sử dụng cơ chế đọc `Get-WinEvent -LogName Security -Oldest` và checkpoint
`record_id` của `collector/windows.py`. Cần bật audit policy
`Filtering Platform Connection` (GUID `{0CCE9226-69AE-11D9-BED3-505054503030}`)
và quyền Administrator / SYSTEM hoặc nhóm Event Log Readers.
"""
from __future__ import annotations

import json
import os
from datetime import timezone

from .common import Chunk, Config, from_iso
from .windows import _powershell

EVENT_IDS = (5156, 5157)
_LOOPBACK = {"127.0.0.1", "::1"}


def read_events(state: dict, limit: int, *, skip_loopback: bool = True,
                runner=_powershell) -> Chunk:
    last = int(state.get("record_id", 0))
    bf = state.get("backfill") or {}
    since, until = from_iso(bf.get("since")), from_iso(bf.get("until"))
    env = {
        "AES_LAST_RECORD_ID": str(last),
        "AES_LIMIT": str(limit),
        "AES_EVENT_IDS": ",".join(map(str, EVENT_IDS)),
        "AES_SINCE": since.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")
        if since and last == 0 else "",
    }
    data = json.loads(runner(env) or "[]")
    if isinstance(data, dict):
        data = [data]
    data.sort(key=lambda x: int(x.get("RecordId", 0)))

    chunk = Chunk()
    for ev in data:
        rid = int(ev.get("RecordId", last))
        t = from_iso(ev.get("TimeCreated"))
        if until and t and t > until and not bf.get("done"):
            chunk.reached_until = True
            return chunk
        src_ip = str(ev.get("SourceAddress") or "").strip()
        dst_ip = str(ev.get("DestAddress") or "").strip()
        # Luôn tiến checkpoint kể cả khi bỏ qua loopback để không đọc lại vô hạn.
        chunk.tail["record_id"] = rid
        if skip_loopback and src_ip in _LOOPBACK and dst_ip in _LOOPBACK:
            continue
        chunk.items.append(ev)
        chunk.marks.append({"record_id": rid})
    chunk.more = len(data) >= limit
    return chunk


class WindowsNetworkSource:
    key = "win_network"

    def supported(self) -> bool:
        return os.name == "nt"

    def read(self, state: dict, cfg: Config, limit: int) -> Chunk:
        return read_events(state, limit, skip_loopback=cfg.win_net_skip_loopback)
