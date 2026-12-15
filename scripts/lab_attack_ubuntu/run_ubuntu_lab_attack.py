#!/usr/bin/env python3
"""CLI runner for isolated Ubuntu (VMware / WSL2) SIEM telemetry validation.

Exercises all 15 behavioral indicators across MITRE T1046, T1110, and T1078
against an RFC 1918 lab host prepared by `setup_ubuntu_victim.sh`.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import platform
import signal
import sys
from pathlib import Path
from typing import Any, Sequence

# Allow execution either as `python scripts/lab_attack_ubuntu/run_ubuntu_lab_attack.py`
# or via import from unit tests.
_SCRIPT_DIR = Path(__file__).resolve().parent
if str(_SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPT_DIR))

from net_helpers import (  # noqa: E402
    HttpTelemetryClient,
    SshTelemetryClient,
    TcpProbeClient,
    TempMultiIPManager,
    check_ssh_tools_available,
    validate_lab_target_ip,
)
from scenarios import (  # noqa: E402
    PHASE_SCENARIOS,
    SCENARIO_REGISTRY,
    RunContext,
    ScenarioResult,
)


def resolve_scenarios(phases_csv: str, scenarios_csv: str | None) -> list[str]:
    """Resolve ordered, deduplicated scenario names from `--phases` or `--scenarios`."""
    chosen: list[str] = []
    if scenarios_csv:
        for raw in scenarios_csv.split(","):
            name = raw.strip()
            if not name:
                continue
            if name not in SCENARIO_REGISTRY:
                valid = ", ".join(SCENARIO_REGISTRY.keys())
                raise ValueError(f"Unknown scenario '{name}'. Valid options: {valid}")
            if name not in chosen:
                chosen.append(name)
        if not chosen:
            raise ValueError("--scenarios must contain at least one valid scenario name.")
        return chosen

    phase_tokens = [p.strip().lower() for p in phases_csv.split(",") if p.strip()]
    if not phase_tokens or "all" in phase_tokens:
        phase_tokens = ["baseline", "t1046", "t1110", "t1078"]

    for phase in phase_tokens:
        if phase not in PHASE_SCENARIOS:
            valid = ", ".join(["all", *PHASE_SCENARIOS.keys()])
            raise ValueError(f"Unknown phase '{phase}'. Valid options: {valid}")
        for name in PHASE_SCENARIOS[phase]:
            if name not in chosen:
                chosen.append(name)
    return chosen


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Run isolated RFC-1918 SIEM telemetry validation against Ubuntu VMware or WSL2."
    )
    parser.add_argument(
        "--target",
        required=True,
        help="RFC 1918 IPv4 address of the Ubuntu VMware or WSL2 lab host.",
    )
    parser.add_argument(
        "--authorized-key",
        type=Path,
        default=None,
        help="Path to SSH private key paired with --pubkey-file on Ubuntu (needed for T1078 valid logins).",
    )
    parser.add_argument(
        "--phases",
        default="all",
        help="Comma-separated phases: all, baseline, t1046, t1110, t1078 (default: all).",
    )
    parser.add_argument(
        "--scenarios",
        default=None,
        help="Explicit comma-separated scenario names (overrides --phases).",
    )
    parser.add_argument(
        "--multi-ip",
        action="store_true",
        help="Temporarily bind 8 secondary IPs + lab route 10.250.46.0/24 (auto-cleaned on exit).",
    )
    parser.add_argument(
        "--baseline-minutes",
        type=int,
        default=3,
        help="Minutes of normal HTTP :8080 baseline before anomaly scenarios (default: 3).",
    )
    parser.add_argument("--ssh-port", type=int, default=22, help="Target SSH port (default: 22).")
    parser.add_argument(
        "--web-port",
        type=int,
        default=8080,
        help="Target aes-lab-web HTTP port (default: 8080).",
    )
    parser.add_argument(
        "--lab-pass",
        default="LabVictim@2026!",
        help="Shared secret for local aes-lab-web HTTP /api/auth/login success check.",
    )
    parser.add_argument(
        "--timezone",
        default="Asia/Ho_Chi_Minh",
        help="Timezone used for T1078 off-hours status note (default: Asia/Ho_Chi_Minh).",
    )
    parser.add_argument(
        "--pace-seconds",
        type=float,
        default=0.05,
        help="Delay in seconds between TCP checks (default: 0.05).",
    )
    parser.add_argument(
        "--allow-loopback",
        action="store_true",
        help="Explicitly allow 127.0.0.1 for local-only testing.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Preview all selected scenarios without sending packets or changing OS network config.",
    )
    parser.add_argument(
        "--manifest",
        type=Path,
        default=None,
        help="Optional path to save the structured JSON execution manifest.",
    )
    return parser


def run_suite(
    args: argparse.Namespace,
    *,
    multi_ip_mgr: TempMultiIPManager | None = None,
    ssh_client: SshTelemetryClient | None = None,
    http_client: HttpTelemetryClient | None = None,
    tcp_client: TcpProbeClient | None = None,
) -> dict[str, Any]:
    """Execute the configured scenarios and return a JSON-serializable manifest."""
    target_ip = validate_lab_target_ip(args.target, allow_loopback=args.allow_loopback)
    selected = resolve_scenarios(args.phases, args.scenarios)

    if not args.dry_run and ssh_client is None:
        has_ssh, missing = check_ssh_tools_available()
        needs_ssh = any(
            name == "baseline" or name.startswith(("t1110_", "t1078_")) for name in selected
        )
        if needs_ssh and not has_ssh:
            raise RuntimeError(
                f"OpenSSH tools missing from PATH: {', '.join(missing)}. "
                "Install OpenSSH Client or run with --dry-run."
            )

    if args.authorized_key is not None and not args.dry_run and not args.authorized_key.exists():
        raise FileNotFoundError(f"Authorized key file not found: {args.authorized_key}")

    mgr = multi_ip_mgr or TempMultiIPManager(
        target_ip=target_ip,
        enabled=bool(args.multi_ip),
        dry_run=bool(args.dry_run),
    )
    ssh = ssh_client or SshTelemetryClient(
        target_ip=target_ip,
        port=args.ssh_port,
        authorized_key=args.authorized_key,
        dry_run=bool(args.dry_run),
    )
    http = http_client or HttpTelemetryClient(
        target_ip=target_ip,
        port=args.web_port,
        dry_run=bool(args.dry_run),
        valid_token=args.lab_pass,
    )
    tcp = tcp_client or TcpProbeClient(
        dry_run=bool(args.dry_run),
        allow_loopback=bool(args.allow_loopback),
    )

    started_at = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    results: list[ScenarioResult] = []
    interrupted = False

    def _handle_signal(signum: int, _frame: Any) -> None:
        nonlocal interrupted
        interrupted = True
        raise KeyboardInterrupt(f"Received signal {signum}")

    prev_sigint = signal.getsignal(signal.SIGINT)
    prev_sigterm = signal.getsignal(signal.SIGTERM) if hasattr(signal, "SIGTERM") else None
    try:
        signal.signal(signal.SIGINT, _handle_signal)
        if prev_sigterm is not None:
            signal.signal(signal.SIGTERM, _handle_signal)
    except ValueError:
        # Running inside a non-main thread (e.g. test runner).
        prev_sigint = None
        prev_sigterm = None

    multi_ip_info: dict[str, Any] = {
        "requested": bool(args.multi_ip),
        "active": False,
        "interface_alias": None,
        "secondary_ips": [],
        "route_added": False,
        "fallback_reason": None,
    }

    try:
        with mgr, ssh:
            multi_ip_info = {
                "requested": bool(args.multi_ip),
                "active": bool(mgr.active),
                "interface_alias": mgr.interface_alias,
                "secondary_ips": list(mgr.added_ips),
                "route_added": bool(mgr.route_added),
                "fallback_reason": mgr.fallback_reason,
            }
            ctx = RunContext(
                target_ip=target_ip,
                multi_ip=mgr,
                ssh=ssh,
                http=http,
                tcp=tcp,
                lab_web_pass=args.lab_pass,
                baseline_minutes=args.baseline_minutes,
                pace_seconds=args.pace_seconds,
                timezone_name=args.timezone,
                dry_run=bool(args.dry_run),
            )
            for name in selected:
                res = SCENARIO_REGISTRY[name](ctx)
                results.append(res)
    except KeyboardInterrupt:
        interrupted = True
    finally:
        if prev_sigint is not None:
            signal.signal(signal.SIGINT, prev_sigint)
        if prev_sigterm is not None and hasattr(signal, "SIGTERM"):
            signal.signal(signal.SIGTERM, prev_sigterm)

    manifest: dict[str, Any] = {
        "schema_version": "1.0",
        "started_at": started_at,
        "finished_at": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "host_os": platform.system(),
        "target_ip": target_ip,
        "dry_run": bool(args.dry_run),
        "interrupted": interrupted,
        "multi_ip": multi_ip_info,
        "scenario_count": len(results),
        "scenarios": [r.to_dict() for r in results],
    }

    if args.manifest is not None:
        args.manifest.parent.mkdir(parents=True, exist_ok=True)
        args.manifest.write_text(
            json.dumps(manifest, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
            newline="\n",
        )
    return manifest


def _print_summary(manifest: dict[str, Any]) -> None:
    mode = "DRY-RUN" if manifest["dry_run"] else "LIVE"
    print(f"\n=== AI Event Search Telemetry Validation ({mode}) ===")
    print(f"Target IP   : {manifest['target_ip']}")
    print(f"Window UTC  : {manifest['started_at']} -> {manifest['finished_at']}")
    mi = manifest["multi_ip"]
    if mi["requested"]:
        note = mi["fallback_reason"] or f"active on {mi['interface_alias']}"
        print(f"Multi-IP    : {note}")
    print(f"Scenarios   : {manifest['scenario_count']}")
    print("-" * 86)
    print(f"{'Scenario':26} {'Tech':9} {'Status':20} {'Source IPs':20} Counts")
    print("-" * 86)
    for row in manifest["scenarios"]:
        ips = ",".join(row["source_ips"][:2])
        if len(row["source_ips"]) > 2:
            ips += f" (+{len(row['source_ips']) - 2})"
        counts_str = ", ".join(f"{k}={v}" for k, v in row["counts"].items())
        print(
            f"{row['name']:26} {row['technique']:9} {row['status']:20} {ips:20} {counts_str}"
        )
    print("-" * 86)


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        manifest = run_suite(args)
    except (ValueError, FileNotFoundError, RuntimeError) as exc:
        print(f"[ERR] {exc}", file=sys.stderr)
        return 2
    _print_summary(manifest)
    return 130 if manifest["interrupted"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
