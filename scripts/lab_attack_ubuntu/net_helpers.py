#!/usr/bin/env python3
"""Cross-platform network & telemetry helpers for isolated RFC 1918 SIEM lab tests.

Provides:
- RFC 1918 private IPv4 target validation (rejects public IPs and hostnames).
- Temporary secondary IP & static route management on Windows (NetTCPIP by
  InterfaceIndex) and Linux/WSL2 (`ip addr` / `ip route`) with guaranteed teardown.
- Key-based OpenSSH (`BatchMode=yes`, `PasswordAuthentication=no`) session helper.
- Local HTTP telemetry helper and bounded TCP connectivity helper.
"""
from __future__ import annotations

import http.client
import ipaddress
import json
import os
import platform
import shutil
import socket
import subprocess
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

RFC1918_NETWORKS = (
    ipaddress.IPv4Network("10.0.0.0/8"),
    ipaddress.IPv4Network("172.16.0.0/12"),
    ipaddress.IPv4Network("192.168.0.0/16"),
)

MULTI_DST_PREFIX = "10.250.46"
MULTI_DST_CIDR = "10.250.46.0/24"
MULTI_DST_HOSTS = tuple(f"{MULTI_DST_PREFIX}.{i}" for i in range(10, 34))


def validate_lab_target_ip(target: str, *, allow_loopback: bool = False) -> str:
    """Validate that *target* is an RFC 1918 private IPv4 literal (no DNS, no public IPs)."""
    raw = (target or "").strip()
    if not raw:
        raise ValueError("Target IP must not be empty.")
    try:
        addr = ipaddress.IPv4Address(raw)
    except ipaddress.AddressValueError as exc:
        raise ValueError(
            f"Target '{raw}' is not a valid IPv4 literal. Hostnames and IPv6 are not allowed."
        ) from exc

    if addr.is_loopback:
        if allow_loopback:
            return str(addr)
        raise ValueError(
            f"Loopback target '{raw}' is disabled by default; pass --allow-loopback explicitly for local-only tests."
        )

    if any(addr in net for net in RFC1918_NETWORKS):
        return str(addr)

    raise ValueError(
        f"Target '{raw}' is outside RFC 1918 private ranges (10/8, 172.16/12, 192.168/16). "
        "Lab telemetry validation is strictly restricted to private lab networks."
    )


def _select_unused_subnet_ips(
    primary_ip: str,
    prefix_len: int,
    target_ip: str,
    count: int = 8,
    exclude: set[str] | None = None,
) -> list[str]:
    """Pick deterministic free host IPs from the high end of the local subnet."""
    iface = ipaddress.IPv4Interface(f"{primary_ip}/{prefix_len}")
    net = iface.network
    used = {primary_ip, target_ip, str(net.network_address), str(net.broadcast_address)}
    if exclude:
        used.update(exclude)

    candidates: list[str] = []
    # Prefer upper host range (.240 down to .200) to avoid typical DHCP leases.
    start_host = max(int(net.network_address) + 2, int(net.broadcast_address) - 15)
    end_host = max(int(net.network_address) + 2, int(net.broadcast_address) - 60)
    for ip_int in range(start_host, end_host - 1, -1):
        cand = str(ipaddress.IPv4Address(ip_int))
        if cand not in used:
            candidates.append(cand)
            if len(candidates) >= count:
                return candidates

    # Fallback scan through usable hosts for smaller subnets (e.g. /27, /28)
    for host in net.hosts():
        cand = str(host)
        if cand not in used and cand not in candidates:
            candidates.append(cand)
            if len(candidates) >= count:
                break
    return candidates


CommandRunner = Callable[[list[str]], subprocess.CompletedProcess[str]]


def _default_run_cmd(cmd: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        timeout=20,
        check=False,
    )


