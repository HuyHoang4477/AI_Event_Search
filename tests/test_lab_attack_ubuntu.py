"""Unit tests for the Ubuntu (VMware & WSL2) + Windows live SIEM telemetry lab."""

from __future__ import annotations

import datetime as dt
import json
import pathlib
import re
import subprocess
import sys
from typing import Any

import pytest
import yaml

from app.data import pipeline
from app.data.mapping import spec

ROOT = pathlib.Path(__file__).resolve().parents[1]
LAB_DIR = ROOT / "scripts" / "lab_attack_ubuntu"
if str(LAB_DIR) not in sys.path:
    sys.path.insert(0, str(LAB_DIR))

import net_helpers  # noqa: E402
import run_ubuntu_lab_attack as runner  # noqa: E402
import scenarios  # noqa: E402

APACHE_YAML = ROOT / "mappings" / "sources" / "apache_access.yaml"
SSHD_YAML = ROOT / "mappings" / "sources" / "sshd_auth.yaml"
SETUP_SH = LAB_DIR / "setup_ubuntu_victim.sh"
WIN_PS1 = LAB_DIR / "run_windows_auth_lab.ps1"


# ── 1. RFC 1918 guardrail ──────────────────────────────────────────────────


@pytest.mark.parametrize(
    "valid_ip",
    [
        "10.0.0.1",
        "10.250.46.10",
        "172.16.0.5",
        "172.24.10.20",
        "172.31.255.254",
        "192.168.0.10",
        "192.168.100.128",
    ],
)
def test_validate_lab_target_ip_accepts_rfc1918(valid_ip: str) -> None:
    assert net_helpers.validate_lab_target_ip(valid_ip) == valid_ip


@pytest.mark.parametrize(
    "blocked",
    [
        "",
        "8.8.8.8",
        "1.1.1.1",
        "203.0.113.10",
        "172.15.255.254",
        "172.32.0.1",
        "192.169.1.1",
        "169.254.1.10",
        "224.0.0.1",
        "127.0.0.1",
        "localhost",
        "ubuntu.lab.local",
        "::1",
    ],
)
def test_validate_lab_target_ip_rejects_non_rfc1918(blocked: str) -> None:
    with pytest.raises(ValueError):
        net_helpers.validate_lab_target_ip(blocked)


def test_validate_lab_target_ip_allows_loopback_only_with_flag() -> None:
    assert net_helpers.validate_lab_target_ip("127.0.0.1", allow_loopback=True) == "127.0.0.1"


# ── 2. Phase & scenario resolution ─────────────────────────────────────────


def test_resolve_scenarios_all_phases_and_explicit() -> None:
    all_names = runner.resolve_scenarios("all", None)
    assert len(all_names) == 16
    assert all_names[0] == "baseline"
    assert len([n for n in all_names if n.startswith("t1046_")]) == 5
    assert len([n for n in all_names if n.startswith("t1110_")]) == 5
    assert len([n for n in all_names if n.startswith("t1078_")]) == 5

    assert len(runner.resolve_scenarios("t1046", None)) == 5
    assert len(runner.resolve_scenarios("t1110", None)) == 5
    assert len(runner.resolve_scenarios("t1078", None)) == 5

    explicit = runner.resolve_scenarios("all", "t1046_many_ports,t1078_fail_then_ok,t1046_many_ports")
    assert explicit == ["t1046_many_ports", "t1078_fail_then_ok"]

    with pytest.raises(ValueError):
        runner.resolve_scenarios("unknown_phase", None)
    with pytest.raises(ValueError):
        runner.resolve_scenarios("all", "no_such_scenario")


# ── 3. Full 15-scenario live mocked execution & threshold verification ─────


class _FakeSshClient(net_helpers.SshTelemetryClient):
    def __init__(self, target_ip: str) -> None:
        super().__init__(
            target_ip=target_ip,
            authorized_key=pathlib.Path("fake_authorized_key"),
            dry_run=False,
        )
        self.rejected_calls: list[tuple[str, str | None]] = []
        self.authorized_calls: list[tuple[str, str | None, str]] = []

    def __enter__(self) -> _FakeSshClient:
        self.unregistered_key = pathlib.Path("fake_unregistered_key")
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        self.unregistered_key = None

    def check_rejected_auth(self, username: str, *, source_ip: str | None = None) -> int:
        self.rejected_calls.append((username, source_ip))
        return 255

    def check_authorized_session(
        self,
        username: str,
        *,
        source_ip: str | None = None,
        remote_cmd: str = "whoami; id; sleep 1",
    ) -> int:
        self.authorized_calls.append((username, source_ip, remote_cmd))
        return 0


