#!/usr/bin/env python3
"""Telemetry validation scenarios for AI Event Search (T1046, T1110, T1078).

Each scenario generates real, bounded, RFC-1918-only lab events (TCP flows
captured by Zeek, key-based OpenSSH auth logs captured by sshd, and local HTTP
auth logs written by aes-lab-web) calibrated to exercise all 15 behavioral
indicators across SQL probes and ML models.
"""
from __future__ import annotations

import datetime as dt
import time
from dataclasses import dataclass, field
from typing import Any, Callable
from zoneinfo import ZoneInfo

from net_helpers import (
    MULTI_DST_HOSTS,
    HttpTelemetryClient,
    SshTelemetryClient,
    TcpProbeClient,
    TempMultiIPManager,
)

LAB_USERS = ("lab_victim", "lab_target", "lab_alice", "lab_bob", "lab_carol", "lab_burst")
UNKNOWN_LAB_USERS = tuple(f"lab_unknown_{i:02d}" for i in range(1, 9))

# Unprivileged lab port ranges (never seen in :8080 baseline).
PORTS_MANY = tuple(range(13001, 13081))          # 80 distinct ports
PORTS_MULTI_HOST = (8080, 14001, 14002, 14003)   # 4 ports x 24 lab hosts = 96 flows
PORTS_FAILED_BURST = tuple(range(10001, 10031))  # 30 closed ports x 3 rounds = 90 flows
PORTS_VOLUME_SPIKE = tuple(range(11001, 11041))  # 40 ports x 4 + 20 = 180 flows
PORTS_BASELINE_DEV = tuple(range(12001, 12027))  # 26 unseen ports x 3 = 78 flows


@dataclass
class RunContext:
    """Shared dependencies and runtime options passed to each scenario."""

    target_ip: str
    multi_ip: TempMultiIPManager
    ssh: SshTelemetryClient
    http: HttpTelemetryClient
    tcp: TcpProbeClient
    lab_web_pass: str = "LabVictim@2026!"
    baseline_minutes: int = 3
    pace_seconds: float = 0.05
    timezone_name: str = "Asia/Ho_Chi_Minh"
    dry_run: bool = False
    sleep_fn: Callable[[float], None] = field(default=time.sleep)

    def pause(self, seconds: float) -> None:
        if not self.dry_run and seconds > 0:
            self.sleep_fn(seconds)


@dataclass
class ScenarioResult:
    name: str
    technique: str
    indicator: str
    started_at: str
    finished_at: str
    status: str
    source_ips: list[str]
    counts: dict[str, int]
    notes: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "technique": self.technique,
            "indicator": self.indicator,
            "started_at": self.started_at,
            "finished_at": self.finished_at,
            "status": self.status,
            "source_ips": self.source_ips,
            "counts": self.counts,
            "notes": self.notes,
        }


def _utc_iso() -> str:
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _used_ips(*ips: str | None) -> list[str]:
    seen: list[str] = []
    for ip in ips:
        label = ip or "primary"
        if label not in seen:
            seen.append(label)
    return seen


def _run_ssh_ok(ctx: RunContext, user: str, src_ip: str | None, cmd: str) -> tuple[int, str]:
    if not ctx.dry_run and ctx.ssh.authorized_key is None:
        return -1, "skipped_no_authorized_key"
    rc = ctx.ssh.check_authorized_session(user, source_ip=src_ip, remote_cmd=cmd)
    return rc, ("ok" if rc == 0 else "failed")


# ── Baseline ────────────────────────────────────────────────────────────────


