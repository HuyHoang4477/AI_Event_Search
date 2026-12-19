"""Security Agent ML integration tests (shadow / advisory / hybrid + anti-hallucination)."""

from __future__ import annotations

import datetime as dt
import json

from app.agents import security_agent
from app.agents.assessment import Evidence, SecurityAssessment
from app.agents.security_agent import analyse, verify_evidence
from app.config import Settings
from app.detect.probes import ProbeResult
from app.llm.fake import FakeProvider
from app.query.results import AggregateResult
from app.tools.security_tools import build_security_registry


def _submit_tool(assessment: dict) -> str:
    return json.dumps({"tool": "submit_assessment", "args": {"assessment": assessment}})


def _empty_sql_probes() -> list[ProbeResult]:
    return [
        ProbeResult("T1046", "Network Service Discovery", "Discovery", False, None),
        ProbeResult("T1110", "Brute Force", "Credential Access", False, None),
        ProbeResult("T1078", "Valid Accounts", "Initial Access", False, None),
    ]


def _triggered_sql_t1110() -> list[ProbeResult]:
    res = AggregateResult(
        columns=["source_ip", "so_lan_hong"],
        rows=[["203.0.113.45", 45]],
        row_count=1,
        provenance="signal_probe",
        aggregate_only_verified=True,
    )
    return [
        ProbeResult("T1046", "Network Service Discovery", "Discovery", False, None),
        ProbeResult("T1110", "Brute Force", "Credential Access", True, res),
        ProbeResult("T1078", "Valid Accounts", "Initial Access", False, None),
    ]


def _triggered_ml_t1110(score: float = 0.8657) -> ProbeResult:
    res = AggregateResult(
        columns=["source_ip", "nguon_log", "mo_hinh_ml", "so_cua_so_canh_bao", "diem_ml_toi_da", "nguong_ml"],
        rows=[["45.33.32.156", "sshd_auth", "XGBoost", 1, score, 0.80]],
        row_count=1,
        provenance="ml_probe",
        aggregate_only_verified=True,
    )
    return ProbeResult("T1110", "Brute Force (ML)", "Credential Access", True, res)


def test_shadow_mode_never_calls_ml_probes(monkeypatch):
    t0 = dt.datetime(2026, 12, 12, 10, 0, tzinfo=dt.timezone.utc)
    t1 = dt.datetime(2026, 12, 12, 11, 0, tzinfo=dt.timezone.utc)
    ml_called = []

    monkeypatch.setattr(security_agent, "run_all", lambda *a, **k: _triggered_sql_t1110())
    monkeypatch.setattr(
        security_agent,
        "get_tenant_ml_modes",
        lambda tenant, cfg=None: {"T1046": "shadow", "T1110": "shadow", "T1078": "shadow"},
    )
    monkeypatch.setattr(
        security_agent,
        "probe_ml_scores",
        lambda *a, **k: (ml_called.append(k), [])[1],
    )

    asm = {
        "summary": "IP 203.0.113.45 thử đăng nhập sai 45 lần.",
        "key_points": ["45 lần thất bại từ 203.0.113.45."],
        "technique_id": "T1110.001", "technique_name": "Password Guessing",
        "tactic": "Credential Access", "confidence": "high", "severity": "high",
        "affected_entities": ["203.0.113.45"],
        "evidence": [{"signal": "so_lan_hong", "observed_value": 45, "threshold": 20,
                      "entity": "203.0.113.45", "source_probe": "T1110"}],
        "attack_chain": [], "reasoning": "Vượt ngưỡng 20.", "recommended_actions": [],
    }
    cfg = Settings(ml_shadow_enabled=True)
    res = analyse(FakeProvider([_submit_tool(asm)]), tenant="acme", t0=t0, t1=t1, cfg=cfg)
    assert res.status == "ok"
    assert ml_called == []
    assert res.ml_probes == []


def test_advisory_mode_skips_when_sql_silent_and_attaches_when_sql_triggers(monkeypatch):
    t0 = dt.datetime(2026, 12, 12, 10, 0, tzinfo=dt.timezone.utc)
    t1 = dt.datetime(2026, 12, 12, 11, 0, tzinfo=dt.timezone.utc)
    ml_called = []

    monkeypatch.setattr(
        security_agent,
        "get_tenant_ml_modes",
        lambda tenant, cfg=None: {"T1046": "shadow", "T1110": "advisory", "T1078": "shadow"},
    )
    monkeypatch.setattr(
        security_agent,
        "probe_ml_scores",
        lambda *a, **k: (ml_called.append(k.get("techniques")), [_triggered_ml_t1110(0.8662)])[1],
    )

    # Case 1: SQL silent -> advisory must NOT call ML probe or LLM
    monkeypatch.setattr(security_agent, "run_all", lambda *a, **k: _empty_sql_probes())
    cfg = Settings(ml_shadow_enabled=True)
    res_silent = analyse(FakeProvider([]), tenant="acme", t0=t0, t1=t1, cfg=cfg)
    assert res_silent.status == "none"
    assert ml_called == []

    # Case 2: SQL triggers -> advisory calls ML probe & verifies ML score
    monkeypatch.setattr(security_agent, "run_all", lambda *a, **k: _triggered_sql_t1110())
    asm = {
        "summary": "Phát hiện dò mật khẩu.",
        "key_points": ["45 lần thất bại; ML chấm 0.8662."],
        "technique_id": "T1110", "technique_name": "Brute Force",
        "tactic": "Credential Access", "confidence": "high", "severity": "high",
        "affected_entities": ["203.0.113.45", "45.33.32.156"],
        "evidence": [
            {"signal": "so_lan_hong", "observed_value": 45, "threshold": 20,
             "entity": "203.0.113.45", "source_probe": "T1110"},
            {"signal": "diem_ml_toi_da", "observed_value": 0.8662, "threshold": 0.80,
             "entity": "45.33.32.156", "source_probe": "ML_T1110"},
        ],
        "attack_chain": [], "reasoning": "Cả SQL và ML cùng phát hiện.", "recommended_actions": [],
    }
    res_adv = analyse(FakeProvider([_submit_tool(asm)]), tenant="acme", t0=t0, t1=t1, cfg=cfg)
    assert res_adv.status == "ok"
    assert ml_called == [["T1110"]]
    assert res_adv.evidence_report is not None and res_adv.evidence_report.unverified == 0


