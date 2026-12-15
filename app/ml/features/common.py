"""Shared math, validation, and SQL helpers for MITRE ML feature extractors."""

from __future__ import annotations

import datetime as dt
import ipaddress
import math
import re
from collections.abc import Sequence
from typing import Any
from zoneinfo import ZoneInfo

import numpy as np

from app.data.schema import ip_sql

TENANT_RE = re.compile(r"^[a-z][a-z0-9_-]{0,99}$")
SOURCE_RE = re.compile(r"^[A-Za-z0-9_.-]{1,64}$")
TZ_RE = re.compile(r"^[A-Za-z0-9_/+.-]{1,64}$")

T1110_NET_PORTS: tuple[int, ...] = (21, 22, 23, 445, 3306, 3389, 5432)
T1078_NET_PORTS: tuple[int, ...] = (
    21, 22, 23, 88, 135, 139, 389, 445, 636, 3306, 3389, 5432, 5985, 5986,
)
FAILED_CONN_STATES: tuple[str, ...] = (
    "S0", "REJ", "RSTO", "RSTOS0", "RSTRH", "SH", "SHR", "blocked", "failed",
)

# Matches AES `auth_core_v1`: excludes Windows 4634 logoff & SSH PAM session noise.
AUTH_CORE_SQL = (
    "(event_category = 'authentication' "
    "AND event_action NOT IN ('logoff', 'session') "
    "AND event_outcome IN ('success', 'failure'))"
)

MAX_ARRAY_SAMPLES = 5000
MAX_EVENT_IDS = 25


def to_utc(value: dt.datetime | str) -> dt.datetime:
    if isinstance(value, str):
        parsed = dt.datetime.fromisoformat(value.replace("Z", "+00:00"))
    else:
        parsed = value
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=dt.timezone.utc)
    return parsed.astimezone(dt.timezone.utc)


def ch_time(value: dt.datetime) -> str:
    return to_utc(value).strftime("%Y-%m-%d %H:%M:%S.%f")[:-3]


def sql_lit(value: str) -> str:
    return value.replace("\\", "\\\\").replace("'", "''")


def safe_tz_name(tz_name: str | None) -> str:
    candidate = (tz_name or "UTC").strip()
    if not TZ_RE.fullmatch(candidate):
        return "UTC"
    try:
        ZoneInfo(candidate)
        return candidate
    except Exception:  # noqa: BLE001
        return "UTC"


def validate_window_scope(
    tenant: str,
    start: dt.datetime,
    end: dt.datetime,
    *,
    source_system: str | None,
    limit: int,
    max_limit: int,
) -> None:
    if not TENANT_RE.fullmatch(tenant):
        raise ValueError("tenant không hợp lệ")
    if to_utc(end) <= to_utc(start):
        raise ValueError("end phải sau start")
    if source_system and not SOURCE_RE.fullmatch(source_system):
        raise ValueError("source_system không hợp lệ")
    if not 1 <= int(limit) <= int(max_limit):
        raise ValueError(f"limit phải nằm trong [1, {max_limit}]")


def filter_valid_ips(ips: Sequence[str]) -> list[str]:
    cleaned: list[str] = []
    seen: set[str] = set()
    for raw in ips:
        text = str(raw or "").strip()
        if not text or text in seen:
            continue
        try:
            ipaddress.ip_address(text)
        except ValueError:
            continue
        seen.add(text)
        cleaned.append(text)
    return cleaned


def source_ip_in_clause(ips: Sequence[str]) -> str:
    valid = filter_valid_ips(ips)
    if not valid:
        return "0"
    quoted = ", ".join(f"'{sql_lit(ip)}'" for ip in valid)
    return f"{ip_sql('source_ip')} IN ({quoted})"


def safe_float(value: Any, default: float = 0.0) -> float:
    if value is None:
        return default
    try:
        f = float(value)
    except (TypeError, ValueError):
        return default
    return f if math.isfinite(f) else default


def shannon_entropy(values: Sequence[Any] | np.ndarray) -> float:
    """Base-2 Shannon entropy matching notebook `fast_entropy` / `vectorized_entropy`."""
    arr = np.asarray(values)
    if len(arr) <= 1:
        return 0.0
    _, counts = np.unique(arr, return_counts=True)
    probs = counts / counts.sum()
    ent = float(-(probs * np.log2(probs)).sum())
    return ent if math.isfinite(ent) and ent > 0.0 else 0.0


def inter_arrival_std(timestamps_sec: Sequence[float] | np.ndarray) -> float:
    """Population std (ddof=0) of sorted inter-arrival times in seconds."""
    if len(timestamps_sec) < 2:
        return 0.0
    arr = np.sort(np.asarray(timestamps_sec, dtype=np.float64))
    diffs = np.diff(arr)
    val = float(np.std(diffs))
    return val if math.isfinite(val) else 0.0


def detect_failed_then_success(
    outcomes: Sequence[str] | np.ndarray, *, min_fails: int = 3
) -> int:
    """Return 1 iff `min_fails` consecutive failures are followed by a success."""
    fail_streak = 0
    for raw in outcomes:
        out = str(raw).lower()
        if out in ("failed", "failure"):
            fail_streak += 1
        elif out == "success":
            if fail_streak >= min_fails:
                return 1
            fail_streak = 0
    return 0


def rolling_zscore(current_val: float, past_counts: Sequence[float]) -> float:
    """Point-in-time population Z-score (ddof=0) matching notebooks/split."""
    if len(past_counts) < 2:
        return 0.0
    arr = np.asarray(past_counts, dtype=np.float64)
    std = float(arr.std())
    if std <= 0.0 or not math.isfinite(std):
        return 0.0
    z = float((float(current_val) - float(arr.mean())) / std)
    return z if math.isfinite(z) else 0.0


def is_off_hours(ts: dt.datetime, tz_name: str = "UTC") -> bool:
    """Off-hours definition from ValidAccount(T1078): hour < 7 | hour >= 20 | Sat/Sun."""
    tz = ZoneInfo(safe_tz_name(tz_name))
    local = to_utc(ts).astimezone(tz)
    return local.hour < 7 or local.hour >= 20 or local.weekday() >= 5


def effective_dst_sql() -> str:
    return (
        f"if(destination_ip IS NOT NULL, {ip_sql('destination_ip')}, "
        "if(host_name != '', host_name, 'unknown'))"
    )


def effective_dst_port_sql() -> str:
    return (
        "if(destination_port IS NOT NULL, toUInt16(destination_port), "
        "multiIf("
        "lower(network_protocol) = 'ssh' OR source_system = 'sshd_auth', toUInt16(22), "
        "logon_type = '10', toUInt16(3389), "
        "source_system = 'winsec_logon', toUInt16(445), "
        "toUInt16(0)))"
    )