def scenario_baseline(ctx: RunContext) -> ScenarioResult:
    """Establish normal HTTP :8080 and SSH activity from primary IP before anomaly windows."""
    started = _utc_iso()
    http_ok = 0
    ssh_ok = 0
    minutes = max(0, int(ctx.baseline_minutes))

    for minute_idx in range(minutes):
        for _ in range(3):
            code = ctx.http.get_health()
            if code == 200:
                http_ok += 1
            ctx.pause(0.4)
        if minute_idx < minutes - 1:
            ctx.pause(60.0)

    # Low-volume baseline valid sessions for lab_alice (2) and lab_burst (1).
    notes_parts: list[str] = []
    for user, count in (("lab_alice", 2), ("lab_burst", 1)):
        for _ in range(count):
            _, state = _run_ssh_ok(ctx, user, None, "whoami; sleep 1")
            if state == "ok":
                ssh_ok += 1
            elif state == "skipped_no_authorized_key" and not notes_parts:
                notes_parts.append("Pass --authorized-key for live SSH baseline sessions.")

    return ScenarioResult(
        name="baseline",
        technique="BASELINE",
        indicator="Normal HTTP :8080 + low-volume SSH baseline",
        started_at=started,
        finished_at=_utc_iso(),
        status="ok",
        source_ips=["primary"],
        counts={"baseline_minutes": minutes, "http_requests": http_ok, "ssh_sessions": ssh_ok},
        notes=" ".join(notes_parts),
    )


# ── T1046 — Network Service Discovery (5 indicators, Zeek conn.log) ────────


def scenario_t1046_many_ports(ctx: RunContext) -> ScenarioResult:
    """T1046 #1: One source IP connects to 80 distinct TCP ports on target."""
    started = _utc_iso()
    src_ip = ctx.multi_ip.source_ip_at(0)
    states: dict[str, int] = {}
    for port in PORTS_MANY:
        st = ctx.tcp.connect_once(ctx.target_ip, port, source_ip=src_ip)
        states[st] = states.get(st, 0) + 1
        ctx.pause(ctx.pace_seconds)
    return ScenarioResult(
        name="t1046_many_ports",
        technique="T1046",
        indicator="Single source IP connecting to many distinct destination ports",
        started_at=started,
        finished_at=_utc_iso(),
        status="ok",
        source_ips=_used_ips(src_ip),
        counts={"distinct_ports": len(PORTS_MANY), "total_connections": len(PORTS_MANY), **states},
    )


def scenario_t1046_many_hosts(ctx: RunContext) -> ScenarioResult:
    """T1046 #2: One source IP connects to 24 lab destination hosts in a short window."""
    started = _utc_iso()
    src_ip = ctx.multi_ip.source_ip_at(1)
    states: dict[str, int] = {}

    if ctx.multi_ip.route_added:
        targets = MULTI_DST_HOSTS
        ports = PORTS_MULTI_HOST
        status = "ok"
        notes = "Routed 10.250.46.10-33/24 via Ubuntu victim NIC."
    else:
        targets = (ctx.target_ip,)
        ports = PORTS_MULTI_HOST
        status = "fallback_single_host"
        notes = "Run with --multi-ip (elevated) to route 10.250.46.0/24 across all 24 lab hosts."

    total = 0
    for dst_ip in targets:
        for port in ports:
            st = ctx.tcp.connect_once(dst_ip, port, source_ip=src_ip)
            states[st] = states.get(st, 0) + 1
            total += 1
            ctx.pause(ctx.pace_seconds)

    return ScenarioResult(
        name="t1046_many_hosts",
        technique="T1046",
        indicator="Single source IP connecting to many destination hosts rapidly",
        started_at=started,
        finished_at=_utc_iso(),
        status=status,
        source_ips=_used_ips(src_ip),
        counts={
            "distinct_hosts": len(targets),
            "ports_per_host": len(ports),
            "total_connections": total,
            **states,
        },
        notes=notes,
    )


def scenario_t1046_failed_burst(ctx: RunContext) -> ScenarioResult:
    """T1046 #3: High ratio of failed TCP connections (90 probes to 30 closed ports)."""
    started = _utc_iso()
    src_ip = ctx.multi_ip.source_ip_at(2)
    states: dict[str, int] = {}
    total = 0
    for _ in range(3):
        for port in PORTS_FAILED_BURST:
            st = ctx.tcp.connect_once(ctx.target_ip, port, source_ip=src_ip)
            states[st] = states.get(st, 0) + 1
            total += 1
            ctx.pause(ctx.pace_seconds)
    return ScenarioResult(
        name="t1046_failed_burst",
        technique="T1046",
        indicator="High proportion of failed/rejected TCP connection states",
        started_at=started,
        finished_at=_utc_iso(),
        status="ok",
        source_ips=_used_ips(src_ip),
        counts={
            "distinct_closed_ports": len(PORTS_FAILED_BURST),
            "total_connections": total,
            **states,
        },
    )


