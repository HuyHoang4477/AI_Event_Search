"""Công cụ của Security Agent (mục 7.3 của kế hoạch).

Không có bộ công cụ này thì tác tử an ninh chỉ **đọc lại** số liệu người ta đưa
cho. Có nó, tác tử tự hỏi được *"IP này còn làm gì khác trong một giờ trước
đó?"* — và đó là khác biệt giữa một bộ diễn giải kết quả và một tác tử suy luận.

Ba công cụ mang giá trị thật:

  `correlate_entity`  dựng chuỗi tấn công. Cho một IP, đếm theo TỪNG LOẠI SỰ
                      KIỆN × TỪNG Ô THỜI GIAN. Nhìn vào bảng đó là thấy ngay
                      "03:05 quét web → 03:12 dò mật khẩu → 03:14 vào được".
                      Không có nó, ba việc ấy là ba cảnh báo rời rạc.

  `check_baseline`    cơ chế DUY NHẤT cho phép tác tử kết luận "bình thường".
                      50 lần đăng nhập hỏng là lạ với máy PC-001 nhưng bình
                      thường với máy chủ mail. Một hệ thống chỉ biết kêu tấn
                      công là một hệ thống vô dụng trong SOC thật.

  `run_probe`         tác tử CHỌN phép kiểm tra để chạy, không VIẾT SQL.

Mọi công cụ ở đây đều chạy SQL **viết sẵn trong mã nguồn** trên các view đã
tổng hợp sẵn, bằng tài khoản `soc_ai_<khách hàng>`. Tác tử chỉ điền tham số có
kiểu — nó không có chỗ nào để đưa một mảnh SQL vào.
"""

from __future__ import annotations

import datetime as dt
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.agents.assessment import SecurityAssessment
from app.llm.base import ToolSpec
from app.query.executor import QueryError, run_aggregate
from app.query.results import to_llm_context
from app.tools.base import SimpleTool, ToolContext, ToolRegistry, ToolResult

# Chỉ ba loại thực thể. Hẹp có chủ đích: đây là ba thứ mà cả ba kỹ thuật của
# đề tài xoay quanh, và mỗi loại ứng với một cột ĐỊNH DANH có chỉ mục.
EntityType = Literal["source_ip", "host_name", "user_name"]


def _norm_entity(entity_type: str, value: str) -> str:
    """Mapping lưu host_name / user_name ở dạng CHỮ THƯỜNG (transform: lower).

    Người dùng hay gõ tên máy đúng như Windows hiện ("DESKTOP-6EJQ37V"); so sánh
    nguyên văn thì ra 0 sự kiện và tác tử kết luận sai "máy không có hoạt động".
    """
    return value.strip().lower() if entity_type in {"host_name", "user_name"} else value.strip()


def _esc(v: str) -> str:
    """Thoát chuỗi cho ClickHouse.

    Nhân đôi cả dấu nháy đơn LẪN gạch chéo ngược. Bỏ sót gạch chéo ngược là
    đúng lỗ hổng đã có trong `services/ingestion/main.py` của mã nguồn cũ —
    ClickHouse coi `\\` là ký tự thoát, nên chỉ nhân đôi dấu nháy là chưa đủ.
    """
    return v.replace("\\", "\\\\").replace("'", "''")


def _win(t0: dt.datetime, t1: dt.datetime) -> tuple[str, str]:
    return t0.strftime("%Y-%m-%d %H:%M:%S"), t1.strftime("%Y-%m-%d %H:%M:%S")


# ══════════════════════════════════════════════════════════════════════
# 1. correlate_entity — công cụ dựng chuỗi tấn công
# ══════════════════════════════════════════════════════════════════════

class CorrelateArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")

    entity_type: EntityType = Field(
        description="loại thực thể: source_ip, host_name, hoặc user_name")
    entity_value: str = Field(min_length=1, max_length=253,
                              description="giá trị, ví dụ '203.0.113.45'")
    lookback_minutes: int = Field(default=120, ge=5, le=1440,
                                  description="nhìn lui bao nhiêu phút")
    bucket_minutes: int = Field(default=10, ge=1, le=60,
                                description="gộp theo ô mấy phút")