class _FakeHttpClient(net_helpers.HttpTelemetryClient):
    def __init__(self, target_ip: str, valid_pass: str) -> None:
        super().__init__(target_ip=target_ip, port=8080, dry_run=False)
        self.valid_pass = valid_pass
        self.get_calls: list[str | None] = []
        self.post_calls: list[tuple[str, str, str | None, bool]] = []

    def get_health(self, *, source_ip: str | None = None) -> int:
        self.get_calls.append(source_ip)
        return 200

    def post_login(
        self,
        username: str,
        token: str,
        *,
        source_ip: str | None = None,
        rate_limited: bool = False,
    ) -> int:
        self.post_calls.append((username, token, source_ip, rate_limited))
        if username in scenarios.LAB_USERS and token == self.valid_pass:
            return 200
        return 429 if rate_limited else 401


class _FakeTcpClient(net_helpers.TcpProbeClient):
    def __init__(self) -> None:
        super().__init__(dry_run=False)
        self.calls: list[tuple[str, int, str | None]] = []

    def connect_once(
        self,
        dst_ip: str,
        dst_port: int,
        *,
        source_ip: str | None = None,
    ) -> str:
        net_helpers.validate_lab_target_ip(dst_ip)
        self.calls.append((dst_ip, dst_port, source_ip))
        return "closed"


