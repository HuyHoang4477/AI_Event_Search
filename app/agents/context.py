"""Ngữ cảnh mang theo giữa các lượt chat (mục 8B của kế hoạch).

**Đây là chỗ dễ rò rỉ nhất trong cả hệ thống**, vì dữ liệu tích tụ DẦN qua
nhiều lượt mà không ai để ý. Cứ mỗi lượt thêm một ít, sau 30 lượt thì mô hình
đã nhìn thấy khá nhiều.

Nên mọi chiều đều có trần CỨNG:

    tối đa 5 lượt gần nhất
    tối đa 3 dòng kết quả mỗi lượt
    tối đa 20 thực thể mỗi loại
    tối đa 8.000 byte toàn bộ ngữ cảnh

Và ngữ cảnh CHỈ được dựng từ `AggregateResult` đã kiểm chứng. Kết quả của
đường xem log thô (`/api/events/search`) không bao giờ đi vào đây — nó là một
đường riêng không chạm vào luồng tác tử.
"""

from __future__ import annotations

import json
from typing import Any

from app.config import Settings, settings as default_settings

# Loại thực thể được mang theo. Cố ý hẹp: đủ để phân giải "IP đó", "tài khoản
# đó", không đủ để dựng lại dữ liệu.
ENTITY_COLUMNS = {
    "source_ip": "source_ip",
    "destination_ip": "destination_ip",
    "user_name": "user_name",
    "host_name": "host_name",
    "may_dich": "host_name",          # tên cột tiếng Việt trong phép kiểm tra
    "tai_khoan_bi_chiem": "user_name",
}


def _short_rows(result: dict[str, Any], limit: int) -> list[list[Any]]:
    rows = result.get("rows") or []
    return [[_short(v) for v in row] for row in rows[:limit]]


def _short(v: Any, n: int = 60) -> Any:
    # Chuỗi ở đây là giá trị log (tên đăng nhập, URL...) và SẼ vào prompt của
    # lượt sau — làm sạch như mọi số liệu khác (xem results._safe_text).
    from app.query.results import _safe_text
    if isinstance(v, str):
        return _safe_text(v, n)
    if isinstance(v, list):
        return [_short(x, 30) for x in v[:5]]
    return v


def extract_entities(result: dict[str, Any] | None) -> dict[str, list[str]]:
    """Rút thực thể từ kết quả ĐÃ TỔNG HỢP, để lượt sau phân giải 'IP đó'."""
    if not result:
        return {}
    cols = result.get("columns") or []
    rows = result.get("rows") or []
    out: dict[str, list[str]] = {}
    for i, col in enumerate(cols):
        kind = ENTITY_COLUMNS.get(col)
        if not kind:
            continue
        vals: list[str] = []
        for row in rows:
            if i >= len(row):
                continue
            v = row[i]
            if isinstance(v, list):
                vals += [str(x) for x in v]
            elif v not in (None, ""):
                vals.append(str(v))
        if vals:
            out.setdefault(kind, [])
            for v in vals:
                if v not in out[kind]:
                    out[kind].append(v)
    return out


def update_context(ctx: dict[str, Any] | None, state,
                   cfg: Settings | None = None) -> dict[str, Any]:
    """Cập nhật ngữ cảnh phiên sau khi một lượt kết thúc."""
    cfg = cfg or default_settings
    ctx = dict(ctx or {})
    turns: list[dict] = list(ctx.get("turns") or [])
    entities: dict[str, list[str]] = dict(ctx.get("entities") or {})
    findings: list[dict] = list(ctx.get("findings") or [])

    turn = {
        "turn": state.turn_index,
        "prompt": state.prompt[:300],
        # Giữ NGUYÊN phiếu của lượt trước — đây là thứ cho phép lượt sau "thu
        # hẹp": bắt đầu từ phiếu cũ và chỉ sửa phần cần thiết, thay vì dựng lại
        # từ đầu. Chất lượng cao hơn hẳn.
        "ir": state.ir,
        "result_shape": None,
        "top_rows": [],
    }
    if state.result:
        turn["result_shape"] = {
            "columns": state.result.get("columns", []),
            "row_count": state.result.get("row_count", 0),
        }
        turn["top_rows"] = _short_rows(state.result, cfg.chat_max_rows_per_turn)

    turns.append(turn)
    turns = turns[-cfg.chat_max_turns_in_context:]

    for kind, vals in extract_entities(state.result).items():
        cur = entities.get(kind, [])
        for v in vals:
            if v not in cur:
                cur.append(v)
        entities[kind] = cur[-cfg.chat_max_entities_per_type:]

    if state.assessment and state.assessment.get("technique_id") not in (None, "none"):
        findings.append({
            "turn": state.turn_index,
            "technique_id": state.assessment.get("technique_id"),
            "confidence": state.assessment.get("confidence"),
            "entities": (state.assessment.get("affected_entities") or [])[:5],
        })
        findings = findings[-cfg.chat_max_turns_in_context:]

    window = ctx.get("time_window")
    if state.ir and state.ir.get("time_range"):
        # Khoảng thời gian DÍNH theo phiên: hỏi "24 giờ qua" ở lượt 1 thì lượt
        # 2 nói "IP đó" vẫn xét cùng khoảng. Đó là thứ chuyên viên SOC mặc
        # định kỳ vọng; không làm thì câu trả lời lượt 2 khó hiểu.
        window = state.ir["time_range"]

    out = {"turns": turns, "entities": entities, "findings": findings,
           "time_window": window}
    return enforce_budget(out, cfg)