def _correlate(a: CorrelateArgs, ctx: ToolContext) -> ToolResult:
    """Một thực thể đã làm gì, theo từng loại sự kiện, theo từng ô thời gian."""
    t1 = ctx.now
    t0 = t1 - dt.timedelta(minutes=a.lookback_minutes)
    lo, hi = _win(t0, t1)
    val = _esc(_norm_entity(a.entity_type, a.entity_value))
    tenant = _esc(ctx.tenant)
    n = a.bucket_minutes

    if a.entity_type == "user_name":
        # v_session_1m gom theo (IP, máy) nên không có tên tài khoản. Câu hỏi
        # "tài khoản này đã làm gì" là câu hỏi về XÁC THỰC, nên hỏi v_auth_1m.
        sql = f"""
SELECT toStartOfInterval(bucket, INTERVAL {n} MINUTE) AS o_thoi_gian,
       source_ip, host_name AS may_dich, service AS dich_vu,
       sum(attempts)  AS so_lan_thu,
       sum(failures)  AS so_lan_hong,
       sum(successes) AS so_lan_thanh_cong
FROM soc.v_auth_1m
WHERE bucket BETWEEN '{lo}' AND '{hi}' AND tenant_id = '{tenant}'
  AND (has(failed_users, '{val}') OR has(success_users, '{val}'))
GROUP BY o_thoi_gian, source_ip, may_dich, dich_vu
ORDER BY o_thoi_gian
LIMIT 60"""
    else:
        col = "source_ip" if a.entity_type == "source_ip" else "host_name"
        sql = f"""
SELECT toStartOfInterval(bucket, INTERVAL {n} MINUTE) AS o_thoi_gian,
       sum(events_total)        AS tong_su_kien,
       sum(events_web)          AS su_kien_web,
       sum(events_network)      AS su_kien_mang,
       sum(events_auth)         AS su_kien_dang_nhap,
       sum(events_process)      AS su_kien_tien_trinh,
       sum(auth_failures)       AS dang_nhap_hong,
       sum(auth_successes)      AS dang_nhap_thanh_cong,
       max(distinct_dst_ports)  AS cong_dich_khac_nhau,
       max(distinct_url_paths)  AS duong_dan_khac_nhau,
       max(distinct_users)      AS tai_khoan_khac_nhau
FROM soc.v_session_1m
WHERE bucket BETWEEN '{lo}' AND '{hi}' AND tenant_id = '{tenant}'
  AND {col} = '{val}'
GROUP BY o_thoi_gian
ORDER BY o_thoi_gian
LIMIT 60"""

    try:
        r = run_aggregate(sql.strip(), ctx.tenant, verified=True,
                          provenance="security_tool",
                          host=ctx.ch_host, port=ctx.ch_port)
    except QueryError as e:
        return ToolResult.fail("QUERY_ERROR", str(e)[:200])

    if not r.rows:
        return ToolResult(
            ok=True,
            content=f"Không có hoạt động nào của {a.entity_type}="
                    f"'{a.entity_value}' trong {a.lookback_minutes} phút qua.",
            raw={"row_count": 0})

    return ToolResult(
        ok=True,
        content=(f"Hoạt động của {a.entity_type}='{a.entity_value}' "
                 f"({a.lookback_minutes} phút qua, gộp theo {n} phút):\n"
                 f"{to_llm_context(r)}"),
        raw={"row_count": r.row_count, "columns": r.columns})


# ══════════════════════════════════════════════════════════════════════
# 2. check_baseline — cơ chế duy nhất để nói "bình thường"
# ══════════════════════════════════════════════════════════════════════

class BaselineArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")

    entity_type: Literal["source_ip", "host_name"] = "host_name"
    entity_value: str = Field(min_length=1, max_length=253)
    metric: Literal["auth_failures", "auth_successes", "events_total"] = \
        "auth_failures"
    baseline_days: int = Field(default=7, ge=1, le=30,
                               description="lấy bao nhiêu ngày làm nền")


def _baseline(a: BaselineArgs, ctx: ToolContext) -> ToolResult:
    """So sánh giờ gần nhất với chính lịch sử của thực thể đó.

    Đặt câu hỏi đúng: KHÔNG phải "50 lần hỏng có nhiều không?" mà là "50 lần
    hỏng có nhiều **với máy này** không?".
    """
    t1 = ctx.now
    cur0 = t1 - dt.timedelta(hours=1)
    base0 = t1 - dt.timedelta(days=a.baseline_days)
    col = a.entity_type
    val = _esc(_norm_entity(a.entity_type, a.entity_value))
    tenant = _esc(ctx.tenant)
    m = a.metric

    # Nền tính theo GIỜ rồi lấy trung bình/lớn nhất, để so sánh cùng đơn vị
    # với giờ gần nhất. So một giờ với tổng của bảy ngày là so sai đơn vị.
    sql = f"""
WITH theo_gio AS (
    SELECT toStartOfHour(bucket) AS gio, sum({m}) AS gia_tri
    FROM soc.v_session_1m
    WHERE bucket BETWEEN '{base0:%Y-%m-%d %H:%M:%S}' AND '{t1:%Y-%m-%d %H:%M:%S}'
      AND tenant_id = '{tenant}' AND {col} = '{val}'
    GROUP BY gio
)
SELECT
    -- ifNull: avgIf trên KHÔNG dòng nào trả về NaN, và NaN lọt ra tận prompt
    -- thành "trung bình mỗi giờ: nan" — vô nghĩa với người đọc và là đúng loại
    -- số mà tác tử sẽ trích dẫn lại như thể nó có ý nghĩa.
    ifNull(round(avgIf(gia_tri, gio < '{cur0:%Y-%m-%d %H:%M:%S}'), 2), 0) AS nen_trung_binh_moi_gio,
    max(if(gio < '{cur0:%Y-%m-%d %H:%M:%S}', gia_tri, 0))       AS nen_cao_nhat_moi_gio,
    countIf(gio <  '{cur0:%Y-%m-%d %H:%M:%S}')                  AS so_gio_lam_nen,
    sumIf(gia_tri, gio >= '{cur0:%Y-%m-%d %H:%M:%S}')           AS gio_gan_nhat
FROM theo_gio"""

    try:
        r = run_aggregate(sql.strip(), ctx.tenant, verified=True,
                          provenance="security_tool",
                          host=ctx.ch_host, port=ctx.ch_port)
    except QueryError as e:
        return ToolResult.fail("QUERY_ERROR", str(e)[:200])

    if not r.rows:
        return ToolResult(ok=True,
                          content=f"Không có dữ liệu nền cho {col}="
                                  f"'{a.entity_value}'.",
                          raw={"row_count": 0})

    avg, peak, hours, cur = r.rows[0]
    def _num(v) -> float:
        """NaN và None đều thành 0. Một con số 'nan' trong prompt tệ hơn số 0:
        tác tử sẽ trích dẫn lại nó như thể nó có nghĩa."""
        try:
            f = float(v)
        except (TypeError, ValueError):
            return 0.0
        return 0.0 if f != f else f            # f != f chỉ đúng với NaN

    avg, cur, peak = _num(avg), _num(cur), _num(peak)

    if not hours:
        verdict = ("CHƯA CÓ NỀN — thực thể này không có lịch sử trước đó. "
                   "Không kết luận được là bất thường hay không.")
    elif cur > max(peak, avg * 3) and cur > 0:
        verdict = (f"BẤT THƯỜNG — giờ gần nhất ({cur:g}) vượt cả mức cao nhất "
                   f"từng ghi nhận ({peak:g}) trong {a.baseline_days} ngày qua.")
    elif cur <= peak:
        verdict = (f"TRONG NGƯỠNG BÌNH THƯỜNG — giờ gần nhất ({cur:g}) không "
                   f"vượt mức cao nhất từng ghi nhận ({peak:g}). Đây có thể là "
                   f"hoạt động thường ngày của thực thể này.")
    else:
        verdict = f"CAO HƠN TRUNG BÌNH nhưng chưa vượt đỉnh lịch sử."

    return ToolResult(
        ok=True,
        content=(f"Nền của {col}='{a.entity_value}', chỉ số '{m}':\n"
                 f"  giờ gần nhất        : {cur:g}\n"
                 f"  trung bình mỗi giờ  : {avg:g}  (trên {hours} giờ có dữ liệu)\n"
                 f"  cao nhất mỗi giờ    : {peak:g}\n"
                 f"  => {verdict}"),
        raw={"current": cur, "avg": avg, "peak": peak, "hours": hours})