def test_all_15_scenarios_execute_and_satisfy_aes_thresholds(tmp_path: pathlib.Path) -> None:
    target = "192.168.100.128"
    manifest_file = tmp_path / "manifest.json"
    fake_key = tmp_path / "authorized_key"
    fake_key.write_text("dummy-private-key-placeholder\n", encoding="utf-8")

    # Simulate an elevated multi-IP manager in Linux/WSL2 mode with mocked ip commands.
    def fake_ip_cmd(cmd: list[str]) -> subprocess.CompletedProcess[str]:
        if cmd[:4] == ["ip", "-4", "route", "get"]:
            return subprocess.CompletedProcess(
                cmd, 0, f"{target} dev eth0 src 192.168.100.10 uid 0\n", ""
            )
        if cmd[:4] == ["ip", "-4", "-o", "addr"]:
            return subprocess.CompletedProcess(
                cmd, 0, "2: eth0    inet 192.168.100.10/24 brd 192.168.100.255 scope global eth0\n", ""
            )
        return subprocess.CompletedProcess(cmd, 0, "", "")

    mgr = net_helpers.TempMultiIPManager(
        target_ip=target,
        enabled=True,
        dry_run=False,
        os_name="Linux",
        cmd_runner=fake_ip_cmd,
    )
    ssh = _FakeSshClient(target)
    http = _FakeHttpClient(target, valid_pass="LabVictim@2026!")
    tcp = _FakeTcpClient()

    args = runner.build_parser().parse_args(
        [
            "--target",
            target,
            "--authorized-key",
            str(fake_key),
            "--multi-ip",
            "--baseline-minutes",
            "1",
            "--pace-seconds",
            "0",
            "--manifest",
            str(manifest_file),
        ]
    )

    # Patch time.sleep inside scenarios to avoid real wait during mocked test.
    orig_sleep = scenarios.time.sleep
    scenarios.time.sleep = lambda _s: None
    try:
        manifest = runner.run_suite(
            args,
            multi_ip_mgr=mgr,
            ssh_client=ssh,
            http_client=http,
            tcp_client=tcp,
        )
    finally:
        scenarios.time.sleep = orig_sleep

    assert manifest["scenario_count"] == 16
    assert manifest["multi_ip"]["active"] is True
    assert manifest["multi_ip"]["route_added"] is True
    assert len(manifest["multi_ip"]["secondary_ips"]) == 8
    # Manager must have torn down cleanly after exiting context.
    assert mgr.active is False
    assert mgr.added_ips == []
    assert mgr.route_added is False

    by_name = {s["name"]: s for s in manifest["scenarios"]}
    assert set(by_name.keys()) == set(scenarios.SCENARIO_REGISTRY.keys())
    for name, item in by_name.items():
        assert item["status"] == "ok", f"Scenario {name} had unexpected status: {item}"

    # T1046 thresholds
    assert by_name["t1046_many_ports"]["counts"]["distinct_ports"] == 80
    assert by_name["t1046_many_hosts"]["counts"]["distinct_hosts"] == 24
    assert by_name["t1046_many_hosts"]["counts"]["total_connections"] == 96
    assert by_name["t1046_failed_burst"]["counts"]["total_connections"] == 90
    assert by_name["t1046_volume_spike"]["counts"]["total_connections"] == 180
    assert by_name["t1046_baseline_dev"]["counts"]["unseen_ports"] == 26
    assert 8080 not in scenarios.PORTS_BASELINE_DEV

    # T1110 thresholds
    assert by_name["t1110_single_ip"]["counts"]["ssh_failures"] == 25
    assert by_name["t1110_single_ip"]["counts"]["web_failures"] == 25
    assert by_name["t1110_single_account"]["counts"]["source_ip_count"] == 6
    assert by_name["t1110_single_account"]["counts"]["ssh_failures"] == 24
    assert by_name["t1110_password_spray"]["counts"]["distinct_accounts"] == 12
    assert by_name["t1110_password_spray"]["counts"]["unknown_accounts"] == 8
    assert by_name["t1110_rate_spike"]["counts"]["ssh_failures"] == 40
    assert by_name["t1110_rate_spike"]["counts"]["web_401"] == 20
    assert by_name["t1110_rate_spike"]["counts"]["web_429"] == 20
    assert by_name["t1110_fail_then_success"]["counts"]["ssh_failures"] == 15
    assert by_name["t1110_fail_then_success"]["counts"]["ssh_successes"] == 1
    assert by_name["t1110_fail_then_success"]["counts"]["web_successes"] == 1

    # T1078 thresholds
    assert by_name["t1078_new_ip"]["counts"]["ssh_successes"] == 3
    assert by_name["t1078_new_ip"]["source_ips"] != ["primary"]
    assert by_name["t1078_off_hours"]["counts"]["ssh_successes"] == 3
    assert "off_hours=" in by_name["t1078_off_hours"]["notes"]
    assert by_name["t1078_many_ips"]["counts"]["source_ip_count"] == 5
    assert by_name["t1078_many_ips"]["counts"]["ssh_successes"] == 5
    assert by_name["t1078_activity_burst"]["counts"]["ssh_successes"] == 8
    assert by_name["t1078_fail_then_ok"]["counts"]["ssh_failures"] == 15
    assert by_name["t1078_fail_then_ok"]["counts"]["ssh_successes"] == 5

    # Manifest file written as clean UTF-8 LF JSON
    raw_manifest = manifest_file.read_bytes()
    assert b"\r\n" not in raw_manifest
    parsed_manifest = json.loads(raw_manifest.decode("utf-8"))
    assert parsed_manifest["scenario_count"] == 16


# ── 4. CLI dry-run on VMware & WSL2 IPs ────────────────────────────────────


@pytest.mark.parametrize("target_ip", ["192.168.100.128", "172.24.10.20"])
def test_cli_dry_run_vmware_and_wsl2(target_ip: str, tmp_path: pathlib.Path) -> None:
    manifest_path = tmp_path / f"dry_{target_ip}.json"
    rc = runner.main(
        [
            "--target",
            target_ip,
            "--multi-ip",
            "--dry-run",
            "--manifest",
            str(manifest_path),
        ]
    )
    assert rc == 0
    data = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert data["dry_run"] is True
    assert data["target_ip"] == target_ip
    assert data["scenario_count"] == 16
    assert data["multi_ip"]["active"] is True
    assert data["multi_ip"]["route_added"] is True
    assert len(data["multi_ip"]["secondary_ips"]) == 8
    by_name = {s["name"]: s for s in data["scenarios"]}
    assert by_name["t1110_single_ip"]["counts"]["web_failures"] == 25
    assert by_name["t1110_rate_spike"]["counts"]["web_401"] == 20
    assert by_name["t1110_rate_spike"]["counts"]["web_429"] == 20
    assert by_name["t1110_fail_then_success"]["counts"]["web_failures"] == 15
    assert by_name["t1110_fail_then_success"]["counts"]["web_successes"] == 1


