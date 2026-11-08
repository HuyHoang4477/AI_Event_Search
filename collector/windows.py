"""Nguồn `winsec_logon` (Windows Security: 4624 đăng nhập OK, 4625 thất bại, 4634 đăng xuất).

Đọc từ CŨ tới MỚI (`-Oldest`) nên checkpoint `record_id` không nhảy qua sự kiện
chưa gửi khi tồn đọng. Lần đầu lọc theo `backfill.since` (XPath `TimeCreated`);
`backfill.until` lọc ở Python. Cần quyền đọc Security log (Administrator hoặc
nhóm "Event Log Readers"); thiếu quyền thì BÁO LỖI, không im lặng trả về rỗng.
"""
from __future__ import annotations

import json
import os
import subprocess
from datetime import timezone

from .common import Chunk, Config, from_iso

EVENT_IDS = (4624, 4625, 4634)

_SCRIPT = r'''
$ErrorActionPreference='Stop'
[Console]::OutputEncoding=[System.Text.Encoding]::UTF8
$last=[long]$env:AES_LAST_RECORD_ID
$ids=($env:AES_EVENT_IDS -split ',' | ForEach-Object { "EventID=$_" }) -join ' or '
$time=''
if ($env:AES_SINCE) { $time=" and TimeCreated[@SystemTime>='$($env:AES_SINCE)']" }
$xpath="*[System[($ids) and EventRecordID > $last$time]]"
try {
  $events=Get-WinEvent -LogName Security -FilterXPath $xpath -MaxEvents ([int]$env:AES_LIMIT) -Oldest -ErrorAction Stop
} catch {
  if ($_.FullyQualifiedErrorId -like '*NoMatchingEventsFound*') { $events=@() } else { throw }
}
$out=@(foreach($e in $events){
  [xml]$x=$e.ToXml(); $d=@{}
  foreach($n in $x.Event.EventData.Data){ if($n.Name){$d[$n.Name]=[string]$n.'#text'} }
  $d.EventCode=[string]$e.Id; $d.TimeCreated=$e.TimeCreated.ToUniversalTime().ToString('o')
  $d.Computer=$e.MachineName; $d.RecordId=[long]$e.RecordId; $d
})
ConvertTo-Json -InputObject $out -Depth 5 -Compress
'''


def _powershell(env: dict) -> str:
    run = subprocess.run(
        ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", _SCRIPT],
        capture_output=True, env={**os.environ, **env}, timeout=120)
    out = run.stdout.decode("utf-8", "replace")
    if run.returncode != 0:
        err = run.stderr.decode("utf-8", "replace").strip()
        hint = " (cần chạy bằng quyền Administrator hoặc thuộc nhóm Event Log Readers)" \
            if "denied" in err.lower() or "unauthorized" in err.lower() else ""
        raise RuntimeError(f"PowerShell lỗi: {err[:300]}{hint}")
    return out


def read_events(state: dict, limit: int, runner=_powershell) -> Chunk:
    last = int(state.get("record_id", 0))
    bf = state.get("backfill") or {}
    since, until = from_iso(bf.get("since")), from_iso(bf.get("until"))
    env = {"AES_LAST_RECORD_ID": str(last), "AES_LIMIT": str(limit),
           "AES_EVENT_IDS": ",".join(map(str, EVENT_IDS)),
           "AES_SINCE": since.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")
           if since and last == 0 else ""}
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
        chunk.items.append(ev)
        chunk.marks.append({"record_id": rid})
        chunk.tail["record_id"] = rid
    chunk.more = len(data) >= limit
    return chunk


class WindowsSecuritySource:
    key = "winsec_logon"

    def supported(self) -> bool:
        return os.name == "nt"

    def read(self, state: dict, cfg: Config, limit: int) -> Chunk:
        return read_events(state, limit)
