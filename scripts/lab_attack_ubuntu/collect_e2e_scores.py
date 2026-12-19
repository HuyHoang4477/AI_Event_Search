#!/usr/bin/env python3
"""Aggregate AES Ubuntu/Windows lab scenario artifacts into E2E CSV & Markdown reports.

Reads `<tenant>-<phase>.json` (manifest) along with optional sidecar JSONs:
  - `<tenant>-<phase>-telemetry.json`
  - `<tenant>-<phase>-probes.json`
  - `<tenant>-<phase>-ml.json`
  - `<tenant>-<phase>-llm.json`

Outputs:
  - `<evidence_dir>/e2e_scores.csv`  (UTF-8 BOM for Excel)
  - `<evidence_dir>/e2e_report.md`   (Markdown tables ready for reporting)
"""
from __future__ import annotations

import argparse
import csv
import json
import math
from pathlib import Path
import re
import sys
from typing import Any


EXPECTED_TECHNIQUES: dict[str, set[str]] = {
    "baseline": {"none"},
    "t1078_baseline_valid": {"none"},
    "t1046_many_ports": {"T1046"},
    "t1046_many_hosts": {"T1046"},
    "t1046_failed_burst": {"T1046"},
    "t1046_volume_spike": {"T1046"},
    "t1046_baseline_dev": {"T1046"},
    "t1110_single_ip": {"T1110"},
    "t1110_single_account": {"T1110"},
    "t1110_password_spray": {"T1110"},
    "t1110_rate_spike": {"T1110"},
    "t1110_fail_then_success": {"T1110", "T1078"},
    "t1078_new_ip": {"T1078"},
    "t1078_off_hours": {"T1078"},
    "t1078_off_hours_check": {"T1078"},
    "t1078_many_ips": {"T1078"},
    "t1078_activity_burst": {"T1078"},
    "t1078_fail_then_ok": {"T1078"},
}

MANIFEST_RE = re.compile(r"^(?P<tenant>.+)-(?P<phase>baseline|scenario|warmup)\.json$")


def _load_json(path: Path) -> dict[str, Any] | None:
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, json.JSONDecodeError):
        return None


def _parent_tech(tid: str | None) -> str:
    if not tid:
        return "none"
    clean = str(tid).strip().upper()
    if clean in ("", "NONE"):
        return "none"
    return clean.split(".")[0]


def _expected_for(scenario: str) -> tuple[str, set[str]]:
    if scenario in EXPECTED_TECHNIQUES:
        allowed = EXPECTED_TECHNIQUES[scenario]
        primary = "none" if "none" in allowed else sorted(allowed)[0]
        if scenario == "t1110_fail_then_success":
            primary = "T1110"
        return primary, allowed
    low = scenario.lower()
    if low.startswith("t1046"):
        return "T1046", {"T1046"}
    if low.startswith("t1110"):
        return "T1110", {"T1110"}
    if low.startswith("t1078"):
        return "T1078", {"T1078"}
    return "none", {"none"}


def _percentile(values: list[float], p: float) -> float | None:
    if not values:
        return None
    s = sorted(values)
    k = (len(s) - 1) * (p / 100.0)
    f = math.floor(k)
    c = math.ceil(k)
    if f == c:
        return round(s[int(k)], 1)
    return round(s[f] + (s[c] - s[f]) * (k - f), 1)


def _safe_div(num: int, den: int) -> float | None:
    if den <= 0:
        return None
    return num / den


def _fmt_pct(val: float | None) -> str:
    return f"{val * 100:.1f}%" if val is not None else "N/A"


def _fmt_num(val: float | int | None, digits: int = 4) -> str:
    if val is None or val == "":
        return "-"
    if isinstance(val, int):
        return str(val)
    return f"{val:.{digits}f}"


def _extract_step_ms(steps: list[dict[str, Any]], node_name: str) -> int:
    return sum(int(s.get("duration_ms") or 0) for s in steps if s.get("node") == node_name)


