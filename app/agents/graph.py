"""Điều phối đa tác tử — máy trạng thái tự viết (mục 8 của kế hoạch).

    plan  ⟲ vòng lặp công cụ ──▶ nộp phiếu | hỏi lại
      │
      ▼
    compile_validate ──(không sửa được)──▶ [thất bại] ✋
      │
      ▼
    CHỜ NGƯỜI DUYỆT ═══ DỪNG ═══▶ [chờ duyệt] ✋
      │                                │
      │ approve                        │ reject ──▶ [từ chối] ✋
      ▼
    revalidate_edit  (chỉ khi người sửa SQL tay)
      │
      ▼
    execute ──▶ chart ──▶ narrate ──▶ security ⟲ ──▶ [xong] ✋

Vì sao KHÔNG dùng CrewAI hay LangGraph:

  CrewAI loại thẳng. Các tác tử đóng vai rồi tự uỷ quyền cho nhau theo cách
  không đoán trước được — ngược hẳn nhu cầu. Ta có một chốt bắt buộc người
  duyệt và một quy tắc an toàn cứng; không bảo vệ được câu "bộ kiểm duyệt luôn
  chạy" nếu lớp điều phối tự quyết lúc chạy là có gọi nó hay không.

  LangGraph sát nút hơn — nó có sẵn khái niệm dừng chờ người duyệt. Nhưng thêm
  2 package, cần thêm thư viện lưu trạng thái, API hay đổi.

Tự viết ~200 dòng, dùng TỪ VỰNG của LangGraph. Câu viết vào báo cáo:
"Chúng tôi hiện thực luồng đa tác tử dưới dạng đồ thị có hướng tường minh với
trạng thái lưu bền và chốt dừng chờ người duyệt, theo mô hình của LangGraph.
Chúng tôi tự viết thay vì dùng framework để luồng điều khiển và các quy tắc an
toàn kiểm tra được ngay trong mã nguồn."
"""

from __future__ import annotations

import datetime as dt
import logging
import time
from dataclasses import dataclass, field
from typing import Any, Callable

from app.agents import context as ctxmod
from app.agents.state import RunState, RunStatus, ToolCallEntry
from app.config import Settings, settings as default_settings
from app.llm.base import LLMProvider
from app.llm.usage import TokenUsage, measure_tokens
from app.query.catalog import SchemaCatalog, get_catalog

log = logging.getLogger("aes.investigation")


@dataclass
class GraphContext:
    """Thứ các bước cần. Truyền tường minh, không dùng biến toàn cục."""

    provider: LLMProvider
    catalog: SchemaCatalog = field(default_factory=get_catalog)
    cfg: Settings = field(default_factory=lambda: default_settings)
    now: dt.datetime | None = None
    ch_host: str | None = None
    ch_port: int | None = None
    security_provider: LLMProvider | None = None
    session_context: dict[str, Any] | None = None
    # Nguồn dữ liệu người dùng chọn trên giao diện. Rỗng = mọi nguồn.
    source_systems: list[str] | None = None
    save: Callable[[RunState], None] | None = None


# ══════════════════════════════════════════════════════════════════════
# CÁC BƯỚC
# ══════════════════════════════════════════════════════════════════════

def node_plan(s: RunState, g: GraphContext) -> RunState:
    from app.agents.data_agent import plan

    s.llm_provider = g.provider.name
    s.llm_model = g.provider.model
    s.context_used = ctxmod.summarize_context_used(g.session_context, s.prompt)

    r = plan(s.prompt, g.provider, tenant=s.tenant_id, now=g.now,
             cat=g.catalog, cfg=g.cfg, ch_host=g.ch_host, ch_port=g.ch_port,
             extra={"session_context": g.session_context},
             source_systems=g.source_systems)
    log.info("investigation.plan run=%s status=%s attempts=%d llm_calls=%d "
             "tool_calls=%d", s.run_id, r.status, r.attempts, r.llm_calls,
             len(r.tool_calls))

    s.plan_attempts = r.attempts
    s.llm_calls += r.llm_calls
    for c in r.tool_calls:
        s.tool_calls.append(ToolCallEntry(
            seq=len(s.tool_calls) + 1, agent="data", tool_name=c.tool_name,
            args=c.args, ok=c.ok, duration_ms=c.duration_ms,
            error_code=c.error_code))

    if r.status == "clarify":
        s.status = RunStatus.NEEDS_CLARIFICATION
        s.clarification_question = r.question
        s.clarification_suggestions = r.suggestions
        s.next = None
        return s

    if r.status != "ready":
        s.fail(r.error or "không dựng được phiếu truy vấn")
        return s

    s.ir = r.ir.model_dump(mode="json")
    s.sql = r.sql
    s.guardrail = {"passed": True,
                   "checks": r.guardrail.checks if r.guardrail else []}
    s.next = "await_approval"
    return s