@dataclass
class TempMultiIPManager:
    """Manage temporary secondary source IPs and a lab /24 route with guaranteed cleanup.

    Supports both Windows (PowerShell NetTCPIP by InterfaceIndex so interface names
    like `vEthernet (WSL (Hyper-V firewall))` work reliably) and Linux/WSL2 (`ip`).
    """

    target_ip: str
    enabled: bool = False
    dry_run: bool = False
    pool_size: int = 8
    multi_dst_cidr: str = MULTI_DST_CIDR
    os_name: str = field(default_factory=platform.system)
    cmd_runner: CommandRunner = field(default=_default_run_cmd)

    primary_ip: str | None = None
    prefix_len: int = 24
    interface_ref: str | None = None  # InterfaceIndex (str) on Windows, iface name on Linux
    interface_alias: str | None = None
    added_ips: list[str] = field(default_factory=list)
    route_added: bool = False
    active: bool = False
    fallback_reason: str | None = None

    def _is_windows(self) -> bool:
        return self.os_name.lower().startswith("win")

    def _discover_route_windows(self) -> tuple[str, int, str, str, set[str]]:
        ps = (
            f"$r = Find-NetRoute -RemoteIPAddress '{self.target_ip}'; "
            "$ifIdx = $r[0].InterfaceIndex; "
            "$existing = @(Get-NetIPAddress -InterfaceIndex $ifIdx -AddressFamily IPv4 "
            "| Select-Object -ExpandProperty IPAddress); "
            "@{ ip=$r[0].IPAddress; prefix=[int]$r[0].PrefixLength; "
            "ifIndex=[string]$ifIdx; alias=[string]$r[0].InterfaceAlias; "
            "existing=$existing } | ConvertTo-Json -Compress"
        )
        res = self.cmd_runner(["powershell", "-NoProfile", "-Command", ps])
        if res.returncode != 0 or not res.stdout.strip():
            raise RuntimeError(res.stderr.strip() or "Find-NetRoute failed")
        data = json.loads(res.stdout.strip())
        existing = data.get("existing") or []
        if isinstance(existing, str):
            existing = [existing]
        return (
            str(data["ip"]),
            int(data.get("prefix") or 24),
            str(data["ifIndex"]),
            str(data.get("alias") or ""),
            set(str(x) for x in existing),
        )

    def _discover_route_linux(self) -> tuple[str, int, str, str, set[str]]:
        res = self.cmd_runner(["ip", "-4", "route", "get", self.target_ip])
        if res.returncode != 0 or not res.stdout.strip():
            raise RuntimeError(res.stderr.strip() or "ip route get failed")
        tokens = res.stdout.strip().split()
        iface = ""
        src_ip = ""
        for idx, tok in enumerate(tokens):
            if tok == "dev" and idx + 1 < len(tokens):
                iface = tokens[idx + 1]
            elif tok == "src" and idx + 1 < len(tokens):
                src_ip = tokens[idx + 1]
        if not iface or not src_ip:
            raise RuntimeError(f"Could not parse dev/src from: {res.stdout.strip()}")

        addr_res = self.cmd_runner(["ip", "-4", "-o", "addr", "show", "dev", iface])
        prefix = 24
        existing: set[str] = set()
        if addr_res.returncode == 0:
            for line in addr_res.stdout.splitlines():
                parts = line.split()
                if "inet" in parts:
                    cidr = parts[parts.index("inet") + 1]
                    ip_part, _, plen = cidr.partition("/")
                    existing.add(ip_part)
                    if ip_part == src_ip and plen.isdigit():
                        prefix = int(plen)
        return src_ip, prefix, iface, iface, existing

    def _add_ip_windows(self, ip_addr: str) -> bool:
        ps = (
            f"New-NetIPAddress -InterfaceIndex {self.interface_ref} "
            f"-IPAddress '{ip_addr}' -PrefixLength {self.prefix_len} "
            "-SkipAsSource $true -ErrorAction Stop | Out-Null"
        )
        res = self.cmd_runner(["powershell", "-NoProfile", "-Command", ps])
        return res.returncode == 0

    def _remove_ip_windows(self, ip_addr: str) -> None:
        ps = (
            f"Remove-NetIPAddress -InterfaceIndex {self.interface_ref} "
            f"-IPAddress '{ip_addr}' -Confirm:$false -ErrorAction SilentlyContinue"
        )
        self.cmd_runner(["powershell", "-NoProfile", "-Command", ps])

    def _add_route_windows(self) -> bool:
        ps = (
            f"New-NetRoute -DestinationPrefix '{self.multi_dst_cidr}' "
            f"-InterfaceIndex {self.interface_ref} -NextHop '{self.target_ip}' "
            "-PolicyStore ActiveStore -ErrorAction Stop | Out-Null"
        )
        res = self.cmd_runner(["powershell", "-NoProfile", "-Command", ps])
        return res.returncode == 0

    def _remove_route_windows(self) -> None:
        ps = (
            f"Remove-NetRoute -DestinationPrefix '{self.multi_dst_cidr}' "
            f"-InterfaceIndex {self.interface_ref} -NextHop '{self.target_ip}' "
            "-Confirm:$false -ErrorAction SilentlyContinue"
        )
        self.cmd_runner(["powershell", "-NoProfile", "-Command", ps])

    def _add_ip_linux(self, ip_addr: str) -> bool:
        res = self.cmd_runner(
            ["ip", "addr", "add", f"{ip_addr}/{self.prefix_len}", "dev", str(self.interface_ref)]
        )
        return res.returncode == 0

    def _remove_ip_linux(self, ip_addr: str) -> None:
        self.cmd_runner(
            ["ip", "addr", "del", f"{ip_addr}/{self.prefix_len}", "dev", str(self.interface_ref)]
        )

    def _add_route_linux(self) -> bool:
        res = self.cmd_runner(
            [
                "ip",
                "route",
                "replace",
                self.multi_dst_cidr,
                "via",
                self.target_ip,
                "dev",
                str(self.interface_ref),
            ]
        )
        return res.returncode == 0

    def _remove_route_linux(self) -> None:
        self.cmd_runner(
            [
                "ip",
                "route",
                "del",
                self.multi_dst_cidr,
                "via",
                self.target_ip,
                "dev",
                str(self.interface_ref),
            ]
        )

    def setup(self) -> None:
        """Provision temporary source IPs and route, or degrade cleanly to single-IP mode."""
        if not self.enabled:
            return

        if self.dry_run:
            # Synthesize deterministic preview IPs inside the target's /24 subnet.
            net = ipaddress.IPv4Interface(f"{self.target_ip}/24").network
            self.primary_ip = str(next(net.hosts()))
            self.prefix_len = 24
            self.interface_ref = "dry-run"
            self.interface_alias = "dry-run"
            self.added_ips = _select_unused_subnet_ips(
                self.primary_ip, self.prefix_len, self.target_ip, count=self.pool_size
            )
            self.route_added = True
            self.active = True
            return

        try:
            if self._is_windows():
                primary, plen, if_ref, alias, existing = self._discover_route_windows()
            else:
                primary, plen, if_ref, alias, existing = self._discover_route_linux()
        except Exception as exc:
            self.fallback_reason = f"route discovery unavailable ({exc}); continuing in single-IP mode"
            return

        self.primary_ip = primary
        self.prefix_len = plen
        self.interface_ref = if_ref
        self.interface_alias = alias

        candidates = _select_unused_subnet_ips(
            primary, plen, self.target_ip, count=self.pool_size, exclude=existing
        )
        for cand in candidates:
            ok = self._add_ip_windows(cand) if self._is_windows() else self._add_ip_linux(cand)
            if ok:
                self.added_ips.append(cand)
            else:
                break

        self.route_added = (
            self._add_route_windows() if self._is_windows() else self._add_route_linux()
        )
        if self.added_ips or self.route_added:
            self.active = True
            if self._is_windows() and self.added_ips and self.cmd_runner is _default_run_cmd:
                # Wait briefly for Windows DAD to transition newly added secondary IPs
                # (especially the last ones like .234/.233) from Tentative to Preferred.
                time.sleep(3.0)
        else:
            self.fallback_reason = (
                "insufficient privileges to add secondary IPs/routes "
                "(run elevated PowerShell Admin or sudo on Linux/WSL2); continuing in single-IP mode"
            )

    def teardown(self) -> None:
        """Remove every temporary IP and static route provisioned by this manager."""
        if self.dry_run or not self.interface_ref:
            self.added_ips.clear()
            self.route_added = False
            self.active = False
            return

        if self.route_added:
            try:
                if self._is_windows():
                    self._remove_route_windows()
                else:
                    self._remove_route_linux()
            finally:
                self.route_added = False

        for ip_addr in reversed(list(self.added_ips)):
            try:
                if self._is_windows():
                    self._remove_ip_windows(ip_addr)
                else:
                    self._remove_ip_linux(ip_addr)
            except Exception:
                pass
        self.added_ips.clear()
        self.active = False

    def __enter__(self) -> TempMultiIPManager:
        self.setup()
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        self.teardown()

    def source_ip_at(self, index: int) -> str | None:
        """Return a secondary source IP from the pool, or None to use OS default."""
        if not self.added_ips:
            return None
        return self.added_ips[index % len(self.added_ips)]

    def source_ip_pool(self, desired: int) -> list[str | None]:
        """Return *desired* source IPs (cycles secondary pool or falls back to [None])."""
        if not self.added_ips:
            return [None] * desired
        return [self.added_ips[i % len(self.added_ips)] for i in range(desired)]