def test_hybrid_mode_triggers_investigation_when_sql_probes_silent(monkeypatch):
    t0 = dt.datetime(2026, 12, 12, 10, 0, tzinfo=dt.timezone.utc)
    t1 = dt.datetime(2026, 12, 12, 11, 0, tzinfo=dt.timezone.utc)

    monkeypatch.setattr(security_agent, "run_all", lambda *a, **k: _empty_sql_probes())
    monkeypatch.setattr(
        security_agent,
        "get_tenant_ml_modes",
        lambda tenant, cfg=None: {"T1046": "shadow", "T1110": "hybrid", "T1078": "shadow"},
    )
    monkeypatch.setattr(
        security_agent,
        "probe_ml_scores",
        lambda *a, **k: [_triggered_ml_t1110(0.8657)],
    )

    asm = {
        "summary": "Phát hiện dò mật khẩu chậm từ 45.33.32.156 qua ML.",
        "key_points": ["Điểm ML 0.8657 vượt ngưỡng 0.80."],
        "technique_id": "T1110", "technique_name": "Brute Force",
        "tactic": "Credential Access", "confidence": "medium", "severity": "medium",
        "affected_entities": ["45.33.32.156"],
        "evidence": [
            {"signal": "diem_ml_toi_da", "observed_value": 0.8657, "threshold": 0.80,
             "entity": "45.33.32.156", "source_probe": "ML_T1110"},
        ],
        "attack_chain": [], "reasoning": "Slow brute force dưới ngưỡng SQL 20.",
        "recommended_actions": [],
    }
    cfg = Settings(ml_shadow_enabled=True)
    res = analyse(FakeProvider([_submit_tool(asm)]), tenant="acme", t0=t0, t1=t1, cfg=cfg)
    assert res.status == "ok"
    assert res.assessment is not None and res.assessment.technique_id == "T1110"
    assert res.evidence_report is not None and res.evidence_report.unverified == 0


def test_verify_evidence_catches_fabricated_ml_score():
    ml_probe = _triggered_ml_t1110(0.8657)
    a = SecurityAssessment(
        technique_id="T1110",
        technique_name="Brute Force",
        tactic="Credential Access",
        confidence="high",
        severity="high",
        affected_entities=["45.33.32.156"],
        evidence=[
            Evidence(
                signal="diem_ml_toi_da",
                observed_value=0.9512,  # hallucinated score (actual was 0.8657)!
                threshold=0.80,
                entity="45.33.32.156",
                source_probe="ML_T1110",
            )
        ],
        reasoning="Bịa xác suất.",
    )
    rep = verify_evidence(a, _empty_sql_probes(), ml_probes=[ml_probe])
    assert rep.unverified == 1
    assert a.confidence == "low"
    assert "[HỆ THỐNG]" in a.false_positive_considerations


def test_verify_evidence_accepts_main_result_and_tool_outputs():
    from app.llm.base import assistant, user

    sql_probes = _triggered_sql_t1110()
    main_res = AggregateResult(
        columns=["source_system", "event_count"],
        rows=[["zeek_conn", 111]],
        row_count=1,
        provenance="data_agent",
        aggregate_only_verified=True,
    )
    tool_msgs = [
        assistant("fake 7777"),
        user("Kết quả của correlate_entity:\nsu_kien_mang | cong_dich_khac_nhau\n90 | 30"),
    ]
    a = SecurityAssessment(
        technique_id="T1110",
        technique_name="Brute Force",
        tactic="Credential Access",
        confidence="high",
        severity="high",
        affected_entities=["203.0.113.45"],
        evidence=[
            Evidence(signal="so_lan_hong", observed_value=45, entity="203.0.113.45", source_probe="T1110"),
            Evidence(signal="event_count", observed_value=111, entity="zeek_conn", source_probe="T1110"),
            Evidence(signal="su_kien_mang", observed_value=90, entity="203.0.113.45", source_probe="correlate_entity"),
            Evidence(signal="cong_dich_khac_nhau", observed_value=30, entity="203.0.113.45", source_probe="correlate_entity"),
        ],
        reasoning="Tất cả số liệu đều từ probe, Data Agent và correlate_entity.",
    )
    rep = verify_evidence(a, sql_probes, main_result=main_res, tool_messages=tool_msgs)
    assert rep.unverified == 0
    assert rep.rate == 1.0
    assert a.confidence == "high"

    # Numbers only present in assistant text (7777) must STILL be rejected!
    a_bad = a.model_copy(deep=True)
    a_bad.evidence.append(
        Evidence(signal="fake", observed_value=7777, entity="203.0.113.45", source_probe="correlate_entity")
    )
    rep_bad = verify_evidence(a_bad, sql_probes, main_result=main_res, tool_messages=tool_msgs)
    assert rep_bad.unverified == 1
    assert a_bad.confidence == "low"


def test_security_tools_remain_strictly_read_only():
    reg = build_security_registry()
    reg.assert_read_only()
