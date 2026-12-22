"""Lưu trạng thái lượt chạy vào PostgreSQL.

Đây chính là thứ mà "checkpointer" của LangGraph làm — chỉ khác là ta sở hữu
nó và đọc được từng dòng.

Lưu sau MỖI bước, nên chốt chờ người duyệt sống qua việc khởi động lại server,
và frontend hỏi lại `GET /api/runs/{id}` là có timeline từng bước miễn phí.
"""

from __future__ import annotations

import json
from typing import Any

from app.agents.state import RunState, RunStatus
from app.db.engine import connection


def _j(v: Any) -> str | None:
    return None if v is None else json.dumps(v, ensure_ascii=False, default=str)


def save_run(s: RunState) -> None:
    """Ghi (hoặc cập nhật) trạng thái lượt chạy."""
    with connection() as conn:
        conn.execute(
            """
            INSERT INTO runs (id, session_id, tenant_id, parent_run_id,
                              turn_index, prompt, language, status,
                              ir_json, sql_generated, guardrail_json,
                              plan_attempts, clarification_q,
                              approved_by, approved_at, edited_sql, reject_reason,
                              result_json, chart_json, assessment_json,
                              context_used, evidence_verification,
                              clarification_sugg, llm_calls, token_usage, answer_json, source_systems,
                              llm_provider, llm_model, error, updated_at)
            VALUES (%(id)s, %(session_id)s, %(tenant_id)s, %(parent)s,
                    %(turn)s, %(prompt)s, %(lang)s, %(status)s,
                    %(ir)s, %(sql)s, %(guardrail)s,
                    %(attempts)s, %(clarify)s,
                    %(approved_by)s, %(approved_at)s, %(edited)s, %(reject)s,
                    %(result)s, %(chart)s, %(assessment)s,
                    %(ctx_used)s, %(evidence)s, %(sugg)s, %(llm_calls)s, %(usage)s,
                    %(answer)s, %(sources)s, %(provider)s, %(model)s, %(error)s, now())
            ON CONFLICT (id) DO UPDATE SET
                status          = EXCLUDED.status,
                ir_json         = EXCLUDED.ir_json,
                sql_generated   = EXCLUDED.sql_generated,
                guardrail_json  = EXCLUDED.guardrail_json,
                plan_attempts   = EXCLUDED.plan_attempts,
                clarification_q = EXCLUDED.clarification_q,
                approved_by     = EXCLUDED.approved_by,
                approved_at     = EXCLUDED.approved_at,
                edited_sql      = EXCLUDED.edited_sql,
                reject_reason   = EXCLUDED.reject_reason,
                result_json     = EXCLUDED.result_json,
                chart_json      = EXCLUDED.chart_json,
                assessment_json = EXCLUDED.assessment_json,
                context_used    = EXCLUDED.context_used,
                evidence_verification = EXCLUDED.evidence_verification,
                clarification_sugg    = EXCLUDED.clarification_sugg,
                llm_calls       = EXCLUDED.llm_calls,
                token_usage     = EXCLUDED.token_usage,
                answer_json     = EXCLUDED.answer_json,
                source_systems  = EXCLUDED.source_systems,
                error          = EXCLUDED.error,
                updated_at      = now()
            """,
            {"id": s.run_id, "session_id": s.session_id,
             "tenant_id": s.tenant_id, "parent": s.parent_run_id,
             "turn": s.turn_index, "prompt": s.prompt, "lang": s.language,
             "status": s.status.value, "ir": _j(s.ir), "sql": s.sql,
             "guardrail": _j(s.guardrail), "attempts": s.plan_attempts,
             "clarify": s.clarification_question or None,
             "approved_by": s.approved_by, "approved_at": s.approved_at,
             "edited": s.edited_sql or None,
             "reject": s.reject_reason or None,
             "result": _j(s.result), "chart": _j(s.chart),
             "assessment": _j(s.assessment),
             "ctx_used": _j(s.context_used),
             "evidence": _j(s.evidence_verification),
             "sugg": _j(s.clarification_suggestions or None),
             "llm_calls": s.llm_calls,
             "usage": _j(s.token_usage.model_dump() if s.token_usage else None),
             "answer": _j(s.answer), "sources": _j(s.source_systems),
             "provider": s.llm_provider, "model": s.llm_model,
             "error": s.error})

        # Bước và lượt gọi công cụ: xoá rồi ghi lại, đơn giản và đúng.
        conn.execute("DELETE FROM run_steps WHERE run_id = %s", (s.run_id,))
        for st in s.steps:
            conn.execute(
                "INSERT INTO run_steps (run_id, seq, node_name, ok, "
                "duration_ms, detail) VALUES (%s,%s,%s,%s,%s,%s)",
                (s.run_id, st.seq, st.node, st.ok, st.duration_ms, st.detail))

        conn.execute("DELETE FROM tool_calls WHERE run_id = %s", (s.run_id,))
        for tc in s.tool_calls:
            conn.execute(
                "INSERT INTO tool_calls (run_id, seq, agent, tool_name, "
                "args_json, ok, error_code, duration_ms) "
                "VALUES (%s,%s,%s,%s,%s,%s,%s,%s)",
                (s.run_id, tc.seq, tc.agent, tc.tool_name, _j(tc.args),
                 tc.ok, tc.error_code, tc.duration_ms))