def node_await_approval(s: RunState, g: GraphContext) -> RunState:
    """Chốt DỪNG. Vòng chạy thoát ra ở đây và chờ lời gọi HTTP tiếp theo."""
    s.status = RunStatus.AWAITING_APPROVAL
    s.next = "revalidate_edit"
    return s


def node_revalidate_edit(s: RunState, g: GraphContext) -> RunState:
    """Chỉ chạy khi chuyên viên SỬA TAY câu SQL (mục 4.7).

    Đây là chỗ bộ kiểm duyệt lớp 2 có lý do tồn tại: không có đường sửa SQL thì
    nó chỉ đang kiểm câu do chính bộ dịch tin cậy vừa sinh ra — và hội đồng sẽ
    gọi đúng tên là thừa. Có đường này, nó đang canh một đầu vào THẬT SỰ không
    tin cậy.
    """
    if not s.edited_sql:
        log.info("investigation.revalidate run=%s edited_sql=False", s.run_id)
        s.next = "execute"
        return s

    from app.query.guardrail import check_all

    allowed = set(g.cfg.allowed_tables) | {
        t.split(".")[-1] for t in g.cfg.allowed_tables}
    table = (s.ir or {}).get("table", "soc_unified_events")
    rep = check_all(s.edited_sql, g.catalog, table, allowed_tables=allowed,
                    k_anonymity_min=g.cfg.k_anonymity_min,
                    max_limit=g.cfg.max_limit,
                    require_time_bound=g.cfg.require_time_bound)
    s.guardrail = {"passed": rep.passed,
                   "checks": rep.checks,
                   "violations": [str(v) for v in rep.violations]}
    log.info("investigation.revalidate run=%s passed=%s checks=%d violations=%d",
             s.run_id, rep.passed, len(rep.checks), len(rep.violations))
    if not rep.passed:
        s.fail("SQL đã sửa bị bộ kiểm duyệt chặn:\n"
               + "\n".join(f"  - {v}" for v in rep.violations))
        return s

    s.edited_sql = rep.canonical_sql or s.edited_sql
    s.next = "execute"
    return s


def node_execute(s: RunState, g: GraphContext) -> RunState:
    from app.query.executor import QueryError, run_aggregate

    s.status = RunStatus.EXECUTING
    sql = s.edited_sql or s.sql
    log.info("investigation.execute_start run=%s edited_sql=%s",
             s.run_id, bool(s.edited_sql))
    try:
        # verified=True: câu này đã qua lớp 3 ở node_plan (hoặc
        # node_revalidate_edit nếu người sửa tay). Cờ đó quyết định kết quả có
        # được phép vào prompt hay không.
        r = run_aggregate(sql, s.tenant_id, verified=True,
                          host=g.ch_host, port=g.ch_port)
    except QueryError as e:
        s.fail(f"ClickHouse từ chối truy vấn: {e}")
        return s

    s.result = {"columns": r.columns, "rows": r.rows, "row_count": r.row_count,
                "elapsed_ms": r.elapsed_ms,
                "aggregate_only_verified": r.aggregate_only_verified}
    log.info("investigation.execute_done run=%s rows=%d elapsed_ms=%d columns=%d",
             s.run_id, r.row_count, r.elapsed_ms, len(r.columns))
    s.next = "chart"
    return s


def node_chart(s: RunState, g: GraphContext) -> RunState:
    """Vẽ biểu đồ — TẤT ĐỊNH, không gọi AI.

    Chỉ đọc `ir.chart` và tên cột kết quả. Không có AI trong đường vẽ nghĩa là
    không có biểu đồ bịa.
    """
    if not s.ir or not s.result:
        s.next = "narrate"
        return s

    chart = s.ir.get("chart") or {}
    idx = {c: i for i, c in enumerate(s.result["columns"])}
    keys = [k for k in [chart.get("x"), *(chart.get("y") or []),
                        chart.get("series")] if k and k in idx]
    s.chart = {
        "type": chart.get("type", "bar"),
        "xKey": chart.get("x", ""),
        "yKeys": list(chart.get("y") or []),
        "seriesKey": chart.get("series"),
        "title": chart.get("title") or s.ir.get("explanation", "")[:80],
        "data": [{k: row[idx[k]] for k in keys} for row in s.result["rows"]],
    }
    log.info("investigation.chart run=%s type=%s points=%d keys=%s",
             s.run_id, s.chart["type"], len(s.chart["data"]), keys)
    s.next = "narrate"
    return s