# ══════════════════════════════════════════════════════════════════════
# 3. run_probe — chọn phép kiểm tra, không viết SQL
# ══════════════════════════════════════════════════════════════════════

class RunProbeArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")

    technique_id: Literal["T1046", "T1110", "T1078"]
    lookback_minutes: int = Field(default=1440, ge=5, le=10080)


def _run_probe(a: RunProbeArgs, ctx: ToolContext) -> ToolResult:
    from app.detect.probes import PROBES

    t1 = ctx.now
    t0 = t1 - dt.timedelta(minutes=a.lookback_minutes)
    p = PROBES[a.technique_id](ctx.tenant, t0, t1,
                               sources=(ctx.extra or {}).get("source_systems"),
                               host=ctx.ch_host, port=ctx.ch_port)
    if p.error:
        return ToolResult.fail("PROBE_ERROR", p.error[:200])
    if not p.triggered or p.result is None:
        return ToolResult(
            ok=True,
            content=(f"{a.technique_id} — KHÔNG kích hoạt trong "
                     f"{a.lookback_minutes} phút qua. Ngưỡng: {p.thresholds}"),
            raw={"triggered": False})
    return ToolResult(
        ok=True,
        content=(f"{a.technique_id} — {p.name} KÍCH HOẠT\n"
                 f"Ngưỡng: {p.thresholds}\n{to_llm_context(p.result)}"),
        raw={"triggered": True, "row_count": p.row_count})


# ══════════════════════════════════════════════════════════════════════
# 4-5. Tra tài liệu MITRE
# ══════════════════════════════════════════════════════════════════════

class KnowledgeArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")

    technique_ids: list[str] = Field(min_length=1, max_length=4,
                                     description="ví dụ ['T1110']")
    chunk_type: Literal["all", "description", "detection", "mitigation"] = "all"


def _search_knowledge(a: KnowledgeArgs, ctx: ToolContext) -> ToolResult:
    from app.rag import knowledge

    kinds = None if a.chunk_type == "all" else (a.chunk_type,)
    chunks = knowledge.retrieve(a.technique_ids, chunk_types=kinds)
    if not chunks:
        return ToolResult(
            ok=True,
            content=f"Không có tài liệu cho {a.technique_ids}. Phạm vi đề tài "
                    f"chỉ gồm T1046, T1110, T1078 và các nhánh con.")
    return ToolResult(ok=True, content=knowledge.render(chunks),
                      raw={"chunks": len(chunks)})


class TechniqueArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")

    technique_id: str = Field(pattern=r"^T\d{4}(\.\d{3})?$")