@dataclass
class SshTelemetryClient:
    """Strictly key-based OpenSSH client for SIEM auth-log validation.

    Uses `BatchMode=yes` and `PasswordAuthentication=no` exclusively:
    - Authorized events authenticate with `--authorized-key` (paired with `--pubkey-file`
      on the Ubuntu lab VM/WSL2 host) and execute a benign telemetry command (`whoami; id`).
    - Rejected auth events authenticate with an ephemeral throwaway keypair that is
      never authorized on the lab host and is deleted unconditionally on exit.
    """

    target_ip: str
    port: int = 22
    authorized_key: Path | None = None
    dry_run: bool = False
    connect_timeout: int = 5
    cmd_runner: CommandRunner = field(default=_default_run_cmd)

    _temp_dir: tempfile.TemporaryDirectory[str] | None = field(default=None, init=False, repr=False)
    unregistered_key: Path | None = field(default=None, init=False)

    def __enter__(self) -> SshTelemetryClient:
        if self.dry_run:
            self.unregistered_key = Path("<ephemeral-unregistered-key>")
            return self
        self._temp_dir = tempfile.TemporaryDirectory(prefix="aes_lab_ssh_")
        key_path = Path(self._temp_dir.name) / "unregistered_ed25519"
        res = self.cmd_runner(
            ["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", str(key_path)]
        )
        if res.returncode != 0:
            self.cleanup()
            raise RuntimeError(
                f"Failed to generate ephemeral test keypair with ssh-keygen: {res.stderr.strip()}"
            )
        self.unregistered_key = key_path
        return self

    def cleanup(self) -> None:
        if self._temp_dir is not None:
            self._temp_dir.cleanup()
            self._temp_dir = None
        self.unregistered_key = None

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        self.cleanup()

    def build_command(
        self,
        username: str,
        *,
        identity_file: Path,
        source_ip: str | None = None,
        remote_cmd: str = "whoami; id; sleep 1",
    ) -> list[str]:
        null_hosts = "NUL" if platform.system().lower().startswith("win") else "/dev/null"
        cmd = [
            "ssh",
            "-o",
            "BatchMode=yes",
            "-o",
            "PasswordAuthentication=no",
            "-o",
            "KbdInteractiveAuthentication=no",
            "-o",
            "PreferredAuthentications=publickey",
            "-o",
            "IdentitiesOnly=yes",
            "-o",
            "StrictHostKeyChecking=no",
            "-o",
            f"UserKnownHostsFile={null_hosts}",
            "-o",
            f"ConnectTimeout={self.connect_timeout}",
            "-p",
            str(self.port),
            "-i",
            str(identity_file),
        ]
        if source_ip:
            cmd.extend(["-b", source_ip])
        cmd.append(f"{username}@{self.target_ip}")
        cmd.append(remote_cmd)
        return cmd

    def check_rejected_auth(self, username: str, *, source_ip: str | None = None) -> int:
        """Send one rejected publickey check so sshd logs Failed/Invalid user telemetry."""
        if self.dry_run:
            return 255
        if not self.unregistered_key:
            raise RuntimeError("SshTelemetryClient must be used as a context manager.")
        cmd = self.build_command(
            username,
            identity_file=self.unregistered_key,
            source_ip=source_ip,
            remote_cmd="true",
        )
        res = self.cmd_runner(cmd)
        return res.returncode

    def check_authorized_session(
        self,
        username: str,
        *,
        source_ip: str | None = None,
        remote_cmd: str = "whoami; id; sleep 1",
    ) -> int:
        """Open one authorized SSH session so sshd logs Accepted publickey and Zeek logs SF."""
        if self.dry_run:
            return 0
        if not self.authorized_key:
            raise RuntimeError(
                "Authorized SSH sessions require --authorized-key <path> matching --pubkey-file on Ubuntu."
            )
        cmd = self.build_command(
            username,
            identity_file=self.authorized_key,
            source_ip=source_ip,
            remote_cmd=remote_cmd,
        )
        res = self.cmd_runner(cmd)
        return res.returncode


