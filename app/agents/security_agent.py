"""Security Agent — đọc số liệu tổng hợp, ánh xạ vào MITRE ATT&CK.

Luồng:

    khoảng thời gian
      -> chạy 3 phép kiểm tra phát hiện (SQL viết sẵn, KHÔNG do AI sinh)
      -> lấy tri thức MITRE cho đúng kỹ thuật đã kích hoạt
      -> VÒNG LẶP CÔNG CỤ: tác tử tự đi hỏi thêm
           correlate_entity  — "IP này còn làm gì khác một giờ trước đó?"
           check_baseline    — "với máy này thì thế có bất thường không?"
           run_probe         — "giai đoạn trước có xảy ra sớm hơn không?"
      -> nộp kết luận qua submit_assessment
      -> kiểm tra chống bịa số
      -> kết luận có cấu trúc

Vòng lặp công cụ là khác biệt giữa một bộ DIỄN GIẢI kết quả và một tác tử SUY
LUẬN. Không có nó, tác tử chỉ đọc lại bảng số người ta đưa cho; có nó, nó tự
phát hiện ra rằng ba việc rời rạc là ba giai đoạn của cùng một cuộc tấn công.

Tác tử KHÔNG BAO GIỜ thấy dòng log thô. Nó chỉ nhận bảng số liệu đã qua
`to_llm_context()`, tức đã được chứng minh là chỉ-tổng-hợp.
"""

from __future__ import annotations

import datetime as dt
import pathlib
import re
from dataclasses import dataclass, field
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.agents.assessment import (IN_SCOPE, ChainStep, Evidence,  # noqa: F401
                                   RecommendedAction, SecurityAssessment)
from app.config import Settings, settings as default_settings
from app.detect.probes import ProbeResult, probe_ml_scores, run_all
from app.llm.base import LLMError, LLMProvider, system, user
from app.ml.settings_store import get_tenant_ml_modes
from app.query.results import to_llm_context
from app.rag import knowledge
from app.tools.base import ToolCallLog, ToolContext
from app.tools.loop import run_agent_loop
from app.tools.security_tools import build_security_registry

PROMPTS = pathlib.Path(__file__).resolve().parents[2] / "prompts"

@dataclass
class EvidenceReport:
    total: int
    unverified: int
    details: list[str] = field(default_factory=list)

    @property
    def rate(self) -> float:
        return 1.0 if self.total == 0 else 1 - self.unverified / self.total


_NUM_RE = re.compile(r"(?<![A-Za-z0-9_.-])(?:-?\d+(?:\.\d+)?)(?![A-Za-z0-9_.-])")


def _collect_aggregate_numbers(res) -> set[float]:
    vals: set[float] = set()
    if res is not None and getattr(res, "rows", None):
        for row in res.rows:
            for cell in row:
                if isinstance(cell, bool):
                    continue
                if isinstance(cell, (int, float)):
                    vals.add(float(cell))
    return vals


def _collect_numeric_values(p: ProbeResult) -> set[float]:
    return _collect_aggregate_numbers(p.result)


def _collect_tool_numbers(messages) -> dict[str, set[float]]:
    """Extract numeric values ONLY from verified tool output messages in run_agent_loop."""
    out: dict[str, set[float]] = {}
    for m in (messages or ()):
        if getattr(m, "role", None) != "user":
            continue
        content = getattr(m, "content", "") or ""
        if not content.startswith("Kết quả của "):
            continue
        head, _, body = content.partition(":\n")
        if not body:
            continue
        tool_name = head.removeprefix("Kết quả của ").strip()
        nums: set[float] = set()
        for tok in _NUM_RE.findall(body):
            try:
                nums.add(float(tok))
            except ValueError:
                continue
        if nums:
            out.setdefault(tool_name, set()).update(nums)
    return out


