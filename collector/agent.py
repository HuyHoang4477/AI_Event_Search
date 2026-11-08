"""Endpoint collector cho AI Event Search.

    python -m collector.agent            # chạy liên tục
    python -m collector.agent --once     # một chu kỳ rồi thoát
    python -m collector.agent --dry-run  # đọc + in số lượng, KHÔNG gửi, KHÔNG ghi state

Cấu hình bằng biến môi trường (xem collector/README.md). Cần: pip install httpx
"""
from __future__ import annotations

import argparse
import hashlib
import json
import logging
import os
import platform
import random
import signal
import sys
import threading
import uuid
from pathlib import Path

from .common import Backfill, Config, iso
from .sshd import SshdSource
from .windows import WindowsSecuritySource

AGENT_VERSION = "0.2.0"
log = logging.getLogger("aes-collector")

# Thêm nguồn mới (sudo, auditd, EventID khác...) = viết lớp Source + đăng ký ở đây.
SOURCES = {s.key: s for s in (SshdSource(), WindowsSecuritySource())}
BACKOFF_MIN, BACKOFF_MAX = 5.0, 300.0


class FatalError(Exception):
    """Lỗi không thể tự khỏi (token bị thu hồi, cấu hình sai)."""


def load_config(argv: list[str] | None = None) -> tuple[Config, argparse.Namespace]:
    ap = argparse.ArgumentParser(prog="aes-collector")
    ap.add_argument("--once", action="store_true", help="chạy một chu kỳ rồi thoát")
    ap.add_argument("--dry-run", action="store_true", help="không gửi, không ghi state")
    ap.add_argument("--batch-size", type=int, default=None)
    ap.add_argument("--backfill", default=None,
                    help="24h | 7d | 30d | all | custom:<từ>..<đến> (chỉ áp dụng lần đầu)")
    ap.add_argument("-v", "--verbose", action="store_true")
    a = ap.parse_args(argv)
    env = os.environ.get
    url, token = env("AES_URL", ""), env("AES_COLLECTOR_TOKEN", "")
    if not a.dry_run and (not url or not token):
        ap.error("thiếu AES_URL hoặc AES_COLLECTOR_TOKEN")
    source = env("AES_SOURCE", "winsec_logon" if os.name == "nt" else "sshd_auth")
    if source not in SOURCES:
        ap.error(f"AES_SOURCE phải là một trong {sorted(SOURCES)}")
    try:
        backfill = Backfill.parse(a.backfill or env("AES_BACKFILL", "24h"))
    except ValueError as e:
        ap.error(str(e))
    cfg = Config(
        url=url.rstrip("/"), token=token, source=source,
        state_dir=Path(env("AES_STATE_DIR", str(Path.home() / ".aes-collector"))),
        poll_sec=max(5, int(env("AES_POLL_SEC", "15"))),
        batch_size=max(1, min(1000, a.batch_size or int(env("AES_BATCH_SIZE", "1000")))),
        backfill=backfill, linux_mode=env("AES_LINUX_MODE", "journald").lower(),
        syslog_file=Path(env("AES_SYSLOG_FILE", "/var/log/auth.log")),
        verify_tls=env("AES_VERIFY_TLS", "1") not in {"0", "false", "no"})
    return cfg, a


# ── state ────────────────────────────────────────────────────────────
def read_state(path: Path) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}


def write_state(path: Path, state: dict) -> None:
    """Ghi nguyên tử + fsync: mất điện giữa chừng không để state hỏng."""
    tmp = path.with_suffix(".tmp")
    with tmp.open("w", encoding="utf-8") as f:
        f.write(json.dumps(state))
        f.flush()
        os.fsync(f.fileno())
    tmp.replace(path)


def init_backfill(state: dict, bf: Backfill) -> None:
    """Chốt khoảng backfill ở lần chạy đầu để khởi động lại không tính lại từ "bây giờ"."""
    if "backfill" not in state:
        state["backfill"] = {"since": iso(bf.since), "until": iso(bf.until),
                             "done": bf.until is None}


# ── gửi ──────────────────────────────────────────────────────────────
def batch_id(items: list) -> str:
    h = hashlib.sha256()
    for it in items:
        h.update((it if isinstance(it, str) else json.dumps(it, sort_keys=True)).encode())
        h.update(b"\n")
    return h.hexdigest()[:16]