def _technique_details(a: TechniqueArgs, ctx: ToolContext) -> ToolResult:
    from app.rag import knowledge

    chunks = knowledge.retrieve([a.technique_id])
    if not chunks:
        return ToolResult.fail(
            "NOT_IN_SCOPE",
            f"{a.technique_id} không nằm trong phạm vi đề tài (T1046, T1110, "
            f"T1078). Chỉ được gán một trong ba mã đó hoặc 'none'.")
    mits = knowledge.mitigations([a.technique_id])
    body = knowledge.render(chunks)
    if mits:
        body += "\n\nBiện pháp khắc phục:\n" + "\n".join(
            f"- {m['id']} {m['name']}" for m in mits)
    return ToolResult(ok=True, content=body, raw={"chunks": len(chunks)})


# ══════════════════════════════════════════════════════════════════════
# 6. submit_assessment — công cụ kết thúc
# ══════════════════════════════════════════════════════════════════════

class SubmitAssessmentArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # Kiểu ĐẦY ĐỦ, không phải `dict`. Nhờ vậy một kết luận sai cấu trúc (thiếu
    # `reasoning`, gán mã kỹ thuật ngoài phạm vi, `confidence` không hợp lệ) bị
    # bắt ngay ở khâu kiểm tham số và trở thành MỘT LƯỢT SỬA, y như phiếu truy
    # vấn sai. Nhận `dict` thì lỗi ấy chỉ nổ ra sau khi vòng lặp đã kết thúc,
    # lúc không còn cơ hội sửa nữa.
    assessment: SecurityAssessment


# ══════════════════════════════════════════════════════════════════════
# Đăng ký
# ══════════════════════════════════════════════════════════════════════

def build_security_registry() -> ToolRegistry:
    def tool(name, desc, schema, fn, terminal=False):
        return SimpleTool(
            spec=ToolSpec(name=name, description=desc, args_schema=schema,
                          returns_aggregate=True, terminal=terminal),
            fn=fn)

    reg = ToolRegistry([
        tool("correlate_entity",
             "Cho một IP / máy / tài khoản, xem nó đã làm gì theo TỪNG LOẠI SỰ "
             "KIỆN và TỪNG Ô THỜI GIAN. Dùng để kiểm tra xem một cuộc tấn công "
             "có nhiều giai đoạn hay không. "
             'Ví dụ: {"entity_type": "source_ip", "entity_value": '
             '"203.0.113.45", "lookback_minutes": 120}',
             CorrelateArgs, _correlate),

        tool("check_baseline",
             "So sánh hoạt động hiện tại của một thực thể với CHÍNH LỊCH SỬ "
             "của nó. Dùng để tránh báo động giả: 50 lần đăng nhập hỏng là lạ "
             "với máy nhân viên nhưng bình thường với máy chủ mail. "
             'Ví dụ: {"entity_type": "host_name", "entity_value": "mail", '
             '"metric": "auth_failures"}',
             BaselineArgs, _baseline),

        tool("run_probe",
             "Chạy lại MỘT phép kiểm tra phát hiện trên một khoảng thời gian "
             "khác. Dùng khi nghi một giai đoạn xảy ra sớm hơn khoảng đang xét. "
             'Ví dụ: {"technique_id": "T1046", "lookback_minutes": 180}',
             RunProbeArgs, _run_probe),

        tool("search_attack_knowledge",
             "Tra tài liệu MITRE ATT&CK theo mã kỹ thuật, lọc theo loại nội "
             'dung. Ví dụ: {"technique_ids": ["T1110"], "chunk_type": '
             '"detection"}',
             KnowledgeArgs, _search_knowledge),

        tool("get_technique_details",
             "Tra chi tiết MỘT mã kỹ thuật kèm các biện pháp khắc phục. "
             'Ví dụ: {"technique_id": "T1078"}',
             TechniqueArgs, _technique_details),

        tool("submit_assessment",
             "Nộp kết luận cuối cùng. Gọi khi đã đủ bằng chứng. Mọi con số "
             "trong phần evidence phải chép nguyên văn từ bảng đã xem.",
             SubmitAssessmentArgs,
             lambda a, c: ToolResult(ok=True, content="đã nộp",
                                     raw=a.assessment.model_dump(mode="json")),
             terminal=True),
    ])
    reg.assert_read_only()
    return reg
