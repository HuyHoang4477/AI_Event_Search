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


def build_system_prompt(cat: SchemaCatalog, table: str,
                        max_tool_calls: int) -> str:
    tpl = (PROMPTS / "data_agent.system.md").read_text(encoding="utf-8")
    # Danh mục cột đưa vào prompt gom theo VAI TRÒ, không liệt kê phẳng: mô
    # hình cần biết cột nào gom nhóm được, cột nào chỉ lọc được — thông tin đó
    # quan trọng hơn cả kiểu dữ liệu.
    blocks = "\n\n".join(cat.to_prompt_block(t) for t in
                         ("v_auth_1m", "v_scan_1m", "v_session_1m", table))
    return tpl.replace("{max_tool_calls}", str(max_tool_calls)) \
              .replace("{catalog}", blocks)


def plan(prompt: str, provider: LLMProvider, *,
         tenant: str,
         now: dt.datetime,
         cat: SchemaCatalog | None = None,
         cfg: Settings | None = None,
         ch_host: str | None = None,
         ch_port: int | None = None,
         extra: dict[str, Any] | None = None,
         source_systems: list[str] | None = None,
         max_repairs: int = 2) -> PlanResult:
    cfg = cfg or default_settings
    cat = cat or get_catalog()
    log.info("investigation.data_plan_start prompt_hash=%s prompt_chars=%d "
             "tenant=%s provider=%s max_repairs=%d",
             hashlib.sha256(prompt.encode("utf-8")).hexdigest()[:12],
             len(prompt), tenant, provider.name, max_repairs)
    registry = build_data_registry()

    ctx = ToolContext(tenant=tenant, catalog=cat, now=now,
                      ch_host=ch_host, ch_port=ch_port,
                      extra=extra or {})

    sys_prompt = build_system_prompt(cat, "soc_unified_events",
                                     cfg.data_agent_max_tool_calls)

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
                             max_tool_calls=cfg.data_agent_max_tool_calls)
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

        # ── Chạy thử tự động (không tốn lượt LLM) ───────────────────
        # Trước đây tác tử phải tự gọi `preview_query` — thêm 1-5 lượt LLM mỗi
        # câu hỏi. Giờ hệ thống tự kiểm tra phiếu bằng EXPLAIN; lỗi ClickHouse (cột sai, sai
        # kiểu...) quay lại thành một lượt SỬA như mọi lỗi khác, còn câu hợp lệ
        # thì đi thẳng tới chốt duyệt.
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
            log.warning("investigation.auto_preview_failed attempt=%d error=%s",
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