def post(client, path: str, payload: dict) -> dict:
    r = client.post(path, json=payload)
    if r.status_code == 401:
        raise FatalError("Server từ chối token (401) — token bị thu hồi hoặc sai")
    r.raise_for_status()
    return r.json()


def run_cycle(cfg: Config, source, client, state: dict, state_path: Path | None,
              run_id: str, stop: threading.Event, dry_run: bool = False) -> int:
    """Đọc và gửi tới khi hết dữ liệu. Trả về số mục đã gửi.

    State chỉ tiến SAU KHI server nhận lô; lỗi giữa chừng thì lần sau gửi lại từ
    đúng chỗ đó (server khử trùng bằng `event_id`).
    """
    sent = 0
    while not stop.is_set():
        chunk = source.read(state, cfg, cfg.batch_size)
        if chunk.items:
            if dry_run:
                log.info("dry-run: %d mục, mẫu đầu: %s", len(chunk.items),
                         str(chunk.items[0])[:200])
            else:
                resp = post(client, "/api/collectors/batch", {
                    "events": chunk.items, "agent_version": AGENT_VERSION,
                    "run_id": run_id, "batch_id": batch_id(chunk.items)})
                log.info("đã gửi %d (nhận %s, trùng %s, không bóc được %s)", len(chunk.items),
                         resp.get("accepted"), resp.get("duplicates"), resp.get("unparsed"))
            sent += len(chunk.items)
            if chunk.marks and chunk.marks[-1]:
                state.update(chunk.marks[-1])
        state.update(chunk.tail)
        if chunk.reached_until:
            state["backfill"]["done"] = True
            log.info("backfill khoảng tuỳ chọn hoàn tất, chuyển sang chạy liên tục")
        if not dry_run and state_path:
            write_state(state_path, state)
        if dry_run and not chunk.more:
            break
        if not chunk.more and not chunk.reached_until:
            break
        if dry_run:
            break          # dry-run chỉ nhìn một lô
    return sent


def main(argv: list[str] | None = None) -> int:
    cfg, args = load_config(argv)
    for stream in (sys.stdout, sys.stderr):      # console Windows mặc định không phải UTF-8
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass
    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.INFO,
                        format="%(asctime)s %(levelname)s %(message)s")
    source = SOURCES[cfg.source]
    if not source.supported():
        log.error("Nguồn %s không hỗ trợ trên %s", cfg.source, platform.system())
        return 2
    cfg.state_dir.mkdir(parents=True, exist_ok=True)
    state_path = cfg.state_dir / "state.json"
    state = read_state(state_path)
    init_backfill(state, cfg.backfill)
    if not args.dry_run:
        write_state(state_path, state)
    stop = threading.Event()
    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            signal.signal(sig, lambda *_: stop.set())
        except ValueError:      # không ở luồng chính
            pass

    client = None
    if not args.dry_run:
        import httpx
        client = httpx.Client(base_url=cfg.url, timeout=cfg.timeout,
                              headers={"Authorization": f"Bearer {cfg.token}"},
                              verify=cfg.verify_tls)
    run_id = uuid.uuid4().hex[:12]
    log.info("collector %s khởi động: nguồn=%s run=%s backfill=%s", AGENT_VERSION,
             cfg.source, run_id, state["backfill"])
    delay, local_error = 0.0, ""
    try:
        while not stop.is_set():
            try:
                if not args.dry_run:
                    post(client, "/api/collectors/heartbeat", {
                        "agent_version": AGENT_VERSION, "os_name": platform.platform(),
                        "error": local_error})
                local_error = ""
                run_cycle(cfg, source, client, state, state_path, run_id, stop, args.dry_run)
                delay = 0.0
            except FatalError as exc:
                log.error("%s", exc)
                return 2
            except Exception as exc:  # noqa: BLE001 — sống sót qua mạng/API/reboot
                log.warning("lỗi chu kỳ: %s", exc)
                local_error = f"{type(exc).__name__}: {exc}"[:500]
                delay = min(BACKOFF_MAX, max(BACKOFF_MIN, delay * 2 or BACKOFF_MIN))
                if args.once:
                    return 1
            if args.once:
                return 0
            wait = (delay * random.uniform(0.8, 1.2)) if delay else cfg.poll_sec
            stop.wait(wait)
    finally:
        if client:
            client.close()
        log.info("collector dừng")
    return 0


if __name__ == "__main__":
    sys.exit(main())
