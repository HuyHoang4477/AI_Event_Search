"""Endpoint collector cho AI Event Search.

    python -m collector.agent            # chạy liên tục
    python -m collector.agent --once     # một chu kỳ rồi thoát
    python -m collector.agent --dry-run  # đọc + in số lượng, KHÔNG gửi, KHÔNG ghi state
    python -m collector.agent --config /etc/aes-collector/collector.env

Cấu hình bằng biến môi trường hoặc file `KEY=VALUE` (`--config`); xem collector/README.md.
Chạy nền như dịch vụ: collector/install/install.sh (Linux), install.ps1 (Windows).
Chỉ cần Python 3.10+ (không cần thư viện ngoài).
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
import socket
import sys
import threading
import uuid
from pathlib import Path

from .common import Backfill, Config, iso
from .sshd import SshdSource
from .win_network import WindowsNetworkSource
from .windows import WindowsSecuritySource
from .zeek import ZeekConnSource

AGENT_VERSION = "0.5.0"
log = logging.getLogger("aes-collector")

# Thêm nguồn mới (sudo, auditd, EventID khác...) = viết lớp Source + đăng ký ở đây.
SOURCES = {s.key: s for s in (SshdSource(), WindowsSecuritySource(), WindowsNetworkSource(), ZeekConnSource())}
BACKOFF_MIN, BACKOFF_MAX = 5.0, 300.0


class FatalError(Exception):
    """Lỗi không thể tự khỏi (token bị thu hồi, cấu hình sai)."""


# Mã lỗi gửi lên server ở đầu `error` ("MÃ: chi tiết") để giao diện hiện câu hướng dẫn
# dễ hiểu; HINTS là câu in ra cửa sổ lệnh khi cài (người dùng đang nhìn vào đó).
HINTS = {
    "NO_PERMISSION": "Agent không có quyền đọc file log. Windows: chạy lệnh cài trong "
                     "PowerShell bằng 'Run as administrator'. Linux: lệnh cài phải có sudo.",
    "NO_JOURNAL_ACCESS": "Không đọc được journald. Chạy lại lệnh cài (có sudo); nếu máy ghi log "
                         "SSH ra file, thêm --mode file.",
    "LOG_NOT_FOUND": "Không tìm thấy file log trên máy; hãy kiểm tra đường dẫn cấu hình.",
    "CANNOT_REACH_SERVER": "Không kết nối được tới máy chủ. Kiểm tra mạng và địa chỉ máy chủ trong lệnh cài.",
    "PAUSED": "Máy này đang bị tạm dừng trên trang Thu log liên tục.",
    "MAPPING_OUTDATED": "Máy chủ chưa sẵn sàng nhận loại log này. Hãy báo quản trị viên.",
    "SERVER_ERROR": "Máy chủ đang gặp lỗi khi nhận log; agent sẽ tự thử lại.",
}


def classify(exc: BaseException) -> str:
    """Đổi exception thành mã lỗi ổn định (giao diện dịch mã ra câu hướng dẫn)."""
    import urllib.error
    from .transport import HTTPStatusError
    msg = str(exc).lower()
    if isinstance(exc, HTTPStatusError):
        return {403: "PAUSED", 409: "MAPPING_OUTDATED"}.get(
            exc.status, "SERVER_ERROR" if exc.status >= 500 else "SERVER_REJECTED")
    if isinstance(exc, (urllib.error.URLError, ConnectionError, TimeoutError)):
        return "CANNOT_REACH_SERVER"
    if isinstance(exc, PermissionError):
        return "NO_PERMISSION"
    if isinstance(exc, FileNotFoundError):
        return "LOG_NOT_FOUND"
    if "journalctl" in msg:
        return "NO_JOURNAL_ACCESS"
    if "powershell" in msg and any(k in msg for k in ("denied", "unauthorized", "quyền")):
        return "NO_PERMISSION"
    return "UNKNOWN"


def read_env_file(path: Path) -> dict[str, str]:
    """Đọc file cấu hình dạng `KEY=VALUE` (dòng `#` là chú thích, giá trị có thể có ngoặc).

    Script cài dịch vụ ghi file này; dịch vụ systemd / Scheduled Task không có
    biến môi trường của phiên đăng nhập nên cần nguồn cấu hình cố định.
    """
    values: dict[str, str] = {}
    for raw in path.read_text(encoding="utf-8-sig").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key, value = key.strip(), value.strip()
        if key.startswith("export "):
            key = key[7:].strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        values[key] = value
    return values


def load_config(argv: list[str] | None = None) -> tuple[Config, argparse.Namespace]:
    ap = argparse.ArgumentParser(prog="aes-collector")
    ap.add_argument("--once", action="store_true", help="chạy một chu kỳ rồi thoát")
    ap.add_argument("--dry-run", action="store_true", help="không gửi, không ghi state")
    ap.add_argument("--batch-size", type=int, default=None)
    ap.add_argument("--backfill", default=None,
                    help="24h | 7d | 30d | all | custom:<từ>..<đến> (chỉ áp dụng lần đầu)")
    ap.add_argument("--enroll", default=None, metavar="MÃ",
                    help="đổi mã cài đặt lấy token riêng của máy, ghi vào file --config rồi thoát")
    ap.add_argument("--config", default=None,
                    help="file cấu hình KEY=VALUE (mặc định: biến AES_CONFIG)")
    ap.add_argument("--zeek-log-file", default=None,
                    help="đường dẫn file Zeek conn.log (mặc định: biến AES_ZEEK_LOG_FILE)")
    ap.add_argument("-v", "--verbose", action="store_true")
    a = ap.parse_args(argv)
    file_values: dict[str, str] = {}
    config_path = a.config or os.environ.get("AES_CONFIG")
    if config_path:
        try:
            file_values = read_env_file(Path(config_path))
        except OSError as e:
            ap.error(f"không đọc được file cấu hình {config_path}: {e}")

    def env(key: str, default: str = "") -> str:
        """Biến môi trường > file cấu hình > mặc định."""
        return os.environ.get(key) or file_values.get(key) or default

    a.log_file = env("AES_LOG_FILE")
    url, token = env("AES_URL", ""), env("AES_COLLECTOR_TOKEN", "")
    if a.enroll and not (url and config_path):
        ap.error("--enroll cần AES_URL và --config (nơi ghi token)")
    if not a.dry_run and not a.enroll and (not url or not token):
        ap.error("thiếu AES_URL hoặc AES_COLLECTOR_TOKEN")
    a.config_path = config_path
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
        zeek_log_file=Path(a.zeek_log_file or env("AES_ZEEK_LOG_FILE", "/opt/zeek/logs/current/conn.log")),
        win_net_skip_loopback=env("AES_WIN_NET_SKIP_LOOPBACK", "1") not in {"0", "false", "no"},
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


# ── đăng ký máy ──────────────────────────────────────────────────────
def machine_id() -> str:
    """Mã ổn định của máy (không đổi khi cài lại agent), băm trước khi gửi đi."""
    raw = ""
    if os.name == "nt":
        try:
            import winreg
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Cryptography",
                                0, winreg.KEY_READ | winreg.KEY_WOW64_64KEY) as k:
                raw = winreg.QueryValueEx(k, "MachineGuid")[0]
        except OSError:
            pass
    else:
        for f in ("/etc/machine-id", "/var/lib/dbus/machine-id"):
            try:
                raw = Path(f).read_text().strip()
                if raw:
                    break
            except OSError:
                pass
    raw = raw or f"node-{uuid.getnode():x}-{platform.node()}"
    return hashlib.sha256(f"aes-machine:{raw}".encode()).hexdigest()[:32]


def set_config_value(path: Path, key: str, value: str) -> None:
    """Ghi/đè một dòng KEY=VALUE, giữ nguyên các dòng khác (và quyền của file)."""
    lines = path.read_text(encoding="utf-8-sig").splitlines() if path.exists() else []
    out, done = [], False
    for line in lines:
        if line.strip().startswith(f"{key}="):
            if not done:
                out.append(f"{key}={value}")
                done = True
            continue
        out.append(line)
    if not done:
        out.append(f"{key}={value}")
    with path.open("w", encoding="utf-8") as f:       # mở ghi đè: giữ ACL/chmod sẵn có
        f.write("\n".join(out) + "\n")


def enroll(cfg: Config, code: str, config_path: Path, client=None) -> int:
    """Đổi mã cài đặt lấy token; tên máy và OS do agent tự báo."""
    from .transport import Client
    client = client or Client(base_url=cfg.url, timeout=cfg.timeout, verify=cfg.verify_tls)
    host = socket.gethostname() or platform.node() or "may-khong-ten"
    r = client.post("/api/collectors/enroll", json={
        "code": code.strip(), "machine_id": machine_id(), "host_name": host,
        "os_name": platform.platform(), "source_key": cfg.source,
        "agent_version": AGENT_VERSION})
    if r.status_code >= 400:
        try:
            detail = r.json().get("detail")
        except ValueError:
            detail = None
        log.error("Đăng ký máy thất bại (%s): %s", r.status_code,
                  detail if isinstance(detail, str) else (detail or "lỗi máy chủ"))
        return 2
    data = r.json()
    set_config_value(config_path, "AES_COLLECTOR_TOKEN", data["token"])
    log.info("đã đăng ký máy: %s (collector #%s)", data.get("host_name") or host,
             data.get("collector_id"))
    return 0


def setup_logging(verbose: bool, log_file: str = "") -> None:
    """Luôn in ra console; chạy nền (Windows không có console) thì ghi thêm file xoay vòng."""
    handlers: list[logging.Handler] = [logging.StreamHandler()]
    if log_file:
        from logging.handlers import RotatingFileHandler
        Path(log_file).parent.mkdir(parents=True, exist_ok=True)
        handlers.append(RotatingFileHandler(log_file, maxBytes=1_000_000, backupCount=3,
                                            encoding="utf-8"))
    logging.basicConfig(level=logging.DEBUG if verbose else logging.INFO,
                        format="%(asctime)s %(levelname)s %(message)s",
                        handlers=handlers, force=True)


def main(argv: list[str] | None = None) -> int:
    cfg, args = load_config(argv)
    for stream in (sys.stdout, sys.stderr):      # console Windows mặc định không phải UTF-8
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass
    setup_logging(args.verbose, args.log_file)
    if args.enroll:
        return enroll(cfg, args.enroll, Path(args.config_path))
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
        from .transport import Client
        client = Client(base_url=cfg.url, timeout=cfg.timeout,
                              headers={"Authorization": f"Bearer {cfg.token}"},
                              verify=cfg.verify_tls)
    run_id = uuid.uuid4().hex[:12]
    log.info("collector %s khởi động: nguồn=%s run=%s backfill=%s", AGENT_VERSION,
             cfg.source, run_id, state["backfill"])
    delay, local_error, reported_ok = 0.0, "", False

    def beat(error: str = "", read_ok: bool = False) -> None:
        if not args.dry_run:
            post(client, "/api/collectors/heartbeat", {
                "agent_version": AGENT_VERSION, "os_name": platform.platform(),
                "error": error, "read_ok": read_ok})

    try:
        while not stop.is_set():
            try:
                beat(local_error)
                local_error = ""
                run_cycle(cfg, source, client, state, state_path, run_id, stop, args.dry_run)
                delay = 0.0
                if not reported_ok:
                    # Báo ngay "đọc + gửi được" để màn hình chờ trên web chuyển bước,
                    # không phải đợi tới heartbeat sau 15 s.
                    beat(read_ok=True)
                    reported_ok = True
            except FatalError as exc:
                log.error("%s", exc)
                return 2
            except Exception as exc:  # noqa: BLE001 — sống sót qua mạng/API/reboot
                code = classify(exc)
                log.warning("lỗi chu kỳ [%s]: %s", code, exc)
                if code in HINTS:
                    log.warning("→ %s", HINTS[code])
                local_error = f"{code}: {type(exc).__name__}: {exc}"[:500]
                delay = min(BACKOFF_MAX, max(BACKOFF_MIN, delay * 2 or BACKOFF_MIN))
                if args.once:
                    # Chạy thử lúc cài: vẫn đưa lỗi lên web để màn hình chờ hiện cách sửa.
                    try:
                        beat(local_error)
                    except Exception:  # noqa: BLE001 — mất mạng thì chỉ in ra cửa sổ lệnh
                        pass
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