def verify_evidence(a: SecurityAssessment,
                    probes: list[ProbeResult],
                    ml_probes: list[ProbeResult] | None = None,
                    main_result=None,
                    tool_messages=None) -> EvidenceReport:
    """Mọi con số AI trích dẫn phải THỰC SỰ xuất hiện trong kết quả phép kiểm tra,
    kết quả truy vấn Data Agent, hoặc đầu ra công cụ chỉ-đọc (correlate_entity,
    check_baseline, run_probe).

    Biện pháp rẻ và nguyên bản, nên đặt tên là một đóng góp trong báo cáo: nó
    biến câu hỏi *"AI có bịa không?"* từ một cái khoát tay thành MỘT CON SỐ.

    Và nó làm được chính vì kết luận có cấu trúc — thêm một lập luận nữa cho
    thiết kế structured output.
    """
    pools: dict[str, set[float]] = {}
    for p in probes:
        pools.setdefault(p.technique_id, set()).update(_collect_numeric_values(p))
    for mp in (ml_probes or ()):
        mvals = _collect_numeric_values(mp)
        pools.setdefault(mp.technique_id, set()).update(mvals)
        pools.setdefault(f"ML_{mp.technique_id}", set()).update(mvals)

    extra_vals: set[float] = set()
    main_vals = _collect_aggregate_numbers(main_result)
    if main_vals:
        pools.setdefault("query", set()).update(main_vals)
        pools.setdefault("data_agent", set()).update(main_vals)
        extra_vals.update(main_vals)

    for tool_name, tvals in _collect_tool_numbers(tool_messages).items():
        pools.setdefault(tool_name, set()).update(tvals)
        extra_vals.update(tvals)

    all_vals = set().union(*pools.values()) if pools else set()
    unverified: list[str] = []

    for ev in a.evidence:
        pool = pools.get(ev.source_probe, set())
        if pool:
            search_pool = pool | extra_vals
        else:
            search_pool = all_vals
        ok = any(abs(ev.observed_value - v) <= max(1e-6, abs(v) * 1e-4)
                 for v in search_pool)
        if not ok:
            unverified.append(
                f"{ev.signal}={ev.observed_value} (nêu nguồn {ev.source_probe})")

    rep = EvidenceReport(total=len(a.evidence), unverified=len(unverified),
                         details=unverified)
    if unverified:
        # Hạ độ tin cậy thay vì loại bỏ kết luận: con số sai có thể do làm tròn,
        # nhưng nó vẫn là dấu hiệu tác tử không bám sát dữ liệu.
        a.confidence = "low"
        a.false_positive_considerations += (
            f" [HỆ THỐNG] {len(unverified)} giá trị trích dẫn không kiểm chứng "
            f"được với kết quả phép kiểm tra ({'; '.join(unverified[:3])}); "
            f"độ tin cậy bị hạ xuống.")
    return rep


@dataclass
class SecurityResult:
    status: str                       # ok | none | failed
    assessment: SecurityAssessment | None = None
    probes: list[ProbeResult] = field(default_factory=list)
    ml_probes: list[ProbeResult] = field(default_factory=list)
    evidence_report: EvidenceReport | None = None
    knowledge_chunks: int = 0
    tool_calls: list[ToolCallLog] = field(default_factory=list)
    error: str = ""
    llm_calls: int = 0


def _render_probes(probes: list[ProbeResult]) -> str:
    parts = []
    for p in probes:
        if not p.triggered or p.result is None:
            continue
        parts.append(
            f"### {p.technique_id} — {p.name}\n"
            f"Chữ ký: {p.signature}\n"
            f"Ngưỡng: {p.thresholds}\n"
            f"Quan sát được:\n{to_llm_context(p.result)}")
    return "\n\n".join(parts) if parts else "(không phép kiểm tra nào kích hoạt)"


def _render_ml_probes(ml_probes: list[ProbeResult], modes: dict[str, str]) -> str:
    parts = []
    for p in ml_probes:
        if not p.triggered or p.result is None:
            continue
        mode = modes.get(p.technique_id, "advisory")
        parts.append(
            f"### ML_{p.technique_id} — {p.name} [chế độ: {mode}]\n"
            f"Mô tả: {p.signature}\n"
            f"Quan sát ML:\n{to_llm_context(p.result)}")
    return "\n\n".join(parts) if parts else "(không có tín hiệu ML nào kích hoạt hoặc đang ở chế độ shadow)"


def _render_findings(findings: list[dict] | None) -> str:
    """Kết luận các lượt trước trong cùng phiên chat (mục 8B.6).

    Nhờ khối này mà câu chuyện ba giai đoạn dựng DẦN qua cuộc hội thoại: chuyên
    viên hỏi ba câu rời rạc, tới câu thứ ba hệ thống nói "ba việc anh vừa hỏi
    là ba giai đoạn của cùng một cuộc tấn công".
    """
    if not findings:
        return "(đây là lượt đầu của phiên)"
    lines = []
    for f in findings[-5:]:
        ents = ", ".join(str(e) for e in (f.get("entities") or [])[:3])
        lines.append(f"- Lượt {f.get('turn')}: {f.get('technique_id')} "
                     f"(tin cậy {f.get('confidence')}) — {ents}")
    lines.append(
        "\nNếu kết luận lượt này liên quan tới CÙNG thực thể và nối tiếp về "
        "thời gian, hãy trình bày như MỘT chiến dịch tấn công có giai đoạn và "
        "điền đầy đủ `attack_chain`.")
    return "\n".join(lines)


