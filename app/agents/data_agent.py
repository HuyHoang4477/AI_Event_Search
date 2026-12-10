"""Data Agent — câu hỏi tiếng Việt thành phiếu truy vấn đã kiểm duyệt.

Nối toàn bộ những mảnh đã xây:

    câu hỏi
      -> vòng lặp công cụ (tối đa N lượt tìm hiểu)
      -> phiếu truy vấn JSON
      -> bộ kiểm duyệt lớp 1
      -> bộ dịch SQL
      -> bộ kiểm duyệt lớp 3 (chứng minh chỉ-tổng-hợp)
      -> chờ người duyệt

Lỗi ở bất kỳ khâu nào đều quay lại thành một lượt SỬA cho tác tử, tối đa N lần.
Một vòng lặp sửa lỗi cho cả sai tham số công cụ lẫn sai phiếu lẫn bị kiểm duyệt
chặn — không phải ba cơ chế riêng.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import logging
import pathlib
from dataclasses import dataclass, field
from typing import Any

from app.config import Settings, settings as default_settings
from app.llm.base import LLMProvider, Message, system, user
from app.query.catalog import SchemaCatalog, get_catalog
from app.query.compiler import CompileError, CompiledQuery, compile_ir
from app.query.guardrail import GuardrailReport, assert_aggregate_only, validate_ir
from app.query.ir import QueryIR
from app.tools.base import ToolCallLog, ToolContext
from app.tools.data_tools import build_data_registry
from app.tools.loop import run_agent_loop

PROMPTS = pathlib.Path(__file__).resolve().parents[2] / "prompts"
log = logging.getLogger("aes.investigation")


@dataclass
class PlanResult:
    status: str                       # ready | clarify | failed
    ir: QueryIR | None = None
    compiled: CompiledQuery | None = None
    guardrail: GuardrailReport | None = None
    question: str = ""                # khi status == clarify
    suggestions: list[str] = field(default_factory=list)
    error: str = ""
    attempts: int = 0
    llm_calls: int = 0
    tool_calls: list[ToolCallLog] = field(default_factory=list)

    @property
    def sql(self) -> str:
        return self.compiled.sql if self.compiled else ""


def _optional_tools_for_prompt(prompt: str) -> set[str]:
    """Chỉ bật công cụ tra cứu khi câu hỏi có tín hiệu cụ thể cần tới nó."""
    q = prompt.casefold()
    tools: set[str] = set()
    time_terms = (
        "từ khi nào", "từ bao giờ", "cũ nhất", "mới nhất",
        "bắt đầu từ ngày", "dữ liệu bắt đầu", "log đầu tiên",
        "sự kiện đầu tiên", "độ phủ thời gian", "phạm vi dữ liệu",
        "earliest", "latest", "time coverage",
    )
    value_terms = (
        "giá trị thực tế", "giá trị đang có", "liệt kê giá trị",
        "các giá trị nào", "những giá trị nào", "giá trị có trong",
        "đúng hoa thường", "phân biệt hoa thường", "có những protocol nào",
        "các protocol", "những loại event",
    )
    example_terms = (
        "câu hỏi mẫu tương tự", "phiếu truy vấn mẫu", "query mẫu",
        "truy vấn tương tự", "ví dụ truy vấn tương tự", "query giống",
    )
    if any(term in q for term in time_terms):
        tools.add("get_time_bounds")
    if any(term in q for term in value_terms):
        tools.add("get_distinct_values")
    if any(term in q for term in example_terms):
        tools.add("search_examples")
    return tools


def _tool_budget(tool_names: set[str], configured_max: int) -> int:
    """Cho phép thêm lượt tìm hiểu chỉ khi request bật nhiều helper liên quan."""
    return min(max(1, configured_max), max(1, len(tool_names)))


def _tool_guidance(tool_names: set[str]) -> str:
    if not tool_names:
        return ("Không cần tra cứu phụ cho câu hỏi này. Dùng schema bên dưới và "
                "nộp phiếu ngay; chỉ hỏi lại nếu thiếu thông tin thiết yếu.")
    lines = []
    if "get_time_bounds" in tool_names:
        lines.append("get_time_bounds: chỉ để trả lời mốc cũ nhất/mới nhất hoặc độ phủ dữ liệu.")
    if "get_distinct_values" in tool_names:
        lines.append("get_distinct_values: chỉ để xác nhận các giá trị thực tế được hỏi.")
    if "search_examples" in tool_names:
        lines.append("search_examples: dùng một lần để tìm phiếu mẫu gần nhất.")
    lines.append("Đã đủ thông tin thì nộp phiếu ngay.")
    return "\n".join(lines)


def build_system_prompt(cat: SchemaCatalog, table: str,
                        max_tool_calls: int,
                        tool_names: set[str] | None = None) -> str:
    tpl = (PROMPTS / "data_agent.system.md").read_text(encoding="utf-8")
    # Catalog đầy đủ được giữ để câu hỏi lạ không bị mất cột cần thiết.
    blocks = "\n\n".join(cat.to_prompt_block(t) for t in
                         ("v_auth_1m", "v_scan_1m", "v_session_1m", table))
    return (tpl.replace("{max_tool_calls}", str(max_tool_calls))
            .replace("{catalog}", blocks)
            .replace("{tool_guidance}", _tool_guidance(tool_names or set())))


def plan(prompt: str, provider: LLMProvider, *,
         tenant: str,
         now: dt.datetime,
         cat: SchemaCatalog | None = None,
         cfg: Settings | None = None,
         ch_host: str | None = None,
         ch_port: int | None = None,
         extra: dict[str, Any] | None = None,
         source_systems: list[str] | None = None,
         max_repairs: int = 1) -> PlanResult:
    cfg = cfg or default_settings
    cat = cat or get_catalog()
    log.info("investigation.data_plan_start prompt_hash=%s prompt_chars=%d "
             "tenant=%s provider=%s max_repairs=%d",
             hashlib.sha256(prompt.encode("utf-8")).hexdigest()[:12],
             len(prompt), tenant, provider.name, max_repairs)
    optional_tools = _optional_tools_for_prompt(prompt)
    tool_budget = _tool_budget(optional_tools, cfg.data_agent_max_tool_calls)
    registry = build_data_registry(optional_tools)

    tool_extra = dict(extra or {})
    tool_extra["source_systems"] = sorted(set(source_systems or []))
    ctx = ToolContext(tenant=tenant, catalog=cat, now=now,
                      ch_host=ch_host, ch_port=ch_port,
                      extra=tool_extra)

    sys_prompt = build_system_prompt(cat, "soc_unified_events", tool_budget,
                                     optional_tools)

    # ── Ngữ cảnh các lượt trước ─────────────────────────────────────
    # ĐÃ VẤP: khối này từng KHÔNG BAO GIỜ được dựng. Ngữ cảnh vẫn được lưu
    # vào PostgreSQL và vẫn hiện lên giao diện dạng "dựa trên lượt 1 ·
    # 203.0.113.45", nhưng nó chưa hề đi vào prompt — nên khi người dùng hỏi
    # "IP đó còn làm gì khác?", mô hình thật sự không biết "đó" là IP nào.
    #
    # Đây là loại lỗi tệ nhất: tính năng TRÔNG NHƯ đang chạy. Badge trên giao
    # diện khẳng định hệ thống đã hiểu, trong khi nó chưa nhận được gì. Không
    # có lỗi nào được báo, và chỉ phát hiện ra khi có người hỏi lượt thứ hai
    # rồi thấy câu trả lời vô nghĩa.
    from app.agents.context import render_for_prompt
    ctx_block = render_for_prompt((extra or {}).get("session_context"))

    messages: list[Message] = [system(sys_prompt)]
    if source_systems:
        # Cho tác tử BIẾT đang lọc nguồn nào để nó giải thích đúng, nhưng nó
        # không có ô nào trong phiếu để đổi — bộ dịch mới là nơi chèn.
        messages.append(user(
            "## NGUỒN DỮ LIỆU ĐANG XÉT\n"
            + ", ".join(sorted(source_systems))
            + "\nNgười dùng đã chọn sẵn các nguồn này; hệ thống tự thêm bộ "
              "lọc. Bạn KHÔNG cần và KHÔNG được thêm bộ lọc source_system."))
    if ctx_block:
        messages.append(user(ctx_block))
    messages.append(
        user(f"## CÂU HỎI LƯỢT NÀY\n{prompt}" if ctx_block else prompt))
    repair_tpl = (PROMPTS / "data_agent.repair.md").read_text(encoding="utf-8")

    all_calls: list[ToolCallLog] = []
    llm_calls = 0

    for attempt in range(1, max_repairs + 2):
        log.info("investigation.data_plan_attempt attempt=%d/%d", attempt,
                 max_repairs + 1)
        out = run_agent_loop(provider, registry, messages, ctx,
                             max_tool_calls=tool_budget)
        all_calls += out.calls
        llm_calls += out.llm_calls

        if out.status == "clarify":
            log.info("investigation.data_plan_clarify attempt=%d tool_calls=%d",
                     attempt, len(out.calls))
            return PlanResult(status="clarify",
                              question=out.args.question,
                              suggestions=list(out.args.suggestions),
                              attempts=attempt, llm_calls=llm_calls,
                              tool_calls=all_calls)

        if out.status != "submitted":
            log.warning("investigation.data_plan_loop_failed attempt=%d "
                        "status=%s tool_calls=%d", attempt, out.status,
                        len(out.calls))
            return PlanResult(status="failed",
                              error=out.text or f"vòng lặp kết thúc: {out.status}",
                              attempts=attempt, llm_calls=llm_calls,
                              tool_calls=all_calls)

        ir: QueryIR = out.args.ir

        # ── Lớp 1 ───────────────────────────────────────────────────
        rep = validate_ir(ir, cat, max_limit=cfg.max_limit,
                          require_time_bound=cfg.require_time_bound)
        log.info("investigation.guardrail_ir attempt=%d passed=%s violations=%d",
                 attempt, rep.passed, len(rep.violations))
        if not rep.passed:
            if rep.has_fatal or attempt > max_repairs:
                return PlanResult(status="failed", ir=ir, guardrail=rep,
                                  error=rep.repair_message()
                                  or "; ".join(str(v) for v in rep.violations),
                                  attempts=attempt, llm_calls=llm_calls,
                                  tool_calls=all_calls)
            messages = messages + [user(repair_tpl.replace(
                "{errors}", rep.repair_message()))]
            continue

        # ── Dịch SQL ────────────────────────────────────────────────
        try:
            compiled = compile_ir(ir, cat, now, tenant=tenant,
                                  k_anonymity_min=cfg.k_anonymity_min,
                                  max_limit=cfg.max_limit,
                                  source_systems=source_systems)
        except CompileError as e:
            log.warning("investigation.compile_failed attempt=%d error=%s",
                        attempt, str(e)[:200])
            if attempt > max_repairs:
                return PlanResult(status="failed", ir=ir, error=str(e),
                                  attempts=attempt, llm_calls=llm_calls,
                                  tool_calls=all_calls)
            messages = messages + [user(repair_tpl.replace("{errors}", str(e)))]
            continue

        # ── Lớp 3: chứng minh chỉ-tổng-hợp ──────────────────────────
        # Chạy kể cả trên SQL do chính bộ dịch sinh ra. Không phải vì nghi bộ
        # dịch, mà vì cờ `aggregate_only_verified` phải do lớp này đặt — đó là
        # thứ quyết định kết quả có được vào prompt hay không.
        rep3 = assert_aggregate_only(compiled.sql, cat, ir.table,
                                     k_anonymity_min=cfg.k_anonymity_min)
        log.info("investigation.guardrail_aggregate attempt=%d passed=%s "
                 "violations=%d table=%s", attempt, rep3.passed,
                 len(rep3.violations), ir.table)
        if not rep3.passed:
            if rep3.has_fatal or attempt > max_repairs:
                return PlanResult(status="failed", ir=ir, compiled=compiled,
                                  guardrail=rep3,
                                  error=rep3.repair_message()
                                  or "; ".join(str(v) for v in rep3.violations),
                                  attempts=attempt, llm_calls=llm_calls,
                                  tool_calls=all_calls)
            messages = messages + [user(repair_tpl.replace(
                "{errors}", rep3.repair_message()))]
            continue

        # ── Kiểm tra tự động bằng EXPLAIN (không tốn lượt LLM) ──────
        from app.query.executor import QueryError, run_aggregate
        try:
            # EXPLAIN PLAN: ClickHouse phân giải cột/hàm/bí danh và báo lỗi như
            # ILLEGAL_AGGREGATION nhưng KHÔNG thực thi — không nhân đôi chi phí
            # của truy vấn nặng trên bảng sự kiện thô.
            run_aggregate(
                "EXPLAIN PLAN " + compiled.sql.rstrip().rstrip(";"),
                tenant, verified=True, provenance="signal_probe",
                host=ch_host, port=ch_port)
        except QueryError as e:
            log.warning("investigation.explain_failed attempt=%d error=%s",
                        attempt, str(e)[:200])
            if attempt > max_repairs:
                return PlanResult(status="failed", ir=ir, compiled=compiled,
                                  error=f"ClickHouse từ chối: {e}",
                                  attempts=attempt, llm_calls=llm_calls,
                                  tool_calls=all_calls)
            messages = messages + [user(repair_tpl.replace(
                "{errors}", f"ClickHouse từ chối câu truy vấn của phiếu: {e}"))]
            continue

        merged = GuardrailReport(checks=rep.checks + rep3.checks,
                                 canonical_sql=rep3.canonical_sql)
        log.info("investigation.data_plan_ready attempt=%d table=%s "
                 "projections=%d group_keys=%d", attempt, ir.table,
                 len(compiled.projections), len(compiled.group_keys))
        return PlanResult(status="ready", ir=ir, compiled=compiled,
                          guardrail=merged, attempts=attempt,
                          llm_calls=llm_calls, tool_calls=all_calls)

    return PlanResult(status="failed",
                      error=f"không dựng được phiếu hợp lệ sau "
                            f"{max_repairs + 1} lần",
                      attempts=max_repairs + 1, llm_calls=llm_calls,
                      tool_calls=all_calls)
