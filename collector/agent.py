"""Small Windows/Linux endpoint collector for AI Event Search.

Install dependencies: python -m pip install httpx
Configure with environment variables listed in collector/README.md.
"""
from __future__ import annotations

import json
import os
import platform
import subprocess
import time
from datetime import datetime, timezone
from pathlib import Path

import httpx

BASE_URL = os.environ["AES_URL"].rstrip("/")
TOKEN = os.environ["AES_COLLECTOR_TOKEN"]
SOURCE = os.getenv("AES_SOURCE", "winsec_logon" if os.name == "nt" else "sshd_auth")
LINUX_MODE = os.getenv("AES_LINUX_MODE", "journald").lower()
SYSLOG_FILE = Path(os.getenv("AES_SYSLOG_FILE", "/var/log/auth.log"))
STATE_DIR = Path(os.getenv("AES_STATE_DIR", str(Path.home() / ".aes-collector")))
STATE_DIR.mkdir(parents=True, exist_ok=True)
STATE = STATE_DIR / "state.json"
POLL_SEC = max(5, int(os.getenv("AES_POLL_SEC", "15")))
BATCH_SIZE = 200
HEADERS = {"Authorization": f"Bearer {TOKEN}"}


def read_state() -> dict:
    try:
        return json.loads(STATE.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}


def write_state(state: dict) -> None:
    tmp = STATE.with_suffix(".tmp")
    tmp.write_text(json.dumps(state), encoding="utf-8")
    tmp.replace(STATE)


def post(path: str, payload: dict) -> dict:
    response = httpx.post(BASE_URL + path, headers=HEADERS, json=payload, timeout=30)
    response.raise_for_status()
    return response.json()


def linux_events(state: dict) -> tuple[list[str], str]:
    if LINUX_MODE == "file":
        offset = int(state.get("file_offset", 0))
        if not SYSLOG_FILE.exists():
            return [], str(offset)
        stat = SYSLOG_FILE.stat()
        if state.get("file_inode") not in (None, stat.st_ino) or stat.st_size < offset:
            offset = 0
        with SYSLOG_FILE.open("r", encoding="utf-8", errors="replace") as stream:
            stream.seek(offset)
            lines = []
            for _ in range(1000):
                line = stream.readline()
                if not line:
                    break
                lines.append(line.rstrip("\r\n"))
            new_offset = stream.tell()
        state["file_inode"] = stat.st_ino
        return [line for line in lines if line], str(new_offset)
    args = ["journalctl", "-o", "json", "-n", "1000", "--no-pager"]
    if state.get("cursor"):
        args.extend(["--after-cursor", state["cursor"]])
    raw = subprocess.run(args, check=True, capture_output=True, text=True).stdout
    records = []
    latest_cursor = state.get("cursor", "")
    for line in raw.splitlines():
        try:
            item = json.loads(line)
        except json.JSONDecodeError:
            continue
        identifier = item.get("SYSLOG_IDENTIFIER", item.get("_COMM", "")).lower()
        if identifier not in {"sshd", "ssh"}:
            continue
        message = item.get("MESSAGE", "")
        host = item.get("_HOSTNAME", platform.node())
        pid = item.get("SYSLOG_PID", "0")
        try:
            ts = datetime.fromtimestamp(int(item["__REALTIME_TIMESTAMP"]) / 1e6,
                                        timezone.utc).astimezone().strftime("%b %d %H:%M:%S")
        except (KeyError, ValueError):
            ts = datetime.now().astimezone().strftime("%b %d %H:%M:%S")
        records.append(f"{ts} {host} sshd[{pid}]: {message}")
        latest_cursor = item.get("__CURSOR", latest_cursor)
    return records, latest_cursor


def windows_events(state: dict) -> tuple[list[dict], int]:
    last_id = int(state.get("record_id", 0))
    # Read native Security events and flatten named EventData fields.
    script = r'''
$ErrorActionPreference='Stop'
$last=[long]$env:AES_LAST_RECORD_ID
$xpath="*[System[(EventID=4624 or EventID=4625 or EventID=4634) and EventRecordID > $last]]"
$events=Get-WinEvent -LogName Security -FilterXPath $xpath -MaxEvents 500 -ErrorAction SilentlyContinue
$out=@(foreach($e in $events){
  [xml]$x=$e.ToXml(); $d=@{}
  foreach($n in $x.Event.EventData.Data){ if($n.Name){$d[$n.Name]=[string]$n.'#text'} }
  $d.EventCode=[string]$e.Id; $d.TimeCreated=$e.TimeCreated.ToUniversalTime().ToString('o')
  $d.Computer=$e.MachineName; $d.RecordId=[long]$e.RecordId; $d
})
ConvertTo-Json -InputObject $out -Depth 5 -Compress
'''
    env = {**os.environ, "AES_LAST_RECORD_ID": str(last_id)}
    run = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script],
                         check=True, capture_output=True, text=True, env=env)
    data = json.loads(run.stdout or "[]")
    if isinstance(data, dict):
        data = [data]
    return data, max([int(x.get("RecordId", last_id)) for x in data] or [last_id])


def main() -> None:
    state = read_state()
    client = httpx.Client(base_url=BASE_URL, headers=HEADERS, timeout=30)
    while True:
        try:
            post("/api/collectors/heartbeat", {
                "agent_version": "0.1.0", "os_name": platform.platform()})
            if SOURCE == "winsec_logon" and os.name == "nt":
                events, checkpoint = windows_events(state)
                for start in range(0, len(events), BATCH_SIZE):
                    batch = events[start:start + BATCH_SIZE]
                    if batch:
                        resp = client.post("/api/collectors/batch",
                                           json={"events": batch, "agent_version": "0.1.0"})
                        resp.raise_for_status()
                state["record_id"] = checkpoint
            elif SOURCE == "sshd_auth" and os.name != "nt":
                events, checkpoint = linux_events(state)
                for start in range(0, len(events), BATCH_SIZE):
                    batch = events[start:start + BATCH_SIZE]
                    if batch:
                        resp = client.post("/api/collectors/batch",
                                           json={"events": batch, "agent_version": "0.1.0"})
                        resp.raise_for_status()
                if LINUX_MODE == "file":
                    state["file_offset"] = int(checkpoint)
                else:
                    state["cursor"] = checkpoint
            else:
                raise RuntimeError(f"Source {SOURCE} is not supported on {platform.system()}")
            write_state(state)
        except Exception as exc:  # collector stays alive across API/reboot/network outages
            print(f"collector error: {exc}", flush=True)
        time.sleep(POLL_SEC)


if __name__ == "__main__":
    main()