def scenario_t1046_volume_spike(ctx: RunContext) -> ScenarioResult:
    """T1046 #4: Sudden connection volume surge from baseline IP (180 flows in <60s)."""
    started = _utc_iso()
    states: dict[str, int] = {}
    total = 0
    # Primary IP matches baseline IP so rolling z-score spikes against 3/min baseline.
    for round_idx in range(5):
        ports = PORTS_VOLUME_SPIKE if round_idx < 4 else PORTS_VOLUME_SPIKE[:20]
        for port in ports:
            st = ctx.tcp.connect_once(ctx.target_ip, port, source_ip=None)
            states[st] = states.get(st, 0) + 1
            total += 1
            ctx.pause(min(ctx.pace_seconds, 0.02))
    return ScenarioResult(
        name="t1046_volume_spike",
        technique="T1046",
        indicator="Sudden connection volume spike compared to baseline",
        started_at=started,
        finished_at=_utc_iso(),
        status="ok",
        source_ips=["primary"],
        counts={"distinct_ports": len(PORTS_VOLUME_SPIKE), "total_connections": total, **states},
    )


def scenario_t1046_baseline_dev(ctx: RunContext) -> ScenarioResult:
    """T1046 #5: Access 26 unseen service ports (100% deviation from :8080 baseline)."""
    started = _utc_iso()
    states: dict[str, int] = {}
    total = 0
    for _ in range(3):
        for port in PORTS_BASELINE_DEV:
            st = ctx.tcp.connect_once(ctx.target_ip, port, source_ip=None)
            states[st] = states.get(st, 0) + 1
            total += 1
            ctx.pause(ctx.pace_seconds)
    return ScenarioResult(
        name="t1046_baseline_dev",
        technique="T1046",
        indicator="Service/port access diverging sharply from baseline",
        started_at=started,
        finished_at=_utc_iso(),
        status="ok",
        source_ips=["primary"],
        counts={
            "unseen_ports": len(PORTS_BASELINE_DEV),
            "total_connections": total,
            **states,
        },
    )


# ── T1110 — Authentication Failures / Brute Force (5 indicators) ───────────


def scenario_t1110_single_ip(ctx: RunContext) -> ScenarioResult:
    """T1110 #1: Single source IP generating 25 rejected SSH + 25 rejected Web auth events."""
    started = _utc_iso()
    src_ip = ctx.multi_ip.source_ip_at(3)
    ssh_fails = 0
    web_fails = 0
    for idx in range(25):
        if ctx.ssh.check_rejected_auth("lab_victim", source_ip=src_ip) != 0:
            ssh_fails += 1
        code = ctx.http.post_login("lab_victim", f"invalid-token-{idx}", source_ip=src_ip)
        if code in (401, 429):
            web_fails += 1
        ctx.pause(0.1)
    return ScenarioResult(
        name="t1110_single_ip",
        technique="T1110",
        indicator="Repeated authentication failures from a single source IP",
        started_at=started,
        finished_at=_utc_iso(),
        status="ok",
        source_ips=_used_ips(src_ip),
        counts={"ssh_failures": ssh_fails, "web_failures": web_fails},
    )