def test_cli_rejects_public_ip_with_exit_code_2() -> None:
    assert runner.main(["--target", "8.8.8.8", "--dry-run"]) == 2


# ── 5. TempMultiIPManager Windows & Linux/WSL2 lifecycle + cleanup ─────────


def test_temp_multi_ip_manager_windows_interface_index_and_cleanup_on_error() -> None:
    commands: list[list[str]] = []

    def fake_ps(cmd: list[str]) -> subprocess.CompletedProcess[str]:
        commands.append(cmd)
        script = cmd[-1]
        if "Find-NetRoute" in script:
            payload = json.dumps(
                {
                    "ip": "172.24.0.1",
                    "prefix": 20,
                    "ifIndex": "42",
                    "alias": "vEthernet (WSL (Hyper-V firewall))",
                    "existing": ["172.24.0.1"],
                }
            )
            return subprocess.CompletedProcess(cmd, 0, payload, "")
        return subprocess.CompletedProcess(cmd, 0, "", "")

    mgr = net_helpers.TempMultiIPManager(
        target_ip="172.24.10.20",
        enabled=True,
        dry_run=False,
        pool_size=4,
        os_name="Windows",
        cmd_runner=fake_ps,
    )

    with pytest.raises(RuntimeError, match="boom"):
        with mgr:
            assert mgr.active is True
            assert mgr.interface_ref == "42"
            assert mgr.interface_alias == "vEthernet (WSL (Hyper-V firewall))"
            assert len(mgr.added_ips) == 4
            assert mgr.route_added is True
            raise RuntimeError("boom")

    assert mgr.active is False
    assert mgr.added_ips == []
    assert mgr.route_added is False

    joined = "\n".join(c[-1] for c in commands)
    assert "New-NetIPAddress -InterfaceIndex 42" in joined
    assert "New-NetRoute -DestinationPrefix '10.250.46.0/24' -InterfaceIndex 42" in joined
    assert "Remove-NetRoute -DestinationPrefix '10.250.46.0/24' -InterfaceIndex 42" in joined
    assert joined.count("Remove-NetIPAddress -InterfaceIndex 42") == 4


def test_temp_multi_ip_manager_linux_wsl2_cleanup_on_error() -> None:
    commands: list[list[str]] = []

    def fake_ip(cmd: list[str]) -> subprocess.CompletedProcess[str]:
        commands.append(cmd)
        if cmd[:4] == ["ip", "-4", "route", "get"]:
            return subprocess.CompletedProcess(
                cmd, 0, "192.168.100.128 dev eth0 src 192.168.100.20 uid 0\n", ""
            )
        if cmd[:4] == ["ip", "-4", "-o", "addr"]:
            return subprocess.CompletedProcess(
                cmd, 0, "2: eth0 inet 192.168.100.20/24 brd 192.168.100.255 scope global eth0\n", ""
            )
        return subprocess.CompletedProcess(cmd, 0, "", "")

    mgr = net_helpers.TempMultiIPManager(
        target_ip="192.168.100.128",
        enabled=True,
        dry_run=False,
        pool_size=3,
        os_name="Linux",
        cmd_runner=fake_ip,
    )

    with pytest.raises(KeyboardInterrupt):
        with mgr:
            assert mgr.active is True
            assert len(mgr.added_ips) == 3
            assert mgr.route_added is True
            raise KeyboardInterrupt()

    assert mgr.active is False
    assert mgr.added_ips == []
    assert mgr.route_added is False
    assert sum(1 for c in commands if c[:3] == ["ip", "addr", "add"]) == 3
    assert sum(1 for c in commands if c[:3] == ["ip", "addr", "del"]) == 3
    assert any(c[:3] == ["ip", "route", "replace"] for c in commands)
    assert any(c[:3] == ["ip", "route", "del"] for c in commands)


