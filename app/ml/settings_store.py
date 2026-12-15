"""Persistent per-tenant ML operating modes (shadow | advisory | hybrid).

Stored in PostgreSQL table `ml_technique_settings` so admins can switch between
Shadow, Advisory, and Hybrid directly from the Dashboard without restarting Docker.
Changes are audited in `audit_log` and invalidate the Dashboard overview cache.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from typing import Any

from app.config import settings
from app.ml.registry import SUPPORTED_TECHNIQUES

log = logging.getLogger("aes.ml.settings")

VALID_UI_MODES: tuple[str, ...] = ("shadow", "advisory", "hybrid")
_ALL_ALLOWED_MODES = frozenset({"off", "shadow", "advisory", "hybrid"})

_CACHE_TTL = 5.0
_mode_cache: dict[str, tuple[float, dict[str, str]]] = {}


def default_ml_modes(cfg=None) -> dict[str, str]:
    c = cfg or settings
    raw = {
        "T1046": (c.ml_mode_t1046 or "shadow").strip().lower(),
        "T1110": (c.ml_mode_t1110 or "shadow").strip().lower(),
        "T1078": (c.ml_mode_t1078 or "shadow").strip().lower(),
    }
    return {
        tid: (val if val in _ALL_ALLOWED_MODES else "shadow")
        for tid, val in raw.items()
    }


def clear_mode_cache(tenant_id: str | None = None) -> None:
    if tenant_id is None:
        _mode_cache.clear()
    else:
        _mode_cache.pop(tenant_id, None)


def get_tenant_ml_modes(
    tenant_id: str,
    *,
    fetch_fn: Callable[[str, Any], list[dict]] | None = None,
    use_cache: bool = True,
    cfg=None,
) -> dict[str, str]:
    """Return effective `{T1046, T1110, T1078}` modes for a tenant.

    Falls back cleanly to config defaults when PostgreSQL has no overrides yet
    (or when running offline unit tests without a PostgreSQL instance).
    """
    modes = default_ml_modes(cfg)
    if fetch_fn is None and use_cache and cfg is None:
        hit = _mode_cache.get(tenant_id)
        if hit and time.monotonic() - hit[0] < _CACHE_TTL:
            return dict(hit[1])

    sql = (
        "SELECT technique_id, mode "
        "FROM ml_technique_settings "
        "WHERE tenant_id = %s"
    )
    try:
        if fetch_fn is not None:
            rows = fetch_fn(sql, (tenant_id,))
        else:
            from app.db.engine import fetch_all

            rows = fetch_all(sql, (tenant_id,))
    except Exception as exc:  # noqa: BLE001
        log.debug("ml.settings_fallback tenant=%s err=%s", tenant_id, type(exc).__name__)
        return modes

    for row in rows or ():
        tid = str(row.get("technique_id") or "").upper()
        val = str(row.get("mode") or "").lower()
        if tid in modes and val in VALID_UI_MODES:
            modes[tid] = val

    if fetch_fn is None:
        _mode_cache[tenant_id] = (time.monotonic(), dict(modes))
    return modes


def set_tenant_ml_mode(
    tenant_id: str,
    technique_id: str,
    mode: str,
    *,
    actor_id: int | None = None,
) -> dict[str, str]:
    """Update ML mode for one technique (`T1046`/`T1110`/`T1078`) or `'ALL'`."""
    clean_mode = (mode or "").strip().lower()
    if clean_mode not in VALID_UI_MODES:
        raise ValueError(f"Chế độ ML không hợp lệ: {mode}. Chọn shadow, advisory hoặc hybrid.")

    clean_tid = (technique_id or "").strip().upper()
    if clean_tid == "ALL":
        targets = SUPPORTED_TECHNIQUES
    elif clean_tid in SUPPORTED_TECHNIQUES:
        targets = (clean_tid,)
    else:
        raise ValueError(f"Kỹ thuật ML không hợp lệ: {technique_id}")

    from app.db.engine import connection

    with connection() as conn:
        for tid in targets:
            conn.execute(
                """
                INSERT INTO ml_technique_settings (tenant_id, technique_id, mode, updated_by, updated_at)
                VALUES (%s, %s, %s, %s, now())
                ON CONFLICT (tenant_id, technique_id)
                DO UPDATE SET mode = EXCLUDED.mode,
                              updated_by = EXCLUDED.updated_by,
                              updated_at = now()
                """,
                (tenant_id, tid, clean_mode, actor_id),
            )
        conn.execute(
            """
            INSERT INTO audit_log (tenant_id, user_id, action, prompt, guardrail_verdict)
            VALUES (%s, %s, 'ml_mode_changed', %s, 'ok')
            """,
            (tenant_id, actor_id, f"ML mode {clean_tid} -> {clean_mode}"),
        )

    clear_mode_cache(tenant_id)
    from app.query.executor import invalidate_now_cache

    invalidate_now_cache(tenant_id)
    return get_tenant_ml_modes(tenant_id, use_cache=False)


def summarize_effective_mode(modes: dict[str, str]) -> tuple[str, bool]:
    """Compute `(overall_mode, affects_alerts)` from per-technique mode map."""
    vals = [str(modes.get(t, "shadow")).lower() for t in SUPPORTED_TECHNIQUES]
    affects_alerts = any(v in {"advisory", "hybrid"} for v in vals)
    unique = set(vals)
    if len(unique) == 1:
        only = next(iter(unique))
        return ("shadow" if only == "off" else only, affects_alerts)
    if not affects_alerts:
        return ("shadow", False)
    return ("mixed", True)