def _extract_run_row(evidence_dir: Path, tenant: str, phase: str) -> dict[str, Any]:
    manifest = _load_json(evidence_dir / f"{tenant}-{phase}.json") or {}
    telemetry = _load_json(evidence_dir / f"{tenant}-{phase}-telemetry.json") or {}
    probes = _load_json(evidence_dir / f"{tenant}-{phase}-probes.json") or {}
    ml = _load_json(evidence_dir / f"{tenant}-{phase}-ml.json") or {}
    llm = _load_json(evidence_dir / f"{tenant}-{phase}-llm.json") or {}

    # Extract scenario name & manifest status
    scenarios_list = manifest.get("scenarios")
    if isinstance(scenarios_list, list) and scenarios_list:
        sc = scenarios_list[0]
        scenario_name = str(sc.get("name") or phase)
        manifest_status = str(sc.get("status") or "unknown")
        started_at = str(sc.get("started_at") or "")
        finished_at = str(sc.get("finished_at") or "")
    else:
        scenario_name = str(manifest.get("scenario") or phase)
        manifest_status = "ok" if manifest else "missing"
        started_at = str(manifest.get("started_at_utc") or "")
        finished_at = str(manifest.get("finished_at_utc") or "")

    primary_expected, allowed_expected = _expected_for(scenario_name)
    is_benign = primary_expected == "none"

    # Telemetry
    telemetry_ok = telemetry.get("telemetry_ok") if telemetry else None
    expected_src_events = telemetry.get("expected_source_events") if telemetry else None
    total_events = telemetry.get("total_events") if telemetry else None
    ingest_wait_ms = telemetry.get("wait_elapsed_ms") if telemetry else None

    # SQL Probes
    probe_techs = [str(t).upper() for t in (probes.get("triggered_techniques") or [])]
    probe_triggered = bool(probe_techs)
    probe_matched = (not probe_triggered) if is_benign else any(t in allowed_expected for t in probe_techs)
    probe_duration_ms = probes.get("total_duration_ms") if probes else None

    # ML
    ml_per_tech = ml.get("per_technique") or {}
    ml_target_tid = primary_expected if primary_expected in ml_per_tech else (
        next(iter(ml_per_tech.keys()), "")
    )
    ml_info = ml_per_tech.get(ml_target_tid, {}) if ml_target_tid else {}
    ml_triggered = bool(ml.get("any_triggered")) if ml else False
    ml_matched = (not ml_triggered) if is_benign else bool(ml_info.get("triggered"))
    ml_duration_ms = ml.get("duration_ms") if ml else None

    # NL2SQL + RAG + LLM
    llm_present = bool(llm)
    llm_status = str(llm.get("status") or "") if llm_present else ""
    guardrail = llm.get("guardrail") or {}
    nl2sql_valid = bool(llm.get("sql")) and bool(guardrail.get("ok", True)) if llm_present else None
    result_obj = llm.get("result") or {}
    nl2sql_rows = result_obj.get("row_count") if isinstance(result_obj, dict) else None

    steps = llm.get("steps") or []
    tool_calls = llm.get("tool_calls") or []
    nl2sql_plan_ms = _extract_step_ms(steps, "plan") if llm_present else None
    nl2sql_exec_ms = _extract_step_ms(steps, "execute") if llm_present else None
    llm_narrate_ms = _extract_step_ms(steps, "narrate") if llm_present else None
    llm_security_ms = _extract_step_ms(steps, "security") if llm_present else None
    llm_total_ms = sum(int(s.get("duration_ms") or 0) for s in steps) if llm_present else None

    rag_sql_calls = sum(1 for tc in tool_calls if tc.get("tool_name") == "search_examples") if llm_present else None
    rag_mitre_calls = sum(
        1 for tc in tool_calls if tc.get("tool_name") in ("knowledge", "technique")
    ) if llm_present else None

    assessment = llm.get("assessment") or {}
    agent_tid_raw = str(assessment.get("technique_id") or "none") if assessment else ""
    agent_tid_parent = _parent_tech(agent_tid_raw) if agent_tid_raw else ""
    agent_confidence = str(assessment.get("confidence") or "") if assessment else ""
    agent_severity = str(assessment.get("severity") or "") if assessment else ""
    rec_actions = assessment.get("recommended_actions") or []
    mitre_m_ids = [
        str(a.get("mitre_mitigation_id"))
        for a in rec_actions
        if isinstance(a, dict) and a.get("mitre_mitigation_id")
    ]
    if llm_present and agent_tid_parent:
        agent_triggered = agent_tid_parent != "none"
        agent_matched = (not agent_triggered) if is_benign else (agent_tid_parent in allowed_expected)
    else:
        agent_triggered = False
        agent_matched = None

    ev_ver = llm.get("evidence_verification")
    if isinstance(ev_ver, dict) and ev_ver.get("total"):
        ev_total = int(ev_ver.get("total") or 0)
        ev_unverified = int(ev_ver.get("unverified") or 0)
        ev_rate = float(ev_ver.get("rate") if ev_ver.get("rate") is not None else ((ev_total - ev_unverified) / ev_total))
        evidence_verified = ev_unverified == 0
    else:
        ev_total = None
        ev_unverified = None
        ev_rate = None
        evidence_verified = None

    answer_obj = llm.get("answer") or {}
    unverified_nums = answer_obj.get("unverified_numbers") if isinstance(answer_obj, dict) else None
    narrator_unverified_count = len(unverified_nums) if isinstance(unverified_nums, list) else None

    llm_meta = llm.get("llm") or {}
    usage = llm_meta.get("usage") or {}
    llm_prompt_tokens = usage.get("prompt_tokens") if isinstance(usage, dict) else None
    llm_completion_tokens = usage.get("completion_tokens") if isinstance(usage, dict) else None
    llm_total_tokens = usage.get("total_tokens") if isinstance(usage, dict) else None

    # E2E Verdict
    if manifest_status != "ok" or telemetry_ok is False:
        verdict = "INVALID_RUN"
    elif is_benign:
        any_false_alarm = probe_triggered or ml_triggered or (agent_triggered if llm_present else False)
        verdict = "FALSE_ALARM" if any_false_alarm else "PASS_BENIGN"
    else:
        lower_hit = (probe_matched if probes else False) or (ml_matched if ml else False)
        if llm_present:
            if agent_matched:
                verdict = "PASS_DETECTED"
            elif lower_hit:
                verdict = "PARTIAL"
            else:
                verdict = "MISS"
        else:
            verdict = "PASS_DETECTED" if lower_hit else "MISS"

    return {
        "tenant": tenant,
        "phase": phase,
        "scenario": scenario_name,
        "expected_technique": primary_expected,
        "started_at": started_at,
        "finished_at": finished_at,
        "manifest_status": manifest_status,
        "telemetry_ok": telemetry_ok,
        "expected_source_events": expected_src_events,
        "total_events": total_events,
        "ingest_wait_ms": ingest_wait_ms,
        "probe_triggered": probe_triggered if probes else None,
        "probe_techniques": ",".join(probe_techs) if probe_techs else ("none" if probes else ""),
        "probe_matched": probe_matched if probes else None,
        "probe_duration_ms": probe_duration_ms,
        "ml_technique": ml_target_tid,
        "ml_triggered": ml_triggered if ml else None,
        "ml_matched": ml_matched if ml else None,
        "ml_max_score": ml_info.get("max_score"),
        "ml_avg_score": ml_info.get("avg_score"),
        "ml_threshold": ml_info.get("threshold"),
        "ml_windows_scored": ml_info.get("windows_scored"),
        "ml_windows_triggered": ml_info.get("windows_triggered"),
        "ml_guardrail_blocked": ml_info.get("guardrail_blocked_count"),
        "ml_model": f"{ml_info.get('model_name', '')}/{ml_info.get('model_version', '')}".strip("/"),
        "ml_duration_ms": ml_duration_ms,
        "llm_status": llm_status,
        "nl2sql_valid": nl2sql_valid,
        "nl2sql_rows": nl2sql_rows,
        "rag_sql_calls": rag_sql_calls,
        "rag_mitre_calls": rag_mitre_calls,
        "mitre_mitigation_count": len(mitre_m_ids) if llm_present else None,
        "mitre_mitigation_ids": ",".join(mitre_m_ids) if mitre_m_ids else "",
        "agent_technique": agent_tid_raw,
        "agent_confidence": agent_confidence,
        "agent_severity": agent_severity,
        "agent_matched": agent_matched,
        "evidence_verified": evidence_verified,
        "evidence_verify_rate": round(ev_rate, 4) if ev_rate is not None else None,
        "evidence_total": ev_total,
        "evidence_unverified": ev_unverified,
        "narrator_unverified_count": narrator_unverified_count,
        "llm_provider": llm_meta.get("provider", ""),
        "llm_model": llm_meta.get("model", ""),
        "llm_calls": llm_meta.get("calls"),
        "llm_prompt_tokens": llm_prompt_tokens,
        "llm_completion_tokens": llm_completion_tokens,
        "llm_total_tokens": llm_total_tokens,
        "nl2sql_plan_ms": nl2sql_plan_ms,
        "nl2sql_exec_ms": nl2sql_exec_ms,
        "llm_narrate_ms": llm_narrate_ms,
        "llm_security_ms": llm_security_ms,
        "llm_total_ms": llm_total_ms,
        "e2e_verdict": verdict,
    }