def analyse(provider: LLMProvider, *, tenant: str,
            t0: dt.datetime, t1: dt.datetime,
            user_prompt: str = "",
            main_result=None,
            prior_findings: list[dict] | None = None,
            cfg: Settings | None = None,
            ch_host: str | None = None,
            ch_port: int | None = None,
            source_systems: list[str] | None = None) -> SecurityResult:
    cfg = cfg or default_settings
    # Chỉ xét đúng các nguồn người dùng đang hỏi. Trước đây phép kiểm tra chạy
    # trên MỌI nguồn: hỏi về log tường lửa mà kết luận lại nói về một IP dò
    # mật khẩu SSH — đúng dữ liệu nhưng sai câu hỏi.
    probes = run_all(tenant, t0, t1, sources=source_systems,
                     host=ch_host, port=ch_port)
    triggered = [p for p in probes if p.triggered]

    # Tín hiệu ML chỉ được đọc khi ML bật VÀ kỹ thuật ở chế độ advisory / hybrid.
    # Ở chế độ shadow (hoặc khi tắt), tuyệt đối không đụng bảng ML.
    ml_modes: dict[str, str] = {}
    ml_probes: list[ProbeResult] = []
    if cfg.ml_shadow_enabled:
        ml_modes = get_tenant_ml_modes(tenant, cfg=cfg)
        hybrid_tids = [t for t in ("T1046", "T1110", "T1078")
                       if ml_modes.get(t) == "hybrid"]
        advisory_tids = [t for t in ("T1046", "T1110", "T1078")
                         if ml_modes.get(t) == "advisory"]
        ml_to_query = list(hybrid_tids)
        if triggered:
            for t in advisory_tids:
                if t not in ml_to_query:
                    ml_to_query.append(t)
        if ml_to_query:
            ml_probes = probe_ml_scores(
                tenant, t0, t1,
                sources=source_systems,
                techniques=ml_to_query,
                host=ch_host,
                port=ch_port,
            )

    triggered_ml = [p for p in ml_probes if p.triggered]
    triggered_hybrid_ml = [p for p in triggered_ml
                           if ml_modes.get(p.technique_id) == "hybrid"]

    if not triggered and not triggered_hybrid_ml:
        # Không kích hoạt gì thì KHÔNG gọi LLM. Tiết kiệm một vòng gọi, và
        # quan trọng hơn: không tạo cơ hội cho tác tử bịa ra một kết luận từ
        # dữ liệu trống.
        return SecurityResult(status="none", probes=probes, ml_probes=ml_probes)

    tids = list(dict.fromkeys(
        [p.technique_id for p in triggered]
        + [p.technique_id for p in triggered_ml]
    ))
    chunks = knowledge.retrieve(tids)

    tpl = (PROMPTS / "security_agent.system.md").read_text(encoding="utf-8")
    mits = knowledge.mitigations(tids)
    sys_text = (tpl
                .replace("{probe_results}", _render_probes(probes))
                .replace("{ml_signals}", _render_ml_probes(triggered_ml, ml_modes))
                .replace("{attack_knowledge}", knowledge.render(chunks))
                .replace("{mitigations}",
                         "\n".join(f"- {m['id']} {m['name']} "
                                   f"(cho {m['technique_id']})" for m in mits)
                         or "(không có)")
                .replace("{window}", f"{t0:%Y-%m-%d %H:%M} -> {t1:%Y-%m-%d %H:%M} UTC")
                .replace("{prior_findings}", _render_findings(prior_findings)))

    msgs = [system(sys_text)]
    if user_prompt:
        msgs.append(user(f"Câu hỏi của chuyên viên: {user_prompt}"))
    if main_result is not None:
        msgs.append(user(f"Kết quả truy vấn của chuyên viên:\n"
                         f"{to_llm_context(main_result)}"))
    msgs.append(user("Hãy tra thêm nếu cần, rồi gọi submit_assessment."))

    # ── Vòng lặp công cụ ────────────────────────────────────────────
    # Tác tử tự đi hỏi thêm thay vì chỉ diễn giải bảng số có sẵn.
    # `now = t1`: mọi công cụ nhìn lui từ cuối khoảng đang xét, không phải từ
    # giờ máy tính — cùng lý do với TimeAnchor ở mục 4.4 (dữ liệu là log lịch
    # sử, lấy giờ máy tính thì mọi phép nhìn lui đều trả về rỗng).
    registry = build_security_registry()
    tctx = ToolContext(tenant=tenant, catalog=None, now=t1,
                       ch_host=ch_host, ch_port=ch_port,
                       extra={"source_systems": source_systems or []})
    out = run_agent_loop(provider, registry, msgs, tctx,
                         max_tool_calls=cfg.security_agent_max_tool_calls)

    if out.status != "submitted":
        return SecurityResult(
            status="failed", probes=probes, ml_probes=ml_probes,
            knowledge_chunks=len(chunks),
            tool_calls=out.calls, llm_calls=out.llm_calls,
            error=out.text[:300] or f"vòng lặp kết thúc: {out.status}")

    a: SecurityAssessment = out.args.assessment
    ev = verify_evidence(
        a,
        probes,
        ml_probes=triggered_ml,
        main_result=main_result,
        tool_messages=out.messages,
    )
    return SecurityResult(status="ok", assessment=a, probes=probes,
                          ml_probes=ml_probes,
                          evidence_report=ev, knowledge_chunks=len(chunks),
                          tool_calls=out.calls, llm_calls=out.llm_calls)