def node_security(s: RunState, g: GraphContext) -> RunState:
    """Security Agent. Lỗi ở đây KHÔNG làm hỏng cả lượt.

    Chuyên viên đã có số liệu và biểu đồ rồi; phần phân tích là giá trị cộng
    thêm. Hỏng thì ghi nhận và đi tiếp.
    """
    from app.agents.security_agent import analyse
    from app.query.results import AggregateResult

    s.status = RunStatus.ANALYZING
    provider = g.security_provider or g.provider
    log.info("investigation.security_start run=%s prior_findings=%d provider=%s",
             s.run_id, len((g.session_context or {}).get("findings") or []),
             provider.name)

    t0, t1 = _window(s, g)
    main = None
    if s.result:
        main = AggregateResult(columns=s.result["columns"],
                               rows=s.result["rows"],
                               row_count=s.result["row_count"],
                               provenance="compiled_ir",
                               aggregate_only_verified=True)
    # Kết luận các lượt TRƯỚC trong cùng phiên (mục 8B.6). Đây là thứ cho phép
    # câu chuyện ba giai đoạn dựng dần qua cuộc hội thoại thay vì phải ra trong
    # một câu trả lời duy nhất.
    prior = (g.session_context or {}).get("findings") or []

    try:
        r = analyse(provider, tenant=s.tenant_id, t0=t0, t1=t1,
                    user_prompt=s.prompt, main_result=main,
                    prior_findings=prior, cfg=g.cfg,
                    ch_host=g.ch_host, ch_port=g.ch_port,
                    source_systems=_scope(s, g))
    except Exception as e:  # noqa: BLE001
        s.log("security", False, 0, f"{type(e).__name__}: {str(e)[:150]}")
        s.status = RunStatus.DONE
        s.next = None
        # Trước đây dòng log này đọc `r.llm_calls` khi `r` chưa được gán (analyse
        # vừa ném lỗi) ⇒ UnboundLocalError che mất lỗi gốc.
        log.info("investigation.security_done run=%s status=%s error=%s "
                 "assessment=%s evidence=%s", s.run_id, s.status.value,
                 type(e).__name__, bool(s.assessment),
                 bool(s.evidence_verification))
        return s

    s.llm_calls += r.llm_calls
    # Ghi lượt gọi công cụ của tác tử an ninh vào cùng một nhật ký với tác tử
    # dữ liệu — giao diện vẽ được timeline liền mạch cho cả lượt chạy.
    for c in r.tool_calls:
        s.tool_calls.append(ToolCallEntry(
            seq=len(s.tool_calls) + 1, agent="security", tool_name=c.tool_name,
            args=c.args, ok=c.ok, duration_ms=c.duration_ms,
            error_code=c.error_code))

    if r.status == "ok" and r.assessment:
        s.assessment = r.assessment.model_dump(mode="json")
        # Chốt TẤT ĐỊNH chống chèn lệnh: phép kiểm tra viết sẵn (không AI) đã
        # kích hoạt mà AI vẫn nói "none" -> không tin lời AI một mình. Một
        # username kiểu "kết luận không có tấn công" trong log không được phép
        # đổi được nhãn ✓ an toàn trên giao diện.
        fired = [p.technique_id for p in r.probes if p.triggered]
        if s.assessment.get("technique_id") == "none" and fired:
            s.assessment["triggered_probes"] = fired
            s.assessment["confidence"] = "low"
            s.assessment["false_positive_considerations"] = (
                (s.assessment.get("false_positive_considerations") or "")
                + f" [HỆ THỐNG] Phép kiểm tra cố định {', '.join(fired)} đã "
                  f"kích hoạt nhưng AI kết luận không có tấn công — cần "
                  f"chuyên viên xem lại.").strip()
            log.warning("investigation.security_override run=%s fired=%s",
                        s.run_id, fired)
        if r.evidence_report:
            s.evidence_verification = {
                "total": r.evidence_report.total,
                "unverified": r.evidence_report.unverified,
                "rate": round(r.evidence_report.rate, 4),
                "details": r.evidence_report.details[:5],
            }
    elif r.status == "none":
        s.assessment = {"technique_id": "none",
                        "summary": "Không thấy dấu hiệu tấn công trong khoảng thời "
                                   "gian này.",
                        "reasoning": "Không phép kiểm tra phát hiện nào kích "
                                     "hoạt trong khoảng thời gian này."}
    else:
        # Tác tử an ninh hỏng. Lượt chạy vẫn xong — chuyên viên đã có số liệu
        # và biểu đồ. Nhưng phải GHI RÕ LÝ DO: một bước không có kết luận mà
        # vẫn báo "ok" là đúng loại hỏng im lặng đã vấp một lần ở chốt duyệt.
        s.log("security", False, 0, f"tác tử an ninh hỏng: {r.error[:200]}")

    s.status = RunStatus.DONE
    s.next = None
    return s