@dataclass
class HttpTelemetryClient:
    """HTTP client targeting the local `aes-lab-web` Apache Combined Log server."""

    target_ip: str
    port: int = 8080
    dry_run: bool = False
    timeout: float = 4.0
    valid_token: str | None = None

    def get_health(self, *, source_ip: str | None = None) -> int:
        if self.dry_run:
            return 200
        src = (source_ip, 0) if source_ip else None
        conn = http.client.HTTPConnection(
            self.target_ip, self.port, timeout=self.timeout, source_address=src
        )
        try:
            conn.request("GET", "/", headers={"User-Agent": "aes-lab-telemetry/1.0"})
            resp = conn.getresponse()
            resp.read()
            return int(resp.status)
        except OSError:
            return 0
        finally:
            conn.close()

    def post_login(
        self,
        username: str,
        token: str,
        *,
        source_ip: str | None = None,
        rate_limited: bool = False,
    ) -> int:
        if self.dry_run:
            if rate_limited:
                return 429
            return 200 if (self.valid_token is not None and token == self.valid_token) else 401
        src = (source_ip, 0) if source_ip else None
        body = json.dumps({"user": username, "password": token}).encode("utf-8")
        headers = {
            "Content-Type": "application/json",
            "User-Agent": "aes-lab-telemetry/1.0",
            "Referer": f"http://{self.target_ip}:{self.port}/login",
        }
        if rate_limited:
            headers["X-Lab-RateLimit"] = "1"
        conn = http.client.HTTPConnection(
            self.target_ip, self.port, timeout=self.timeout, source_address=src
        )
        try:
            conn.request("POST", "/api/auth/login", body=body, headers=headers)
            resp = conn.getresponse()
            resp.read()
            return int(resp.status)
        except OSError:
            return 0
        finally:
            conn.close()


@dataclass
class TcpProbeClient:
    """Bounded TCP connectivity checker for Zeek `conn.log` telemetry validation."""

    dry_run: bool = False
    timeout: float = 0.45
    allow_loopback: bool = False

    def connect_once(
        self,
        dst_ip: str,
        dst_port: int,
        *,
        source_ip: str | None = None,
    ) -> str:
        """Attempt one TCP handshake to an RFC 1918 lab destination and return state label."""
        validate_lab_target_ip(dst_ip, allow_loopback=self.allow_loopback)
        if self.dry_run:
            return "dry_run"
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.settimeout(self.timeout)
        try:
            if source_ip:
                sock.bind((source_ip, 0))
            err = sock.connect_ex((dst_ip, dst_port))
            if err == 0:
                return "open"
            return "closed"
        except TimeoutError:
            return "timeout"
        except OSError:
            return "error"
        finally:
            sock.close()


def check_ssh_tools_available() -> tuple[bool, list[str]]:
    """Verify `ssh` and `ssh-keygen` binaries are present on PATH."""
    missing = [tool for tool in ("ssh", "ssh-keygen") if shutil.which(tool) is None]
    return (len(missing) == 0, missing)