def enforce_budget(ctx: dict[str, Any],
                   cfg: Settings | None = None) -> dict[str, Any]:
    """Trần CỨNG cho kích thước ngữ cảnh.

    Không có trần thì đa lượt biến thành một đường rò rỉ chậm. Cắt từ lượt cũ
    nhất trở đi — lượt gần nhất luôn quan trọng hơn.
    """
    cfg = cfg or default_settings
    for _ in range(10):
        size = len(json.dumps(ctx, ensure_ascii=False, default=str))
        if size <= cfg.chat_max_context_bytes:
            return ctx
        if len(ctx.get("turns", [])) > 1:
            ctx["turns"] = ctx["turns"][1:]
            continue
        # Chỉ còn một lượt mà vẫn quá to: bỏ phiếu chi tiết, giữ hình dạng.
        if ctx["turns"] and ctx["turns"][0].get("ir"):
            ctx["turns"][0]["ir"] = None
            continue
        ctx["turns"] = []
        return ctx
    return ctx


def render_for_prompt(ctx: dict[str, Any] | None) -> str:
    """Dựng khối ngữ cảnh đưa vào prompt của Data Agent ở lượt sau."""
    if not ctx or not ctx.get("turns"):
        return ""

    parts = ["## CÁC LƯỢT TRƯỚC TRONG PHIÊN NÀY"]
    for t in ctx["turns"]:
        parts.append(f"\nLượt {t['turn']}: \"{t['prompt']}\"")
        if t.get("ir"):
            parts.append(f"  Phiếu đã dùng: "
                         f"{json.dumps(t['ir'], ensure_ascii=False)}")
        shape = t.get("result_shape")
        if shape:
            parts.append(f"  Kết quả: {shape['row_count']} dòng, "
                         f"cột {shape['columns']}")
        for row in t.get("top_rows", []):
            parts.append(f"    {row}")

    ents = ctx.get("entities") or {}
    if ents:
        parts.append("\n## THỰC THỂ ĐÃ NHẮC TỚI")
        for kind, vals in ents.items():
            parts.append(f"  {kind}: {', '.join(str(v) for v in vals[:10])}")

    if ctx.get("time_window"):
        parts.append(f"\n## KHOẢNG THỜI GIAN ĐANG XÉT\n  "
                     f"{json.dumps(ctx['time_window'], ensure_ascii=False)}")

    fnd = ctx.get("findings") or []
    if fnd:
        parts.append("\n## KẾT LUẬN CÁC LƯỢT TRƯỚC")
        for f in fnd:
            parts.append(f"  Lượt {f['turn']}: {f['technique_id']} "
                         f"(tin cậy {f['confidence']}) — {f.get('entities')}")

    parts.append(
        "\nNếu câu hỏi lượt này là SỰ TINH CHỈNH của lượt trước, hãy bắt đầu "
        "từ phiếu lượt trước và chỉ thay đổi phần cần thiết. Nếu là câu hỏi "
        "mới hoàn toàn, hãy dựng phiếu mới.\n"
        "Nếu câu hỏi nhắc tới 'IP đó', 'tài khoản đó'... hãy dùng giá trị "
        "trong mục THỰC THỂ ĐÃ NHẮC TỚI.")
    return "\n".join(parts)


def summarize_context_used(ctx: dict[str, Any] | None,
                           prompt: str) -> dict[str, Any] | None:
    """Cho biết lượt này đã dựa vào ngữ cảnh nào — hiển thị lên giao diện.

    Quan trọng: chuyên viên phải THẤY hệ thống hiểu "IP đó" là gì, và sửa lại
    nếu hiểu sai. Không có nó thì đa lượt thành hộp đen.
    """
    if not ctx or not ctx.get("turns"):
        return None
    referenced = []
    for vals in (ctx.get("entities") or {}).values():
        for v in vals:
            if str(v) in prompt:
                referenced.append(str(v))
    return {
        "based_on_turn": ctx["turns"][-1]["turn"] if ctx["turns"] else None,
        "entities_available": {k: v[:5] for k, v
                               in (ctx.get("entities") or {}).items()},
        "entities_referenced": referenced,
        "time_window": ctx.get("time_window"),
    }