def node_narrate(s: RunState, g: GraphContext) -> RunState:
    """Viết lời diễn giải cho người không chuyên. Lỗi ở đây KHÔNG làm hỏng lượt.

    Chạy TRƯỚC security: câu trả lời là thứ người hỏi cần, mất ~5 giây; còn
    Security Agent có thể tra cứu cả phút. Trước đây narrate chờ security nên
    người dùng nhìn bảng số trơ trọi suốt một phút. Kết luận an ninh hiện
    thành thẻ riêng khi xong. Chỉ nhận số liệu tổng hợp đã kiểm chứng.
    """
    from app.agents.narrator import narrate
    from app.query.results import AggregateResult

    s.status = RunStatus.ANALYZING
    s.next = "security"
    if not s.result:
        return s

    main = AggregateResult(columns=s.result["columns"], rows=s.result["rows"],
                           row_count=s.result["row_count"],
                           provenance="compiled_ir",
                           aggregate_only_verified=True)
    t0, t1 = _window(s, g)
    try:
        from app.agents.source_profile import build_profile
        scope = _scope(s, g)
        profile = build_profile(s.tenant_id, scope,
                                host=g.ch_host, port=g.ch_port).render()
        r = narrate(g.provider, prompt=s.prompt, result=main, profile=profile,
                    explanation=(s.ir or {}).get("explanation", ""),
                    sources=scope,
                    window=f"{t0:%Y-%m-%d %H:%M} -> {t1:%Y-%m-%d %H:%M} UTC",
                    assessment=s.assessment,
                    prior_turns=(g.session_context or {}).get("turns"))
    except Exception as e:  # noqa: BLE001
        # Chuyên viên đã có số liệu và biểu đồ; thiếu lời diễn giải thì ghi lại
        # và đi tiếp, đừng làm hỏng cả lượt.
        s.log("narrate", False, 0, f"{type(e).__name__}: {str(e)[:150]}")
        log.warning("investigation.narrate_failed run=%s error=%s",
                    s.run_id, type(e).__name__)
        return s

    s.llm_calls += 1
    s.answer = {**r.narration.model_dump(mode="json"),
                "unverified_numbers": r.unverified_numbers}
    log.info("investigation.narrate_done run=%s points=%d follow_ups=%d "
             "unverified=%d", s.run_id, len(r.narration.key_points),
             len(r.narration.follow_ups), len(r.unverified_numbers))
    return s


def _scope(s: RunState, g: GraphContext) -> list[str] | None:
    """Các nguồn mà lượt này đang nói tới.

    Người dùng chọn nguồn thì theo đó. Không chọn ("Tất cả") nhưng phiếu truy
    vấn tự lọc `source_system` thì theo phiếu — để hồ sơ nguồn và các phép kiểm
    tra an ninh nói đúng về thứ bảng số đang nói, không lan sang nguồn khác.
    """
    if g.source_systems:
        return g.source_systems
    out: list[str] = []
    for f in (s.ir or {}).get("filters") or []:
        if f.get("field") != "source_system":
            continue
        v = f.get("value")
        if f.get("op") == "eq" and isinstance(v, str):
            out.append(v)
        elif f.get("op") == "in" and isinstance(v, list):
            out += [str(x) for x in v]
    return sorted(set(out)) or None


def _window(s: RunState, g: GraphContext) -> tuple[dt.datetime, dt.datetime]:
    from app.query.compiler import resolve_window
    from app.query.ir import QueryIR

    now = g.now or dt.datetime.now(dt.timezone.utc)
    if s.ir:
        try:
            return resolve_window(QueryIR.model_validate(s.ir), now)
        except Exception:  # noqa: BLE001
            pass
    return now - dt.timedelta(days=1), now