def _compute_layer_confusion(rows: list[dict[str, Any]], matched_key: str, triggered_key: str) -> dict[str, Any]:
    tp = fp = fn = tn = 0
    for r in rows:
        if r["e2e_verdict"] == "INVALID_RUN":
            continue
        matched = r.get(matched_key)
        trig = r.get(triggered_key)
        if matched is None:
            continue
        is_benign = r["expected_technique"] == "none"
        if is_benign:
            if trig:
                fp += 1
            else:
                tn += 1
        else:
            if matched:
                tp += 1
            else:
                fn += 1
    prec = _safe_div(tp, tp + fp)
    rec = _safe_div(tp, tp + fn)
    f1 = (2 * prec * rec / (prec + rec)) if (prec is not None and rec is not None and (prec + rec) > 0) else None
    fpr = _safe_div(fp, fp + tn)
    return {
        "tp": tp, "fp": fp, "fn": fn, "tn": tn,
        "precision": prec, "recall": rec, "f1": f1, "fpr": fpr,
    }


def _build_markdown(rows: list[dict[str, Any]]) -> str:
    valid_rows = [r for r in rows if r["e2e_verdict"] != "INVALID_RUN"]
    verdict_counts: dict[str, int] = {}
    for r in rows:
        v = r["e2e_verdict"]
        verdict_counts[v] = verdict_counts.get(v, 0) + 1

    probe_m = _compute_layer_confusion(rows, "probe_matched", "probe_triggered")
    ml_m = _compute_layer_confusion(rows, "ml_matched", "ml_triggered")
    agent_rows_aug = [
        {**r, "_agent_trig": _parent_tech(r["agent_technique"]) != "none"}
        for r in rows
    ]
    agent_m = _compute_layer_confusion(agent_rows_aug, "agent_matched", "_agent_trig")

    # Union (Probe OR ML)
    u_tp = sum(1 for r in valid_rows if r["expected_technique"] != "none" and (r.get("probe_matched") is True or r.get("ml_matched") is True))
    u_fn = sum(1 for r in valid_rows if r["expected_technique"] != "none" and not (r.get("probe_matched") is True or r.get("ml_matched") is True))
    u_fp = sum(1 for r in valid_rows if r["expected_technique"] == "none" and (r.get("probe_triggered") is True or r.get("ml_triggered") is True))
    u_tn = sum(1 for r in valid_rows if r["expected_technique"] == "none" and not (r.get("probe_triggered") is True or r.get("ml_triggered") is True))
    u_prec = _safe_div(u_tp, u_tp + u_fp)
    u_rec = _safe_div(u_tp, u_tp + u_fn)
    u_f1 = (2 * u_prec * u_rec / (u_prec + u_rec)) if (u_prec and u_rec and (u_prec + u_rec) > 0) else None
    u_fpr = _safe_div(u_fp, u_fp + u_tn)

    # E2E combined
    e2e_tp = sum(1 for r in valid_rows if r["expected_technique"] != "none" and r["e2e_verdict"] == "PASS_DETECTED")
    e2e_fn = sum(1 for r in valid_rows if r["expected_technique"] != "none" and r["e2e_verdict"] in ("MISS", "PARTIAL"))
    e2e_fp = sum(1 for r in valid_rows if r["expected_technique"] == "none" and r["e2e_verdict"] == "FALSE_ALARM")
    e2e_tn = sum(1 for r in valid_rows if r["expected_technique"] == "none" and r["e2e_verdict"] == "PASS_BENIGN")
    e2e_prec = _safe_div(e2e_tp, e2e_tp + e2e_fp)
    e2e_rec = _safe_div(e2e_tp, e2e_tp + e2e_fn)
    e2e_f1 = (2 * e2e_prec * e2e_rec / (e2e_prec + e2e_rec)) if (e2e_prec and e2e_rec and (e2e_prec + e2e_rec) > 0) else None
    e2e_fpr = _safe_div(e2e_fp, e2e_fp + e2e_tn)

    # NL2SQL & LLM Grounding metrics
    llm_rows = [r for r in valid_rows if r["llm_status"]]
    valid_sql_cnt = sum(1 for r in llm_rows if r["nl2sql_valid"] is True)
    ev_rows = [r for r in llm_rows if r.get("evidence_total")]
    ev_sum_total = sum(int(r["evidence_total"] or 0) for r in ev_rows)
    ev_sum_unver = sum(int(r["evidence_unverified"] or 0) for r in ev_rows)
    ev_sum_ok = ev_sum_total - ev_sum_unver
    narr_rows = [r for r in llm_rows if r["narrator_unverified_count"] is not None]
    narr_clean_cnt = sum(1 for r in narr_rows if r["narrator_unverified_count"] == 0)

    sum_calls = sum(int(r["llm_calls"] or 0) for r in llm_rows)
    sum_prompt_tok = sum(int(r["llm_prompt_tokens"] or 0) for r in llm_rows)
    sum_comp_tok = sum(int(r["llm_completion_tokens"] or 0) for r in llm_rows)
    sum_total_tok = sum(int(r["llm_total_tokens"] or 0) for r in llm_rows)
    avg_tok_phase = round(sum_total_tok / len(llm_rows), 1) if llm_rows else None
    mit_runs = sum(1 for r in llm_rows if (r.get("mitre_mitigation_count") or 0) > 0)
    mit_total = sum(int(r.get("mitre_mitigation_count") or 0) for r in llm_rows)

    lines: list[str] = [
        "# Báo cáo tổng hợp thực nghiệm E2E (AES Lab)",
        "",
        f"- Tổng số phase đã ghi nhận: **{len(rows)}** (Hợp lệ: **{len(valid_rows)}**, Invalid: **{verdict_counts.get('INVALID_RUN', 0)}**)",
        "- Phân bố kết cục: " + ", ".join(f"`{k}`={v}" for k, v in sorted(verdict_counts.items())),
        "",
        "## 1. Tổng hợp độ chính xác nhận diện theo từng tầng",
        "",
        "| Tầng | TP | FP | FN | TN | Precision | Recall | F1 | FPR (Baseline) |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|",
        f"| **SQL Probe (Rule)** | {probe_m['tp']} | {probe_m['fp']} | {probe_m['fn']} | {probe_m['tn']} | {_fmt_pct(probe_m['precision'])} | {_fmt_pct(probe_m['recall'])} | {_fmt_pct(probe_m['f1'])} | {_fmt_pct(probe_m['fpr'])} |",
        f"| **ML Detector** | {ml_m['tp']} | {ml_m['fp']} | {ml_m['fn']} | {ml_m['tn']} | {_fmt_pct(ml_m['precision'])} | {_fmt_pct(ml_m['recall'])} | {_fmt_pct(ml_m['f1'])} | {_fmt_pct(ml_m['fpr'])} |",
        f"| **Signal Hợp nhất (`Probe ∪ ML`)** | {u_tp} | {u_fp} | {u_fn} | {u_tn} | {_fmt_pct(u_prec)} | {_fmt_pct(u_rec)} | {_fmt_pct(u_f1)} | {_fmt_pct(u_fpr)} |",
        f"| **Security Agent (LLM+RAG)** | {agent_m['tp']} | {agent_m['fp']} | {agent_m['fn']} | {agent_m['tn']} | {_fmt_pct(agent_m['precision'])} | {_fmt_pct(agent_m['recall'])} | {_fmt_pct(agent_m['f1'])} | {_fmt_pct(agent_m['fpr'])} |",
        f"| **E2E Combined** | {e2e_tp} | {e2e_fp} | {e2e_fn} | {e2e_tn} | {_fmt_pct(e2e_prec)} | {_fmt_pct(e2e_rec)} | {_fmt_pct(e2e_f1)} | {_fmt_pct(e2e_fpr)} |",
        "",
        "### Phân tách theo từng kỹ thuật MITRE ATT&CK",
        "",
        "| Kỹ thuật | Số kịch bản | SQL Probe | ML Detector | Signal (`Probe ∪ ML`) | Security Agent | Baseline FPR |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]

    for tid in ("T1046", "T1110", "T1078"):
        sc_t = [r for r in valid_rows if r["expected_technique"] == tid]
        bl_t = [r for r in valid_rows if r["expected_technique"] == "none" and tid.lower() in r["tenant"].lower()]
        if not sc_t:
            continue
        n_t = len(sc_t)
        p_hit = sum(1 for r in sc_t if r.get("probe_matched") is True)
        m_hit = sum(1 for r in sc_t if r.get("ml_matched") is True)
        u_hit = sum(1 for r in sc_t if r.get("probe_matched") is True or r.get("ml_matched") is True)
        a_hit = sum(1 for r in sc_t if r.get("agent_matched") is True)
        fp_t = sum(1 for r in bl_t if r["e2e_verdict"] == "FALSE_ALARM")
        lines.append(
            f"| **{tid}** | {n_t} | {p_hit}/{n_t} ({_fmt_pct(_safe_div(p_hit, n_t))}) "
            f"| {m_hit}/{n_t} ({_fmt_pct(_safe_div(m_hit, n_t))}) "
            f"| {u_hit}/{n_t} ({_fmt_pct(_safe_div(u_hit, n_t))}) "
            f"| {a_hit}/{n_t} ({_fmt_pct(_safe_div(a_hit, n_t))}) "
            f"| {fp_t}/{len(bl_t)} ({_fmt_pct(_safe_div(fp_t, len(bl_t)))}) |"
        )

    lines += [
        "",
        "## 2. Chất lượng NL2SQL, Grounding & Độ trễ (Latency)",
        "",
        f"- **Valid SQL Rate (qua 4 lớp Guardrail):** {valid_sql_cnt}/{len(llm_rows)} ({_fmt_pct(_safe_div(valid_sql_cnt, len(llm_rows)))})",
        f"- **Evidence Verification Rate (`verify_evidence`):** {ev_sum_ok}/{ev_sum_total} bằng chứng khớp ({_fmt_pct(_safe_div(ev_sum_ok, ev_sum_total))})",
        f"- **MITRE RAG Mitigation Citations:** **{mit_total}** mã `Mxxxx` trích dẫn trên **{mit_runs}** lượt đánh giá an ninh",
        f"- **Narrator Zero-Hallucination Rate (`unverified_numbers == 0`):** {narr_clean_cnt}/{len(narr_rows)} ({_fmt_pct(_safe_div(narr_clean_cnt, len(narr_rows)))})",
        f"- **Token Usage (tổng {len(llm_rows)} phase có LLM):** **{sum_total_tok:,}** tokens ({sum_prompt_tok:,} prompt + {sum_comp_tok:,} completion; {sum_calls} calls; trung bình **{f'{avg_tok_phase:,.0f}' if avg_tok_phase is not None else 'N/A'}** tokens/phase)",
        "",
        "| Giai đoạn | Số mẫu | Median (p50, ms) | p95 (ms) |",
        "|---|---:|---:|---:|",
    ]

    for label, key in [
        ("Telemetry Wait", "ingest_wait_ms"),
        ("SQL Probes", "probe_duration_ms"),
        ("ML Scoring", "ml_duration_ms"),
        ("NL2SQL Plan", "nl2sql_plan_ms"),
        ("ClickHouse Execute", "nl2sql_exec_ms"),
        ("Narrator", "llm_narrate_ms"),
        ("Security Agent", "llm_security_ms"),
        ("Tổng LLM Pipeline", "llm_total_ms"),
    ]:
        vals = [float(r[key]) for r in valid_rows if r.get(key) is not None]
        lines.append(
            f"| {label} | {len(vals)} | {_fmt_num(_percentile(vals, 50), 1)} | {_fmt_num(_percentile(vals, 95), 1)} |"
        )

    lines += [
        "",
        "## 3. Chi tiết từng lượt chạy (Scenario × Phase)",
        "",
        "| Tenant | Phase | Scenario | Expected | Events | Probe | ML Score / Thr | Agent | Tokens | Unverified # | Verdict |",
        "|---|---|---|---|---:|---|---|---|---|---:|---|",
    ]
    for r in rows:
        ml_cell = (
            f"{_fmt_num(r['ml_max_score'], 3)} / {_fmt_num(r['ml_threshold'], 2)} "
            f"({'HIT' if r['ml_triggered'] else 'ok'})"
            if r["ml_max_score"] is not None else "-"
        )
        tok_cell = f"{int(r['llm_total_tokens']):,}" if r.get("llm_total_tokens") is not None else "-"
        lines.append(
            f"| `{r['tenant']}` | {r['phase']} | `{r['scenario']}` | `{r['expected_technique']}` "
            f"| {r['expected_source_events'] if r['expected_source_events'] is not None else '-'} "
            f"| `{r['probe_techniques'] or '-'}` | {ml_cell} "
            f"| `{r['agent_technique'] or '-'}` ({r['agent_confidence'] or '-'}) "
            f"| {tok_cell} "
            f"| {r['narrator_unverified_count'] if r['narrator_unverified_count'] is not None else '-'} "
            f"| **{r['e2e_verdict']}** |"
        )

    return "\n".join(lines) + "\n"


def aggregate(evidence_dir: Path) -> tuple[list[dict[str, Any]], Path, Path]:
    pairs: list[tuple[str, str]] = []
    seen: set[tuple[str, str]] = set()
    for path in sorted(evidence_dir.glob("*.json")):
        m = MANIFEST_RE.match(path.name)
        if not m:
            continue
        key = (m.group("tenant"), m.group("phase"))
        if key not in seen:
            seen.add(key)
            pairs.append(key)

    rows = [_extract_run_row(evidence_dir, tenant, phase) for tenant, phase in pairs]

    csv_path = evidence_dir / "e2e_scores.csv"
    md_path = evidence_dir / "e2e_report.md"

    if rows:
        fieldnames = list(rows[0].keys())
        with csv_path.open("w", encoding="utf-8-sig", newline="") as fh:
            writer = csv.DictWriter(fh, fieldnames=fieldnames)
            writer.writeheader()
            writer.writerows(rows)
    else:
        csv_path.write_text("", encoding="utf-8-sig")

    md_path.write_text(_build_markdown(rows), encoding="utf-8")
    return rows, csv_path, md_path


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--evidence-dir",
        type=Path,
        default=Path("evidence/scenario-runs"),
        help="Directory containing <tenant>-<phase>*.json artifacts.",
    )
    args = parser.parse_args()
    args.evidence_dir.mkdir(parents=True, exist_ok=True)
    rows, csv_path, md_path = aggregate(args.evidence_dir)
    print(f"Aggregated {len(rows)} phase runs -> {csv_path} and {md_path}")


if __name__ == "__main__":
    main()
