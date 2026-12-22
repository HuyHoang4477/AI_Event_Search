"""API điều tra bằng chat đa lượt (mục 11.2 nhóm B của kế hoạch).

    POST   /api/chat                    gửi câu hỏi
    GET    /api/runs/{id}               đích hỏi lại mỗi giây của frontend
    POST   /api/runs/{id}/approve       duyệt (kèm SQL đã sửa nếu có)
    POST   /api/runs/{id}/reject        từ chối
    GET    /api/sessions/{id}           toàn bộ lượt, để vẽ lại khung chat
    DELETE /api/sessions/{id}/context   "bắt đầu lại"

Dùng cách hỏi lại mỗi giây, KHÔNG dùng SSE: frontend đã có react-query, hỏi
lại là 5 dòng code, dễ gỡ lỗi. SSE là việc đánh bóng nửa ngày nếu còn thời gian.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import logging
import time
from typing import Literal
import uuid

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field

from app.agents import context as ctxmod
from app.agents import store
from app.agents.graph import GraphContext, approve, reject, run_graph
from app.agents.state import RunState, RunStatus
from app.api.deps import CurrentUser, current_user, graph_context, require_lead
from app.query.executor import data_max_timestamp
from app.ratelimit import check_llm_quota

router = APIRouter(prefix="/api", tags=["chat"])
log = logging.getLogger("aes.investigation")


# ── Thân yêu cầu ──────────────────────────────────────────────────────
class ChatRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    prompt: str = Field(min_length=1, max_length=2000)
    session_id: str | None = None
    language: str = "vi"
    # Nguồn dữ liệu người dùng chọn. Rỗng = mọi nguồn.
    #
    # Khác `tenant_id` ở chỗ: nguồn thì người dùng ĐƯỢC chọn, còn khách hàng
    # thì không — nên nguồn nhận từ thân yêu cầu là đúng, tenant thì không
    # bao giờ. Danh sách được đối chiếu với các nguồn của chính khách hàng đó
    # trước khi dùng, nên không dò sang nguồn của người khác được.
    source_systems: list[str] = Field(default_factory=list, max_length=20)

    # Mô hình người dùng chọn. Rỗng = dùng cấu hình trong .env.
    #
    # Giống `source_systems`, khác `tenant_id`: đây là lựa chọn người dùng
    # ĐƯỢC phép làm. Nhưng nó chỉ nhận TÊN nhà cung cấp, không nhận địa chỉ
    # máy chủ — `base_url` luôn lấy từ danh sách cứng trong registry. Cho
    # nhập địa chỉ là mở đường trỏ hệ thống sang máy chủ của người ngoài, và
    # mọi prompt (kèm danh mục cột và số liệu tổng hợp) sẽ đi theo.
    #
    # Khoá API thì KHÔNG nhận từ đây trong mọi trường hợp: nó ở .env, máy chủ
    # tự tra theo nhà cung cấp.
    llm_provider: str | None = Field(default=None, max_length=32)
    llm_model: str | None = Field(default=None, max_length=120)


class ApproveRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    edited_sql: str | None = None


class RejectRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: str = Field(default="", max_length=500)


def _doi_mo_hinh(kind: str | None, model: str | None) -> GraphContext:
    """Dựng bối cảnh với mô hình người dùng chọn, kèm lỗi đọc được.

    Ba loại lỗi, ba thông báo khác nhau — vì ba cách sửa khác nhau:
    tên sai thì sửa lựa chọn, chưa bật thì hỏi người quản trị, gọi hỏng thì xem máy
    chủ. Gộp cả ba thành "không dùng được mô hình" thì người dùng không biết
    phải làm gì.
    """
    from app.api.deps import build_graph_context
    from app.config import LOCAL_PROVIDERS, settings
    from app.llm.base import LLMError
    from app.llm.registry import KNOWN_BASE_URLS

    kind = (kind or "").strip().lower() or None
    if kind and kind not in KNOWN_BASE_URLS and kind not in {"openai", "anthropic"}:
        raise HTTPException(
            400, f"Không có mô hình nào của '{kind}' trong hệ thống. "
                 f"Chọn lại trong danh sách.")
    if kind and kind not in LOCAL_PROVIDERS and not settings.key_for(kind):
        # Thông báo cho CHUYÊN VIÊN, không phải cho người vận hành: họ không
        # biết `.env` là gì và cũng không sửa được nó. Nói đúng thứ họ làm
        # được — hỏi ai. Tên biến cần thêm nằm ở `admin_hint` của
        # GET /api/meta/models, dành cho người vận hành.
        raise HTTPException(
            400, f"Mô hình của '{kind}' chưa được bật trên hệ thống này. "
                 f"Liên hệ người quản trị, hoặc chọn một mô hình khác "
                 f"trong danh sách.")
    try:
        return build_graph_context(kind=kind, model=model)
    except LLMError as e:
        raise HTTPException(400, f"không dựng được mô hình: {str(e)[:200]}") from None


# ── Điểm cuối ─────────────────────────────────────────────────────────
@router.post("/chat")
def chat(req: ChatRequest, user: CurrentUser = Depends(current_user),
         g: GraphContext = Depends(graph_context)) -> dict:
    t0 = time.perf_counter()
    # Trước MỌI việc tốn kém: lượt này sẽ gọi mô hình trả phí.
    check_llm_quota(user.user_id, user.tenant_id)
    prompt_hash = hashlib.sha256(req.prompt.encode("utf-8")).hexdigest()[:12]

    # Người dùng chọn mô hình trên giao diện thì dựng lại bối cảnh với đúng mô
    # hình đó. Khoá API KHÔNG đi qua đây — registry tự tra trong .env.
    if req.llm_provider or req.llm_model:
        g = _doi_mo_hinh(req.llm_provider, req.llm_model)

    if req.session_id:
        existing_owner = store.get_session_owner(req.session_id)
        if existing_owner is not None:
            owner_tenant, owner_uid = existing_owner
            if owner_tenant != user.tenant_id:
                raise HTTPException(404, "không có phiên này")
            if owner_uid != user.user_id:
                raise HTTPException(
                    403,
                    "Không thể gửi câu hỏi tiếp vào phiên điều tra của thành viên khác; hãy bắt đầu phiên mới.",
                )

    session_id = req.session_id or str(uuid.uuid4())
    log.info("investigation.start tenant=%s session=%s prompt_hash=%s "
             "prompt_chars=%d sources=%d provider=%s model=%s",
             user.tenant_id, session_id, prompt_hash, len(req.prompt),
             len(req.source_systems), req.llm_provider or g.provider.name,
             req.llm_model or g.provider.model)
    store.create_session(session_id, user.tenant_id, user.user_id,
                         title=req.prompt[:80])

    sess = store.get_session_context(session_id, user.tenant_id)
    g.source_systems = _validate_sources(req.source_systems, user.tenant_id)
    g.session_context = sess.get("context_json") or {}
    # Không mang entities/findings từ câu hỏi chạy trên scope khác vào lượt này.
    prior_scope = g.session_context.get("source_systems", [])
    if sorted(prior_scope or []) != sorted(g.source_systems):
        g.session_context = {}
        sess["context_json"] = {}
    g.now = data_max_timestamp(user.tenant_id, source_systems=g.source_systems,
                               host=g.ch_host, port=g.ch_port)

    turn = store.next_turn_index(session_id, user.tenant_id)
    parent = None
    if turn > 1:
        runs = store.list_runs(session_id, user.tenant_id)
        prev = ([r for r in runs if r["status"] == "needs_clarification"]
                if sorted(prior_scope or []) == sorted(g.source_systems) else [])
        if prev:
            # Lượt này trả lời câu hỏi làm rõ của lượt trước (mục 8B.5).
            parent = str(prev[-1]["id"])

    state = RunState(session_id=session_id, tenant_id=user.tenant_id,
                     user_id=user.user_id, prompt=req.prompt,
                     language=req.language, turn_index=turn,
                     parent_run_id=parent, source_systems=g.source_systems)
    g.save = store.save_run
    state = run_graph(state, g)
    log.info("investigation.plan_complete run=%s status=%s attempts=%d "
             "llm_calls=%d tool_calls=%d next=%s",
             state.run_id, state.status.value, state.plan_attempts,
             state.llm_calls, len(state.tool_calls), state.next)

    _finish_turn(state, sess, g)
    store.write_audit(tenant_id=user.tenant_id, user_id=user.user_id,
                      run_id=state.run_id, action="query",
                      prompt=req.prompt, sql_executed=state.sql,
                      guardrail_verdict="passed" if state.sql else "",
                      latency_ms=int((time.perf_counter() - t0) * 1000))
    log.info("investigation.done run=%s status=%s latency_ms=%d "
             "result_rows=%s assessment=%s",
             state.run_id, state.status.value,
             int((time.perf_counter() - t0) * 1000),
             (state.result or {}).get("row_count", 0), bool(state.assessment))
    return state.public()


def _ensure_run_access(s: RunState | None, user: CurrentUser) -> RunState:
    if s is None:
        raise HTTPException(404, "không có lượt chạy này")
    if s.user_id is not None and s.user_id != user.user_id and not user.is_lead:
        raise HTTPException(
            403,
            "Chỉ Trưởng nhóm / Trưởng ca SOC hoặc Quản trị viên mới được xem phiên điều tra của thành viên khác.",
        )
    return s


@router.get("/runs/{run_id}")
def get_run(run_id: str, user: CurrentUser = Depends(current_user)) -> dict:
    s = _ensure_run_access(store.load_run(run_id, user.tenant_id), user)
    return s.public()


@router.post("/runs/{run_id}/approve", status_code=202)
def approve_run(run_id: str, req: ApproveRequest, bg: BackgroundTasks,
                user: CurrentUser = Depends(current_user),
                g: GraphContext = Depends(graph_context)) -> dict:
    s = _ensure_run_access(store.load_run(run_id, user.tenant_id), user)
    if s.status is not RunStatus.AWAITING_APPROVAL:
        raise HTTPException(
            409, f"lượt này đang ở trạng thái '{s.status.value}', "
                 f"không phải đang chờ duyệt")
    # Duyệt cũng gọi mô hình (diễn giải + phân tích an ninh). Đặt SAU kiểm tra
    # 404/409 để bấm nhầm một lượt không hợp lệ không bị trừ lượt.
    check_llm_quota(user.user_id, user.tenant_id)
    log.info("investigation.approve_requested run=%s edited_sql=%s",
             run_id, bool(req.edited_sql))

    g.save = store.save_run
    g.source_systems = s.source_systems
    g.now = data_max_timestamp(user.tenant_id, source_systems=s.source_systems,
                               host=g.ch_host, port=g.ch_port)
    sess = store.get_session_context(s.session_id, user.tenant_id)
    g.session_context = sess.get("context_json") or {}
    if sorted(g.session_context.get("source_systems", []) or []) != sorted(s.source_systems):
        g.session_context = {}

    # Trả 202 ngay, chạy nền. Frontend chuyển sang hỏi lại GET /api/runs/{id}.
    #
    # Ghi 'executing' vào CSDL bằng một BẢN SAO, giữ nguyên trạng thái của `s`.
    # ĐÃ VẤP: đổi thẳng `s.status` rồi mới gọi `approve(s, ...)` thì hàm đó
    # thấy trạng thái không còn là 'awaiting_approval' và ném ValueError —
    # trong tác vụ nền, tức là sau khi đã trả 202, nên lỗi không tới được
    # frontend và lượt chạy kẹt ở 'executing' vĩnh viễn.
    #
    # Chốt duyệt phải được kiểm ở ĐÚNG MỘT CHỖ (`approve()`), nên đường này
    # không được phép vô hiệu hoá nó để đi qua.
    executing = s.model_copy(deep=True)
    executing.status = RunStatus.EXECUTING
    store.save_run(executing)

    def _work() -> None:
        started = time.perf_counter()
        log.info("investigation.approve_start run=%s", run_id)
        done = approve(s, g, approved_by=user.user_id,
                       edited_sql=req.edited_sql or "")
        _finish_turn(done, sess, g)
        store.write_audit(tenant_id=user.tenant_id, user_id=user.user_id,
                          run_id=done.run_id, action="approve",
                          sql_executed=done.edited_sql or done.sql,
                          guardrail_verdict=(
                              "passed" if (done.guardrail or {}).get("passed")
                              else "blocked"),
                          row_count=(done.result or {}).get("row_count"))
        log.info("investigation.approve_done run=%s status=%s latency_ms=%d "
                 "result_rows=%s", run_id, done.status.value,
                 int((time.perf_counter() - started) * 1000),
                 (done.result or {}).get("row_count", 0))

    bg.add_task(_work)
    return {"run_id": run_id, "status": "executing"}


@router.post("/runs/{run_id}/reject")
def reject_run(run_id: str, req: RejectRequest,
               user: CurrentUser = Depends(current_user),
               g: GraphContext = Depends(graph_context)) -> dict:
    s = _ensure_run_access(store.load_run(run_id, user.tenant_id), user)
    if s.status is not RunStatus.AWAITING_APPROVAL:
        raise HTTPException(409, f"lượt này đang ở '{s.status.value}'")

    g.save = store.save_run
    s = reject(s, g, reason=req.reason)
    store.write_audit(tenant_id=user.tenant_id, user_id=user.user_id,
                      run_id=run_id, action="reject", prompt=req.reason)
    return s.public()


@router.get("/sessions")
def list_sessions(
    limit: int = Query(30, ge=1, le=200),
    scope: Literal["mine", "all"] = "mine",
    member_id: int | None = None,
    user: CurrentUser = Depends(current_user),
) -> dict:
    """Lịch sử hội thoại:
    - `scope="mine"` (mặc định): danh sách phiên của chính người đang đăng nhập.
    - `scope="all"`: toàn bộ phiên điều tra của các thành viên trong tổ chức
      (chỉ dành cho Trưởng nhóm / Trưởng ca SOC và Quản trị viên).
    """
    if scope == "all":
        require_lead(user)
        target_uid = member_id
    else:
        target_uid = user.user_id

    rows = store.list_sessions(user.tenant_id, target_uid, limit=limit)
    return {"items": [
        {"session_id": str(r["id"]),
         # Câu hỏi đầu tiên mô tả phiên chính xác hơn tiêu đề tự sinh.
         "title": (r["cau_dau"] or r["title"] or "(chưa có câu hỏi)")[:90],
         "turn_count": r["so_luot"],
         "updated_at": (r["lan_cuoi"] or r["created_at"]).isoformat(),
         "user_id": r["user_id"],
         "user_email": r.get("user_email") or "",
         "user_name": (r.get("user_display_name") or "").strip()
                      or (r.get("user_email") or f"user:{r['user_id']}"),
         "user_role": r.get("user_role") or "analyst",
         "is_owner": r["user_id"] == user.user_id}
        for r in rows]}


@router.get("/sessions/{session_id}")
def get_session(session_id: str,
                user: CurrentUser = Depends(current_user)) -> dict:
    meta = store.get_session_meta(session_id, user.tenant_id)
    if meta is None:
        raise HTTPException(404, "không có phiên này")
    if meta["user_id"] != user.user_id and not user.is_lead:
        raise HTTPException(
            403,
            "Chỉ Trưởng nhóm / Trưởng ca SOC hoặc Quản trị viên mới được xem phiên điều tra của thành viên khác.",
        )
    runs = store.list_runs(session_id, user.tenant_id)
    if not runs:
        raise HTTPException(404, "không có phiên này")
    ctx_json = meta.get("context_json") or {}
    return {
        "session_id": session_id,
        "turn_count": meta.get("turn_count", 0),
        "is_owner": meta["user_id"] == user.user_id,
        "owner": {
            "user_id": meta["user_id"],
            "email": meta.get("user_email") or "",
            "display_name": (meta.get("user_display_name") or "").strip()
                            or (meta.get("user_email") or ""),
            "role": meta.get("user_role") or "analyst",
        },
        "turns": [store.load_run(str(r["id"]), user.tenant_id).public()
                  for r in runs],
        # Chỉ trả phần TÓM TẮT ngữ cảnh, không trả nguyên khối: nó chứa dữ liệu
        # của các lượt trước và không cần lộ hết ra giao diện.
        "context_summary": {
            "entities": ctx_json.get("entities", {}),
            "findings": ctx_json.get("findings", []),
        },
    }


@router.delete("/sessions/{session_id}/context")
def clear_context(session_id: str,
                  user: CurrentUser = Depends(current_user)) -> dict:
    """'Bắt đầu lại' — xoá ngữ cảnh mang theo, GIỮ lịch sử các lượt."""
    meta = store.get_session_meta(session_id, user.tenant_id)
    if meta is None:
        raise HTTPException(404, "không có phiên này")
    if meta["user_id"] != user.user_id:
        raise HTTPException(
            403,
            "Chỉ chủ sở hữu mới được xoá ngữ cảnh của phiên điều tra này.",
        )
    store.clear_session_context(session_id, user.tenant_id)
    return {"session_id": session_id, "context_cleared": True}


# ── Nội bộ ────────────────────────────────────────────────────────────
def _validate_sources(keys: list[str], tenant_id: str) -> list[str]:
    """Chỉ giữ những nguồn THẬT SỰ thuộc về khách hàng này.

    Không tin danh sách gửi lên: người dùng có thể gõ tên nguồn của khách hàng
    khác. Đối chiếu với `data_sources` rồi mới dùng — dù ROW POLICY của
    ClickHouse vẫn là lớp chặn cuối, chặn sớm thì thông báo lỗi rõ hơn nhiều
    so với "truy vấn trả về rỗng".
    """
    if not keys:
        return []
    from app.db.engine import fetch_all
    rows = fetch_all(
        "SELECT source_key FROM data_sources "
        "WHERE tenant_id = %s AND source_key = ANY(%s)",
        (tenant_id, list(keys)))
    hop_le = {r["source_key"] for r in rows}
    la = sorted(set(keys) - hop_le)
    if la:
        raise HTTPException(400, f"không có nguồn dữ liệu: {', '.join(la)}")
    return sorted(hop_le)


@router.get("/chat/suggestions")
def chat_suggestions(sources: str = "",
                     user: CurrentUser = Depends(current_user)) -> dict:
    """Câu hỏi gợi ý cho màn hình trống, theo nội dung các nguồn đang chọn.

    `sources` là danh sách mã nguồn cách nhau bởi dấu phẩy; rỗng = mọi nguồn.
    Luật tất định trên hồ sơ nguồn (app/agents/source_profile.py), không gọi
    AI — mở màn hình phải nhanh, và câu gợi ý phải luôn trả lời được.
    """
    from app.agents.source_profile import build_profile, suggest_questions
    keys = [s for s in sources.split(",") if s.strip()][:20]
    valid = _validate_sources(keys, user.tenant_id)
    return {"items": suggest_questions(build_profile(user.tenant_id, valid or None))}



def _finish_turn(state: RunState, sess: dict, g: GraphContext) -> None:
    """Cập nhật ngữ cảnh phiên sau khi một lượt kết thúc.

    Chỉ cập nhật khi lượt đã xong — lượt đang chờ duyệt chưa có kết quả nên
    chưa có gì để mang sang lượt sau.
    """
    if state.status not in {RunStatus.DONE, RunStatus.NEEDS_CLARIFICATION}:
        return
    previous = sess.get("context_json") or {}
    if sorted(previous.get("source_systems", []) or []) != sorted(state.source_systems):
        previous = {}
    ctx = ctxmod.update_context(previous, state, g.cfg)
    ctx["source_systems"] = state.source_systems
    store.save_session_context(state.session_id, state.tenant_id, ctx,
                               state.turn_index)