def scenario_t1110_single_account(ctx: RunContext) -> ScenarioResult:
    """T1110 #2: One account (lab_target) receiving 24 failures across 6 source IPs."""
    started = _utc_iso()
    pool = ctx.multi_ip.source_ip_pool(6)
    ssh_fails = 0
    web_fails = 0
    for ip_idx, src_ip in enumerate(pool):
        for attempt in range(4):
            if ctx.ssh.check_rejected_auth("lab_target", source_ip=src_ip) != 0:
                ssh_fails += 1
            code = ctx.http.post_login(
                "lab_target", f"invalid-dist-{ip_idx}-{attempt}", source_ip=src_ip
            )
            if code in (401, 429):
                web_fails += 1
            ctx.pause(0.1)
    return ScenarioResult(
        name="t1110_single_account",
        technique="T1110",
        indicator="Single account receiving authentication failures from multiple sources",
        started_at=started,
        finished_at=_utc_iso(),
        status="ok" if ctx.multi_ip.added_ips else "single_ip_fallback",
        source_ips=_used_ips(*pool),
        counts={
            "target_accounts": 1,
            "source_ip_count": len(_used_ips(*pool)),
            "ssh_failures": ssh_fails,
            "web_failures": web_fails,
        },
        notes="" if ctx.multi_ip.added_ips else "Pass --multi-ip to emit 6 distinct source IPs.",
    )


def scenario_t1110_password_spray(ctx: RunContext) -> ScenarioResult:
    """T1110 #3: Single IP spreading failures across 12 accounts (4 lab + 8 unknown)."""
    started = _utc_iso()
    src_ip = ctx.multi_ip.source_ip_at(4)
    accounts = list(LAB_USERS[:4]) + list(UNKNOWN_LAB_USERS)
    ssh_fails = 0
    web_fails = 0
    for round_idx in range(2):
        for user in accounts:
            if ctx.ssh.check_rejected_auth(user, source_ip=src_ip) != 0:
                ssh_fails += 1
            code = ctx.http.post_login(user, f"invalid-spray-{round_idx}", source_ip=src_ip)
            if code in (401, 429):
                web_fails += 1
            ctx.pause(0.08)
    return ScenarioResult(
        name="t1110_password_spray",
        technique="T1110",
        indicator="Multiple accounts failing authentication from one source IP (T1110.003)",
        started_at=started,
        finished_at=_utc_iso(),
        status="ok",
        source_ips=_used_ips(src_ip),
        counts={
            "distinct_accounts": len(accounts),
            "unknown_accounts": len(UNKNOWN_LAB_USERS),
            "ssh_failures": ssh_fails,
            "web_failures": web_fails,
        },
    )


def scenario_t1110_rate_spike(ctx: RunContext) -> ScenarioResult:
    """T1110 #4: Rapid failure-rate burst from primary IP (40 SSH + 40 Web 401/429)."""
    started = _utc_iso()
    ssh_fails = 0
    web_401 = 0
    web_429 = 0
    for idx in range(40):
        if ctx.ssh.check_rejected_auth("lab_victim", source_ip=None) != 0:
            ssh_fails += 1
        rl = idx >= 20
        code = ctx.http.post_login(
            "lab_victim", f"invalid-spike-{idx}", source_ip=None, rate_limited=rl
        )
        if code == 401:
            web_401 += 1
        elif code == 429:
            web_429 += 1
        ctx.pause(0.05)
    return ScenarioResult(
        name="t1110_rate_spike",
        technique="T1110",
        indicator="Abnormally high authentication failure rate vs baseline",
        started_at=started,
        finished_at=_utc_iso(),
        status="ok",
        source_ips=["primary"],
        counts={"ssh_failures": ssh_fails, "web_401": web_401, "web_429": web_429},
    )


def scenario_t1110_fail_then_success(ctx: RunContext) -> ScenarioResult:
    """T1110 #5: 15 failures followed immediately by an authorized login (SSH + Web 200)."""
    started = _utc_iso()
    src_ip = ctx.multi_ip.source_ip_at(5)
    ssh_fails = 0
    web_fails = 0
    for idx in range(15):
        if ctx.ssh.check_rejected_auth("lab_victim", source_ip=src_ip) != 0:
            ssh_fails += 1
        code = ctx.http.post_login("lab_victim", f"invalid-fts-{idx}", source_ip=src_ip)
        if code in (401, 429):
            web_fails += 1
        ctx.pause(0.1)

    _, ssh_state = _run_ssh_ok(ctx, "lab_victim", src_ip, "whoami; id; sleep 1")
    web_ok_code = ctx.http.post_login("lab_victim", ctx.lab_web_pass, source_ip=src_ip)
    return ScenarioResult(
        name="t1110_fail_then_success",
        technique="T1110",
        indicator="Successful authentication immediately after failure streak",
        started_at=started,
        finished_at=_utc_iso(),
        status="ok" if ssh_state == "ok" else ssh_state,
        source_ips=_used_ips(src_ip),
        counts={
            "ssh_failures": ssh_fails,
            "ssh_successes": 1 if ssh_state == "ok" else 0,
            "web_failures": web_fails,
            "web_successes": 1 if web_ok_code == 200 else 0,
        },
        notes="" if ssh_state == "ok" else "Pass --authorized-key to complete SSH success step.",
    )