def load_run(run_id: str, tenant_id: str) -> RunState | None:
    """Đọc lại một lượt chạy.

    LUÔN lọc theo tenant_id: đây là lớp cách ly ở tầng ứng dụng, song song với
    row policy của ClickHouse.
    """
    with connection() as conn:
        row = conn.execute(
            "SELECT r.*, cs.user_id AS session_user_id FROM runs r "
            "LEFT JOIN chat_sessions cs ON cs.id = r.session_id "
            "WHERE r.id = %s AND r.tenant_id = %s",
            (run_id, tenant_id)).fetchone()
        if row is None:
            return None
        steps = conn.execute(
            "SELECT seq, node_name, ok, duration_ms, detail FROM run_steps "
            "WHERE run_id = %s ORDER BY seq", (run_id,)).fetchall()
        tools = conn.execute(
            "SELECT seq, agent, tool_name, args_json, ok, error_code, "
            "duration_ms FROM tool_calls WHERE run_id = %s ORDER BY seq",
            (run_id,)).fetchall()

    s = RunState(
        run_id=str(row["id"]), session_id=str(row["session_id"]),
        tenant_id=row["tenant_id"],
        user_id=row.get("session_user_id"),
        parent_run_id=str(row["parent_run_id"]) if row["parent_run_id"] else None,
        turn_index=row["turn_index"], prompt=row["prompt"],
        source_systems=row.get("source_systems") or [],
        language=row["language"], status=RunStatus(row["status"]),
        ir=row["ir_json"], sql=row["sql_generated"] or "",
        guardrail=row["guardrail_json"], plan_attempts=row["plan_attempts"],
        clarification_question=row["clarification_q"] or "",
        approved_by=row["approved_by"], approved_at=row["approved_at"],
        edited_sql=row["edited_sql"] or "",
        reject_reason=row["reject_reason"] or "",
        result=row["result_json"], chart=row["chart_json"],
        assessment=row["assessment_json"],
        context_used=row["context_used"],
        evidence_verification=row["evidence_verification"],
        answer=row.get("answer_json"),
        clarification_suggestions=row["clarification_sugg"] or [],
        llm_calls=row["llm_calls"], token_usage=row["token_usage"],
        llm_provider=row["llm_provider"], llm_model=row["llm_model"],
        error=row["error"] or "", next=None,
        created_at=row["created_at"], updated_at=row["updated_at"],
    )
    from app.agents.state import StepLog, ToolCallEntry
    s.steps = [StepLog(seq=r["seq"], node=r["node_name"], ok=r["ok"],
                       duration_ms=r["duration_ms"], detail=r["detail"] or "")
               for r in steps]
    s.tool_calls = [ToolCallEntry(seq=r["seq"], agent=r["agent"],
                                  tool_name=r["tool_name"],
                                  args=r["args_json"] or {}, ok=r["ok"],
                                  error_code=r["error_code"] or "",
                                  duration_ms=r["duration_ms"])
                    for r in tools]
    return s


# ══════════════════════════════════════════════════════════════════════
# PHIÊN CHAT
# ══════════════════════════════════════════════════════════════════════

def create_session(session_id: str, tenant_id: str, user_id: int,
                   title: str = "") -> None:
    with connection() as conn:
        conn.execute(
            "INSERT INTO chat_sessions (id, tenant_id, user_id, title) "
            "VALUES (%s,%s,%s,%s) ON CONFLICT (id) DO NOTHING",
            (session_id, tenant_id, user_id, title[:200]))


def get_session_context(session_id: str, tenant_id: str) -> dict[str, Any]:
    with connection() as conn:
        row = conn.execute(
            "SELECT context_json, turn_count FROM chat_sessions "
            "WHERE id = %s AND tenant_id = %s",
            (session_id, tenant_id)).fetchone()
    return dict(row) if row else {"context_json": {}, "turn_count": 0}


def user_owns_session(session_id: str, tenant_id: str, user_id: int) -> bool:
    with connection() as conn:
        row = conn.execute(
            "SELECT 1 FROM chat_sessions WHERE id = %s AND tenant_id = %s AND user_id = %s",
            (session_id, tenant_id, user_id)).fetchone()
    return row is not None


def get_session_owner(session_id: str) -> tuple[str, int] | None:
    """Tra (tenant_id, user_id) của phiên chat nếu đã tồn tại."""
    with connection() as conn:
        row = conn.execute(
            "SELECT tenant_id, user_id FROM chat_sessions WHERE id = %s",
            (session_id,)).fetchone()
    return (row["tenant_id"], row["user_id"]) if row else None