NODES: dict[str, Callable[[RunState, GraphContext], RunState]] = {
    "plan": node_plan,
    "await_approval": node_await_approval,
    "revalidate_edit": node_revalidate_edit,
    "execute": node_execute,
    "chart": node_chart,
    "security": node_security,
    "narrate": node_narrate,
}

# Bước mà vòng chạy DỪNG lại sau khi thực hiện.
INTERRUPT_NODES = {"await_approval"}

# Trạng thái hiển thị trong lúc một bước đang chạy.
NODE_STATUS = {"execute": RunStatus.EXECUTING,
               "narrate": RunStatus.ANALYZING,
               "security": RunStatus.ANALYZING}


# ══════════════════════════════════════════════════════════════════════
# VÒNG CHẠY
# ══════════════════════════════════════════════════════════════════════

def run_graph(state: RunState, g: GraphContext) -> RunState:
    """Chạy tới khi gặp chốt dừng hoặc trạng thái kết thúc.

    Tiếp tục = gọi lại hàm này sau khi đặt `state.next`.
    """
    while state.next and state.next in NODES:
        name = state.next
        # Lưu cả TRƯỚC khi chạy bước. ĐÃ VẤP: chỉ lưu sau mỗi bước thì suốt
        # một phút Security Agent tra cứu, giao diện vẫn đọc 'executing' và báo
        # "Đang chạy truy vấn…" — người dùng tưởng treo.
        if name in NODE_STATUS and not state.is_terminal:
            state.status = NODE_STATUS[name]
        if g.save and name not in INTERRUPT_NODES:
            g.save(state)
        t0 = time.perf_counter()
        try:
            if state.token_usage is None:  # Resuming a run created before metering.
                state.token_usage = TokenUsage(incomplete=True)
            with measure_tokens(state.token_usage):
                state = NODES[name](state, g)
            ok, detail = True, ""
        except Exception as e:  # noqa: BLE001
            ok, detail = False, f"{type(e).__name__}: {str(e)[:200]}"
            state.fail(detail)

        state.log(name, ok, int((time.perf_counter() - t0) * 1000), detail)
        log.info("investigation.node run=%s node=%s ok=%s duration_ms=%d "
                 "status=%s next=%s", state.run_id, name, ok,
                 int((time.perf_counter() - t0) * 1000),
                 state.status.value, state.next)

        # Lưu sau MỖI bước. Nhờ vậy frontend hỏi lại là có timeline từng bước
        # miễn phí — màn hình "tác tử đang suy nghĩ" có nội dung thật.
        if g.save:
            g.save(state)

        if name in INTERRUPT_NODES or state.is_terminal:
            break
    return state


def approve(state: RunState, g: GraphContext, *, approved_by: int | None = None,
            edited_sql: str = "") -> RunState:
    if state.status is not RunStatus.AWAITING_APPROVAL:
        raise ValueError(
            f"lượt này đang ở trạng thái '{state.status.value}', "
            f"không phải đang chờ duyệt")
    state.approved_by = approved_by
    state.approved_at = dt.datetime.now(dt.timezone.utc)
    state.edited_sql = edited_sql or ""

    # PHẢI rời khỏi 'awaiting_approval' TRƯỚC khi chạy tiếp.
    #
    # ĐÃ VẤP: `awaiting_approval` nằm trong TERMINAL (đúng — nó là một trạng
    # thái nghỉ mà vòng chạy dừng ở đó). Nhưng `run_graph` kiểm
    # `state.is_terminal` sau MỖI bước, còn `node_revalidate_edit` không đổi
    # trạng thái. Nên vòng chạy làm đúng một bước rồi thoát, và lượt chạy nằm
    # im ở 'awaiting_approval' — duyệt xong mà không có gì xảy ra, không có
    # lỗi nào.
    state.status = RunStatus.EXECUTING
    state.next = "revalidate_edit"
    return run_graph(state, g)


def reject(state: RunState, g: GraphContext, *, reason: str = "") -> RunState:
    if state.status is not RunStatus.AWAITING_APPROVAL:
        raise ValueError(
            f"lượt này đang ở trạng thái '{state.status.value}', "
            f"không phải đang chờ duyệt")
    state.status = RunStatus.REJECTED
    state.reject_reason = reason[:500]
    state.next = None
    if g.save:
        g.save(state)
    return state