def test_temp_multi_ip_manager_degrades_gracefully_without_admin() -> None:
    def fail_ps(cmd: list[str]) -> subprocess.CompletedProcess[str]:
        if "Find-NetRoute" in cmd[-1]:
            payload = json.dumps(
                {
                    "ip": "192.168.100.10",
                    "prefix": 24,
                    "ifIndex": "12",
                    "alias": "VMware Network Adapter VMnet8",
                    "existing": ["192.168.100.10"],
                }
            )
            return subprocess.CompletedProcess(cmd, 0, payload, "")
        return subprocess.CompletedProcess(cmd, 1, "", "Access is denied")

    mgr = net_helpers.TempMultiIPManager(
        target_ip="192.168.100.128",
        enabled=True,
        dry_run=False,
        os_name="Windows",
        cmd_runner=fail_ps,
    )
    with mgr:
        assert mgr.active is False
        assert mgr.added_ips == []
        assert mgr.source_ip_at(0) is None
        assert mgr.fallback_reason and "privileges" in mgr.fallback_reason


# ── 6. SshTelemetryClient security & ephemeral key cleanup ─────────────────


def test_ssh_client_enforces_batch_pubkey_only_and_cleans_ephemeral_key() -> None:
    created_paths: list[pathlib.Path] = []

    def fake_keygen(cmd: list[str]) -> subprocess.CompletedProcess[str]:
        if cmd[0] == "ssh-keygen":
            out = pathlib.Path(cmd[cmd.index("-f") + 1])
            out.write_text("ephemeral-priv\n", encoding="utf-8")
            out.with_suffix(".pub").write_text("ssh-ed25519 AAAA test\n", encoding="utf-8")
            created_paths.append(out)
            return subprocess.CompletedProcess(cmd, 0, "", "")
        return subprocess.CompletedProcess(cmd, 255, "", "Permission denied (publickey).")

    client = net_helpers.SshTelemetryClient(
        target_ip="192.168.100.128",
        cmd_runner=fake_keygen,
    )

    with pytest.raises(RuntimeError):
        with client:
            assert client.unregistered_key is not None
            assert client.unregistered_key.exists()
            cmd = client.build_command(
                "lab_victim",
                identity_file=client.unregistered_key,
                source_ip="192.168.100.240",
            )
            assert "BatchMode=yes" in cmd
            assert "PasswordAuthentication=no" in cmd
            assert "KbdInteractiveAuthentication=no" in cmd
            assert "PreferredAuthentications=publickey" in cmd
            assert "IdentitiesOnly=yes" in cmd
            assert "-b" in cmd and "192.168.100.240" in cmd
            raise RuntimeError("abort")

    assert client.unregistered_key is None
    assert created_paths and not created_paths[0].exists()


# ── 7. Static checks on setup_ubuntu_victim.sh & 100% YAML mapping checks ──