# ── T1078 — Valid Accounts (5 indicators, sshd_auth + zeek_conn :22) ───────


def scenario_t1078_new_ip(ctx: RunContext) -> ScenarioResult:
    """T1078 #1: Known user (lab_alice) authenticates from a previously unseen source IP."""
    started = _utc_iso()
    src_ip = ctx.multi_ip.source_ip_at(6)
    successes = 0
    last_state = "ok"
    for _ in range(3):
        _, last_state = _run_ssh_ok(ctx, "lab_alice", src_ip, "whoami; id; sleep 1")
        if last_state == "ok":
            successes += 1
        ctx.pause(0.3)
    return ScenarioResult(
        name="t1078_new_ip",
        technique="T1078",
        indicator="Valid account logging in from a new source IP",
        started_at=started,
        finished_at=_utc_iso(),
        status="ok" if successes > 0 else last_state,
        source_ips=_used_ips(src_ip),
        counts={"ssh_successes": successes},
        notes="" if ctx.multi_ip.added_ips else "Pass --multi-ip so lab_alice uses a distinct IP.",
    )


def scenario_t1078_off_hours(ctx: RunContext) -> ScenarioResult:
    """T1078 #2: Authorized logins recorded with ML_TIMEZONE off-hours status metadata."""
    started = _utc_iso()
    try:
        tz = ZoneInfo(ctx.timezone_name)
    except Exception:
        tz = dt.timezone.utc
    local_now = dt.datetime.now(dt.timezone.utc).astimezone(tz)
    is_off_hours = local_now.hour < 7 or local_now.hour >= 20 or local_now.weekday() >= 5

    successes = 0
    last_state = "ok"
    for _ in range(3):
        _, last_state = _run_ssh_ok(ctx, "lab_bob", None, "whoami; date -u; sleep 1")
        if last_state == "ok":
            successes += 1
        ctx.pause(0.3)

    note = (
        f"Local time in {ctx.timezone_name} is {local_now.strftime('%Y-%m-%d %H:%M %Z')} "
        f"(off_hours={is_off_hours})."
    )
    if not is_off_hours:
        note += " For daytime demos, temporarily set ML_TIMEZONE to a nighttime zone in .env without changing OS clocks."

    return ScenarioResult(
        name="t1078_off_hours",
        technique="T1078",
        indicator="Successful authentication during off-hours window",
        started_at=started,
        finished_at=_utc_iso(),
        status="ok" if successes > 0 else last_state,
        source_ips=["primary"],
        counts={"ssh_successes": successes, "is_currently_off_hours": 1 if is_off_hours else 0},
        notes=note,
    )


def scenario_t1078_many_ips(ctx: RunContext) -> ScenarioResult:
    """T1078 #3: One valid account (lab_carol) logging in from 5 distinct source IPs."""
    started = _utc_iso()
    pool = ctx.multi_ip.source_ip_pool(5)
    successes = 0
    last_state = "ok"
    for src_ip in pool:
        _, last_state = _run_ssh_ok(ctx, "lab_carol", src_ip, "whoami; hostname; sleep 1")
        if last_state == "ok":
            successes += 1
        ctx.pause(0.3)
    return ScenarioResult(
        name="t1078_many_ips",
        technique="T1078",
        indicator="Valid account active from multiple distinct source IPs",
        started_at=started,
        finished_at=_utc_iso(),
        status="ok" if successes > 0 else last_state,
        source_ips=_used_ips(*pool),
        counts={"source_ip_count": len(_used_ips(*pool)), "ssh_successes": successes},
        notes="" if ctx.multi_ip.added_ips else "Pass --multi-ip to emit 5 distinct source IPs.",
    )