def get_session_meta(session_id: str, tenant_id: str) -> dict[str, Any] | None:
    """Thông tin phiên chat kèm chủ sở hữu (lọc cứng theo tenant_id)."""
    with connection() as conn:
        row = conn.execute(
            """
            SELECT s.id, s.tenant_id, s.user_id, s.title, s.turn_count,
                   s.context_json, s.created_at,
                   u.email        AS user_email,
                   u.display_name AS user_display_name,
                   u.role         AS user_role
            FROM chat_sessions s
            LEFT JOIN users u ON u.id = s.user_id
            WHERE s.id = %s AND s.tenant_id = %s
            """,
            (session_id, tenant_id)).fetchone()
    return dict(row) if row else None


def save_session_context(session_id: str, tenant_id: str,
                         ctx: dict[str, Any], turn_count: int) -> None:
    with connection() as conn:
        conn.execute(
            "UPDATE chat_sessions SET context_json = %s, turn_count = %s "
            "WHERE id = %s AND tenant_id = %s",
            (_j(ctx), turn_count, session_id, tenant_id))


def clear_session_context(session_id: str, tenant_id: str) -> None:
    """'Bắt đầu lại' — xoá ngữ cảnh, GIỮ lịch sử các lượt."""
    with connection() as conn:
        conn.execute(
            "UPDATE chat_sessions SET context_json = '{}'::jsonb, "
            "turn_count = 0 WHERE id = %s AND tenant_id = %s",
            (session_id, tenant_id))


def list_sessions(tenant_id: str, user_id: int | None = None,
                  limit: int = 50) -> list[dict]:
    """Danh sách phiên chat, mới nhất trước — để vẽ lịch sử hội thoại.

    - `user_id` khác None: chỉ trả các phiên của đúng người dùng đó (mặc định
      cho mọi vai trò, và là phạm vi duy nhất của `analyst`).
    - `user_id` là None: trả tất cả phiên của các thành viên trong `tenant_id`
      kèm thông tin người tạo (chỉ mở cho Trưởng nhóm / Trưởng ca SOC và Admin).
    """
    where = "WHERE s.tenant_id = %s"
    params: list[Any] = [tenant_id]
    if user_id is not None:
        where += " AND s.user_id = %s"
        params.append(user_id)
    params.append(limit)
    with connection() as conn:
        return conn.execute(
            f"""
            SELECT s.id, s.user_id, s.title, s.turn_count, s.created_at,
                   u.email                                       AS user_email,
                   u.display_name                                AS user_display_name,
                   u.role                                        AS user_role,
                   count(r.id)                                   AS so_luot,
                   max(r.updated_at)                             AS lan_cuoi,
                   min(r.prompt) FILTER (WHERE r.turn_index = 1) AS cau_dau
            FROM chat_sessions s
            LEFT JOIN users u ON u.id = s.user_id
            LEFT JOIN runs r ON r.session_id = s.id
            {where}
            GROUP BY s.id, s.user_id, s.title, s.turn_count, s.created_at,
                     u.email, u.display_name, u.role
            HAVING count(r.id) > 0
            ORDER BY coalesce(max(r.updated_at), s.created_at) DESC
            LIMIT %s
            """,
            tuple(params)).fetchall()


def list_runs(session_id: str, tenant_id: str, limit: int = 50) -> list[dict]:
    with connection() as conn:
        return conn.execute(
            "SELECT id, turn_index, prompt, status, created_at "
            "FROM runs WHERE session_id = %s AND tenant_id = %s "
            "ORDER BY turn_index LIMIT %s",
            (session_id, tenant_id, limit)).fetchall()


def next_turn_index(session_id: str, tenant_id: str) -> int:
    with connection() as conn:
        row = conn.execute(
            "SELECT coalesce(max(turn_index), 0) + 1 AS n FROM runs "
            "WHERE session_id = %s AND tenant_id = %s",
            (session_id, tenant_id)).fetchone()
    return int(row["n"]) if row else 1


def write_audit(*, tenant_id: str, user_id: int | None, run_id: str | None,
                action: str, prompt: str = "", sql_executed: str = "",
                guardrail_verdict: str = "", row_count: int | None = None,
                latency_ms: int | None = None) -> None:
    """Nhật ký kiểm toán — hạng mục giao nộp của đề tài.

    Lưu câu SQL SAU chuẩn hoá, tức đúng chuỗi đã gửi cho ClickHouse. Lưu chuỗi
    AI sinh ra trước kiểm duyệt thì nhật ký sai lệch ngay tại chỗ nó cần chính
    xác nhất.
    """
    with connection() as conn:
        conn.execute(
            "INSERT INTO audit_log (tenant_id, user_id, run_id, action, "
            "prompt, sql_executed, guardrail_verdict, row_count, latency_ms) "
            "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)",
            (tenant_id, user_id, run_id, action, prompt[:2000],
             sql_executed[:4000], guardrail_verdict[:200], row_count,
             latency_ms))