def test_setup_ubuntu_victim_sh_static_and_apache_mapping_100pct() -> None:
    raw = SETUP_SH.read_bytes()
    assert not raw.startswith(b"\xef\xbb\xbf")
    assert b"\r\n" not in raw, "setup_ubuntu_victim.sh must use LF line endings for Linux/WSL2"

    text = raw.decode("utf-8")
    for required in (
        "detect_env()",
        "ensure_wsl_systemd()",
        "systemd=true",
        "redef ignore_checksums = T;",
        "LogLevel VERBOSE",
        "Match User lab_*",
        "PasswordAuthentication no",
        "PubkeyAuthentication yes",
        "usermod -p '*'",
        'gpasswd -d "$u" sudo',
        "--pubkey-file",
        "--cleanup",
        'MULTI_DST_PREFIX="10.250.46"',
    ):
        assert required in text, f"Missing expected clause in setup_ubuntu_victim.sh: {required}"

    # Extract embedded aes-lab-web server.py and execute its formatter directly.
    m = re.search(r"cat > \"\$\{WEB_DIR\}/server\.py\" <<'PYEOF'\n(.*?)\nPYEOF", text, re.S)
    assert m is not None, "Embedded server.py block not found in setup_ubuntu_victim.sh"
    ns: dict[str, Any] = {}
    exec(compile(m.group(1), "aes_lab_web_server.py", "exec"), ns)  # noqa: S102
    fmt = ns["format_apache_combined"]

    now = dt.datetime(2026, 4, 15, 14, 30, 0, tzinfo=dt.timezone.utc)
    sample_lines = [
        fmt("192.168.100.10", "-", "GET", "/", 200, 39, "-", "aes-lab-telemetry/1.0", now),
        fmt(
            "192.168.100.240",
            "-",
            "POST",
            "/api/auth/login?user=lab_victim",
            401,
            56,
            "http://192.168.100.128:8080/login",
            "aes-lab-telemetry/1.0",
            now,
        ),
        fmt(
            "192.168.100.240",
            "-",
            "POST",
            "/api/auth/login?user=lab_victim",
            429,
            56,
            "http://192.168.100.128:8080/login",
            "aes-lab-telemetry/1.0",
            now,
        ),
        fmt(
            "192.168.100.240",
            "lab_victim",
            "POST",
            "/api/auth/login?user=lab_victim",
            200,
            23,
            "http://192.168.100.128:8080/login",
            "aes-lab-telemetry/1.0",
            now,
        ),
    ]

    apache_rule = spec.MappingRule.model_validate(
        yaml.safe_load(APACHE_YAML.read_text(encoding="utf-8"))
    )
    rows, unparsed, _ = pipeline.map_rows(apache_rule, sample_lines, "acme")
    assert unparsed == []
    assert len(rows) == 4
    assert [r["http_response_status_code"] for r in rows] == [200, 401, 429, 200]
    assert [r["event_outcome"] for r in rows] == ["success", "failure", "failure", "success"]
    assert rows[1]["url_path"].startswith("/api/auth/login")
    assert "user=lab_victim" in rows[1]["url_path"] or rows[1].get("url_query") == "user=lab_victim"
    assert rows[1]["source_ip"] == "192.168.100.240"


def test_sshd_auth_mapping_parses_verbose_publickey_and_invalid_user_logs() -> None:
    sshd_rule = spec.MappingRule.model_validate(
        yaml.safe_load(SSHD_YAML.read_text(encoding="utf-8"))
    )
    sample_lines = [
        "2026-04-15T14:30:01Z ubuntu-lab sshd[2101]: Failed publickey for lab_victim from 192.168.100.240 port 51234 ssh2: ED25519 SHA256:dummyhash",
        "2026-04-15T14:30:02Z ubuntu-lab sshd[2102]: Invalid user lab_unknown_01 from 192.168.100.240 port 51235",
        "2026-04-15T14:30:03Z ubuntu-lab sshd[2102]: Failed publickey for invalid user lab_unknown_01 from 192.168.100.240 port 51235 ssh2: ED25519 SHA256:dummyhash",
        "2026-04-15T14:30:05Z ubuntu-lab sshd[2103]: Accepted publickey for lab_victim from 192.168.100.240 port 51236 ssh2: ED25519 SHA256:authorizedhash",
    ]
    rows, unparsed, _ = pipeline.map_rows(sshd_rule, sample_lines, "acme")
    assert unparsed == []
    assert len(rows) == 4
    assert [r["event_outcome"] for r in rows] == ["failure", "failure", "failure", "success"]
    assert rows[0]["user_name"] == "lab_victim"
    assert rows[0]["auth_failure_reason"] == "bad_password"
    assert rows[1]["user_name"] == "lab_unknown_01"
    assert rows[1]["auth_failure_reason"] == "unknown_user"
    assert rows[2]["auth_failure_reason"] == "unknown_user"
    assert rows[3]["user_name"] == "lab_victim"


def test_windows_auth_lab_ps1_static_guardrails() -> None:
    text = WIN_PS1.read_text(encoding="utf-8")
    for required in (
        "Test-AllowedLabTarget",
        "lab_win_victim",
        "lab_win_target",
        "lab_win_alice",
        "lab_win_bob",
        "lab_win_burst",
        "net localgroup Administrators",
        "-DryRun",
        "-Cleanup",
        "-Scenario",
        "t1110_single_ip",
        "t1110_single_account",
        "t1110_password_spray",
        "t1110_rate_spike",
        "t1110_fail_then_success",
        "t1078_baseline_valid",
        "t1078_off_hours_check",
        "t1078_activity_burst",
        "t1078_fail_then_ok",
    ):
        assert required in text, f"Missing expected content in run_windows_auth_lab.ps1: {required}"