def scenario_t1078_activity_burst(ctx: RunContext) -> ScenarioResult:
    """T1078 #4: Low-activity account (lab_burst) opens 8 consecutive SSH sessions in <60s."""
    started = _utc_iso()
    successes = 0
    last_state = "ok"
    for _ in range(8):
        _, last_state = _run_ssh_ok(ctx, "lab_burst", None, "uname -a; id; sleep 1")
        if last_state == "ok":
            successes += 1
        ctx.pause(0.25)
    return ScenarioResult(
        name="t1078_activity_burst",
        technique="T1078",
        indicator="Previously quiet account exhibiting a sudden session burst",
        started_at=started,
        finished_at=_utc_iso(),
        status="ok" if successes > 0 else last_state,
        source_ips=["primary"],
        counts={"ssh_successes": successes},
    )


def scenario_t1078_fail_then_ok(ctx: RunContext) -> ScenarioResult:
    """T1078 #5: 15 rejected SSH auth events followed by 5 authorized sessions (SQL + ML T1078)."""
    started = _utc_iso()
    src_ip = ctx.multi_ip.source_ip_at(7)
    ssh_fails = 0
    for _ in range(15):
        if ctx.ssh.check_rejected_auth("lab_victim", source_ip=src_ip) != 0:
            ssh_fails += 1
        ctx.pause(0.1)

    successes = 0
    last_state = "ok"
    for _ in range(5):
        _, last_state = _run_ssh_ok(ctx, "lab_victim", src_ip, "whoami; id; uname -n; sleep 1")
        if last_state == "ok":
            successes += 1
        ctx.pause(0.25)

    return ScenarioResult(
        name="t1078_fail_then_ok",
        technique="T1078",
        indicator="Multiple valid sessions immediately following suspicious failures",
        started_at=started,
        finished_at=_utc_iso(),
        status="ok" if successes > 0 else last_state,
        source_ips=_used_ips(src_ip),
        counts={"ssh_failures": ssh_fails, "ssh_successes": successes},
        notes="" if successes > 0 else "Pass --authorized-key to complete valid session steps.",
    )


ScenarioFn = Callable[[RunContext], ScenarioResult]

PHASE_SCENARIOS: dict[str, tuple[str, ...]] = {
    "baseline": ("baseline",),
    "t1046": (
        "t1046_many_ports",
        "t1046_many_hosts",
        "t1046_failed_burst",
        "t1046_volume_spike",
        "t1046_baseline_dev",
    ),
    "t1110": (
        "t1110_single_ip",
        "t1110_single_account",
        "t1110_password_spray",
        "t1110_rate_spike",
        "t1110_fail_then_success",
    ),
    "t1078": (
        "t1078_new_ip",
        "t1078_off_hours",
        "t1078_many_ips",
        "t1078_activity_burst",
        "t1078_fail_then_ok",
    ),
}

SCENARIO_REGISTRY: dict[str, ScenarioFn] = {
    "baseline": scenario_baseline,
    "t1046_many_ports": scenario_t1046_many_ports,
    "t1046_many_hosts": scenario_t1046_many_hosts,
    "t1046_failed_burst": scenario_t1046_failed_burst,
    "t1046_volume_spike": scenario_t1046_volume_spike,
    "t1046_baseline_dev": scenario_t1046_baseline_dev,
    "t1110_single_ip": scenario_t1110_single_ip,
    "t1110_single_account": scenario_t1110_single_account,
    "t1110_password_spray": scenario_t1110_password_spray,
    "t1110_rate_spike": scenario_t1110_rate_spike,
    "t1110_fail_then_success": scenario_t1110_fail_then_success,
    "t1078_new_ip": scenario_t1078_new_ip,
    "t1078_off_hours": scenario_t1078_off_hours,
    "t1078_many_ips": scenario_t1078_many_ips,
    "t1078_activity_burst": scenario_t1078_activity_burst,
    "t1078_fail_then_ok": scenario_t1078_fail_then_ok,
}
