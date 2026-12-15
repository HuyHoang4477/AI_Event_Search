"""Chuyển đổi payload báo cáo thành PDF nhị phân, Markdown, JSON và CSV an toàn.

PDF dùng ReportLab + font DejaVuSans đóng gói sẵn trong `app/reports/fonts/`
để hiển thị chuẩn dấu tiếng Việt trên cả Windows, Linux và Docker slim mà
không cần cài thêm thư viện hệ thống.
"""

from __future__ import annotations

import csv
import io
import json
from html import escape as _html_esc
from pathlib import Path
from typing import Any

_FONTS_DIR = Path(__file__).resolve().parent / "fonts"
_FONTS_REGISTERED = False
_FONT_REGULAR = "AES-Sans"
_FONT_BOLD = "AES-Sans-Bold"
_FONT_MONO = "AES-Mono"

_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


def _ensure_fonts() -> tuple[str, str, str]:
    """Đăng ký font Unicode tiếng Việt một lần; fallback hệ thống nếu thiếu."""
    global _FONTS_REGISTERED
    if _FONTS_REGISTERED:
        return _FONT_REGULAR, _FONT_BOLD, _FONT_MONO

    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont

    candidates = {
        _FONT_REGULAR: [
            _FONTS_DIR / "DejaVuSans.ttf",
            Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
            Path("C:/Windows/Fonts/arial.ttf"),
        ],
        _FONT_BOLD: [
            _FONTS_DIR / "DejaVuSans-Bold.ttf",
            Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
            Path("C:/Windows/Fonts/arialbd.ttf"),
        ],
        _FONT_MONO: [
            _FONTS_DIR / "DejaVuSansMono.ttf",
            Path("/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf"),
            Path("C:/Windows/Fonts/cour.ttf"),
        ],
    }
    for name, paths in candidates.items():
        for p in paths:
            if p.is_file():
                pdfmetrics.registerFont(TTFont(name, str(p)))
                break
        else:
            # Fallback cuối cùng nếu môi trường không có font TTF nào.
            return "Helvetica", "Helvetica-Bold", "Courier"

    _FONTS_REGISTERED = True
    return _FONT_REGULAR, _FONT_BOLD, _FONT_MONO


# ══════════════════════════════════════════════════════════════════════
# 1. CSV AN TOÀN (CHỐNG FORMULA INJECTION + UTF-8 BOM)
# ══════════════════════════════════════════════════════════════════════
def sanitize_csv_cell(value: Any) -> str:
    """Vô hiệu hoá CSV Formula Injection (Excel/Calc) và chuẩn hoá chuỗi."""
    if value is None:
        return ""
    if isinstance(value, (dict, list)):
        text = json.dumps(value, ensure_ascii=False, default=str)
    else:
        text = str(value)
    if text and text[0] in _FORMULA_PREFIXES:
        return "'" + text
    return text


def render_safe_csv(columns: list[str], rows: list[list[Any]]) -> str:
    """Xuất CSV kèm UTF-8 BOM để mở đúng tiếng Việt trên Excel."""
    buf = io.StringIO()
    buf.write("\ufeff")
    writer = csv.writer(buf, quoting=csv.QUOTE_MINIMAL)
    writer.writerow([sanitize_csv_cell(c) for c in columns])
    for row in rows:
        writer.writerow([sanitize_csv_cell(v) for v in row])
    return buf.getvalue()


# ══════════════════════════════════════════════════════════════════════
# 2. JSON
# ══════════════════════════════════════════════════════════════════════
def render_json(payload: dict[str, Any]) -> bytes:
    return json.dumps(payload, ensure_ascii=False, indent=2, default=str).encode("utf-8")


# ══════════════════════════════════════════════════════════════════════
# 3. MARKDOWN
# ══════════════════════════════════════════════════════════════════════
def _md_cell(value: Any) -> str:
    s = "" if value is None else str(value)
    return s.replace("|", "\\|").replace("\n", " ")[:160]


def _md_table(columns: list[str], rows: list[list[Any]], max_rows: int = 100) -> list[str]:
    if not columns:
        return ["_Không có dữ liệu bảng._"]
    out = [
        "| " + " | ".join(_md_cell(c) for c in columns) + " |",
        "| " + " | ".join("---" for _ in columns) + " |",
    ]
    for r in rows[:max_rows]:
        padded = list(r) + [""] * max(0, len(columns) - len(r))
        out.append("| " + " | ".join(_md_cell(v) for v in padded[:len(columns)]) + " |")
    if len(rows) > max_rows:
        out.append(f"\n_... còn {len(rows) - max_rows} dòng được lược bớt._")
    return out


def render_markdown(payload: dict[str, Any]) -> str:
    meta = payload.get("metadata") or {}
    sha = (payload.get("integrity") or {}).get("content_sha256", "")
    lines = [
        f"# {payload.get('title', 'Báo cáo SOC')}",
        "",
        "| Thuộc tính | Giá trị |",
        "| --- | --- |",
        f"| Loại báo cáo | `{payload.get('report_type')}` |",
        f"| Khách hàng (Tenant) | `{meta.get('tenant_id', '')}` |",
        f"| Người xuất | {meta.get('created_by', '')} |",
        f"| Thời điểm tạo (UTC) | `{meta.get('generated_at_utc', '')}` |",
        f"| SHA-256 kiểm chứng | `{sha}` |",
        "",
    ]

    if payload.get("report_type") == "investigation":
        lines.append(f"- **Kiến trúc điều tra:** {meta.get('investigation_architecture', 'LLM + RAG')}")
        lines.append(f"- **Phiên điều tra:** `{meta.get('session_id', '')}` ({meta.get('turn_count', 0)} lượt)")
        lines.append("- **Log thô nhúng kèm:** Không (chỉ gồm dữ liệu tổng hợp đã kiểm duyệt)")
        lines.append("")

        for turn in payload.get("turns") or []:
            lines.append(f"## Lượt #{turn.get('turn_index')}: {turn.get('prompt', '')}")
            lines.append("")
            ex = turn.get("executive_summary") or {}
            lines.append("### 1. Tóm tắt & Kết luận")
            lines.append(f"- **Mức độ:** `{ex.get('severity', 'info')}`")
            ev_ok = ex.get("evidence_verified")
            ev_label = "Đã xác minh" if ev_ok is True else ("Cần xem lại" if ev_ok is False else "Không áp dụng")
            lines.append(f"- **Kiểm chứng bằng chứng:** {ev_label}")
            if ex.get("answer"):
                lines.append("")
                lines.append(ex["answer"])
            for hl in ex.get("highlights") or []:
                lines.append(f"- {hl}")
            lines.append("")

            qt = turn.get("query_transparency") or {}
            lines.append("### 2. Minh bạch Truy vấn (Audit Trail)")
            lines.append(f"- **Duyệt bởi:** `{qt.get('approved_by') or '—'}` lúc `{qt.get('approved_at') or '—'}`")
            lines.append(f"- **Chỉnh sửa SQL thủ công:** {'Có' if qt.get('sql_edited_by_human') else 'Không'}")
            lines.append(f"- **Số dòng kết quả:** {qt.get('row_count', 0)}")
            if qt.get("sql_executed"):
                lines.append("")
                lines.append("```sql")
                lines.append(qt["sql_executed"])
                lines.append("```")
            lines.append("")

            res = turn.get("results") or {}
            lines.append("### 3. Bảng Số liệu Tổng hợp")
            lines.extend(_md_table(res.get("columns") or [], res.get("rows") or []))
            lines.append("")

            sf = turn.get("security_findings") or {}
            lines.append("### 4. Phát hiện An ninh & Khuyến nghị")
            if sf.get("summary"):
                lines.append(sf["summary"])
                lines.append("")
            for f in sf.get("findings") or []:
                if isinstance(f, dict):
                    tid = f.get("technique_id") or f.get("id") or ""
                    name = f.get("name") or f.get("title") or ""
                    desc = f.get("summary") or f.get("detail") or f.get("evidence") or ""
                    lines.append(f"- **{tid} {name}**: {desc}".strip())
                else:
                    lines.append(f"- {f}")
            recs = sf.get("recommendations") or []
            if recs:
                lines.append("")
                lines.append("**Khuyến nghị xử lý:**")
                for rec in recs:
                    lines.append(f"- {rec}")
            lines.append("")

    else:
        summary = payload.get("summary") or {}
        lines.append("## 1. Chỉ số Tổng quan")
        lines.extend(_md_table(
            ["Chỉ số", "Giá trị"],
            [
                ["Tổng sự kiện", summary.get("total_events", 0)],
                ["IP nguồn phân biệt", summary.get("distinct_ips", 0)],
                ["Tài khoản phân biệt", summary.get("distinct_users", 0)],
                ["Máy chủ (Hosts)", summary.get("distinct_hosts", 0)],
                ["Nguồn log hoạt động", summary.get("distinct_sources", 0)],
                ["Sự kiện thất bại", summary.get("failures", 0)],
                ["Sự kiện thành công", summary.get("successes", 0)],
            ],
        ))
        lines.append("")

        signals = payload.get("signals") or []
        lines.append("## 2. Tín hiệu Phát hiện MITRE ATT&CK (Rule-based)")
        if signals:
            lines.extend(_md_table(
                ["Kỹ thuật", "Tactic", "Trạng thái", "Số khớp"],
                [
                    [
                        f"{s.get('technique_id', '')} {s.get('name', '')}".strip(),
                        s.get("tactic", ""),
                        "KÍCH HOẠT" if s.get("triggered") else "Bình thường",
                        s.get("count", 0),
                    ]
                    for s in signals
                ],
            ))
        else:
            lines.append("_Không có tín hiệu nào._")
        lines.append("")

        ml = payload.get("ml_shadow") or {}
        if ml.get("affects_alerts"):
            lines.append("## 3. Phát hiện ML (MITRE ATT&CK · Tích hợp Security Agent)")
        else:
            lines.append("## 3. ML Shadow · Quan sát Thử nghiệm (Không tạo cảnh báo)")
        lines.append(f"> {ml.get('disclaimer', '')}")
        lines.append("")
        ml_items = ml.get("items") or []
        if ml_items:
            lines.extend(_md_table(
                ["Kỹ thuật / Model", "Phiên bản", "Cửa sổ chấm", "Vượt ngưỡng", "Tỷ lệ %", "Ngưỡng", "Điểm TB", "p95"],
                [
                    [
                        (f"{i.get('technique_id')} · {i.get('model_name', '')}"
                         if i.get("technique_id") else i.get("model_name", "")),
                        i.get("model_version", ""),
                        i.get("windows_scored", 0), i.get("would_alert", 0),
                        i.get("alert_rate_pct", 0), i.get("decision_threshold", 0),
                        i.get("avg_score", 0), i.get("p95_score", 0),
                    ]
                    for i in ml_items
                ],
            ))
        else:
            lines.append("_Chưa có batch chấm điểm ML nào trong 30 ngày gần nhất._")
        lines.append("")

    return "\n".join(lines).strip() + "\n"


# ══════════════════════════════════════════════════════════════════════
# 4. PDF NHỊ PHÂN (REPORTLAB + UNICODE TIẾNG VIỆT)
# ══════════════════════════════════════════════════════════════════════
def _p(text: Any, style: Any) -> Any:
    from reportlab.platypus import Paragraph

    safe = _html_esc("" if text is None else str(text)).replace("\n", "<br/>")
    return Paragraph(safe, style)


def _pdf_table(
    headers: list[str],
    rows: list[list[Any]],
    *,
    body_style: Any,
    head_style: Any,
    page_width: float,
    max_rows: int = 80,
) -> Any:
    from reportlab.lib import colors
    from reportlab.platypus import Table, TableStyle

    ncols = max(1, len(headers))
    col_w = page_width / ncols
    data = [[_p(h, head_style) for h in headers]]
    for row in rows[:max_rows]:
        padded = list(row) + [""] * max(0, ncols - len(row))
        data.append([_p(str(v)[:180] if v is not None else "", body_style)
                     for v in padded[:ncols]])
    t = Table(data, colWidths=[col_w] * ncols, repeatRows=1)
    t.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0f172a")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f8fafc")]),
        ("GRID", (0, 0), (-1, -1), 0.35, colors.HexColor("#cbd5e1")),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
        ("LEFTPADDING", (0, 0), (-1, -1), 5),
        ("RIGHTPADDING", (0, 0), (-1, -1), 5),
    ]))
    return t


def render_pdf(payload: dict[str, Any]) -> bytes:
    """Sinh file PDF nhị phân chuẩn A4, hỗ trợ đầy đủ dấu tiếng Việt."""
    try:
        from reportlab.lib import colors
        from reportlab.lib.pagesizes import A4
        from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
        from reportlab.lib.units import mm
        from reportlab.platypus import (
            HRFlowable,
            Preformatted,
            SimpleDocTemplate,
            Spacer,
            Table,
            TableStyle,
        )
    except ModuleNotFoundError as exc:
        raise RuntimeError(
            "Thiếu thư viện reportlab trong container backend. "
            "Chạy `docker compose up -d --build backend` (hoặc `uv sync`) để cập nhật."
        ) from exc

    f_reg, f_bold, f_mono = _ensure_fonts()
    buf = io.BytesIO()
    margin = 16 * mm
    doc = SimpleDocTemplate(
        buf,
        pagesize=A4,
        leftMargin=margin,
        rightMargin=margin,
        topMargin=18 * mm,
        bottomMargin=18 * mm,
        title=str(payload.get("title") or "Báo cáo SOC"),
        author="AI Event Search Platform",
    )
    usable_w = A4[0] - 2 * margin
    base = getSampleStyleSheet()

    s_title = ParagraphStyle(
        "AESTitle", parent=base["Title"], fontName=f_bold, fontSize=15,
        leading=20, textColor=colors.HexColor("#0f172a"), alignment=0, spaceAfter=4,
    )
    s_sub = ParagraphStyle(
        "AESSub", parent=base["Normal"], fontName=f_reg, fontSize=8.5,
        leading=12, textColor=colors.HexColor("#475569"), spaceAfter=8,
    )
    s_h2 = ParagraphStyle(
        "AESH2", parent=base["Heading2"], fontName=f_bold, fontSize=11.5,
        leading=15, textColor=colors.HexColor("#0f766e"), spaceBefore=10, spaceAfter=4,
    )
    s_h3 = ParagraphStyle(
        "AESH3", parent=base["Heading3"], fontName=f_bold, fontSize=9.5,
        leading=13, textColor=colors.HexColor("#1e293b"), spaceBefore=6, spaceAfter=3,
    )
    s_body = ParagraphStyle(
        "AESBody", parent=base["Normal"], fontName=f_reg, fontSize=8.5,
        leading=12.5, textColor=colors.HexColor("#0f172a"), spaceAfter=4,
    )
    s_cell = ParagraphStyle(
        "AESCell", parent=base["Normal"], fontName=f_reg, fontSize=7.5,
        leading=10, textColor=colors.HexColor("#0f172a"),
    )
    s_head = ParagraphStyle(
        "AESHead", parent=base["Normal"], fontName=f_bold, fontSize=7.5,
        leading=10, textColor=colors.white,
    )
    s_code = ParagraphStyle(
        "AESCode", parent=base["Code"], fontName=f_mono, fontSize=7.2,
        leading=9.5, textColor=colors.HexColor("#0f172a"),
        backColor=colors.HexColor("#f1f5f9"), borderColor=colors.HexColor("#cbd5e1"),
        borderWidth=0.5, borderPadding=6, leftIndent=0, rightIndent=0,
    )
    s_warn = ParagraphStyle(
        "AESWarn", parent=s_body, fontSize=8, leading=11,
        textColor=colors.HexColor("#92400e"), backColor=colors.HexColor("#fffbeb"),
        borderColor=colors.HexColor("#fcd34d"), borderWidth=0.6, borderPadding=6,
    )

    meta = payload.get("metadata") or {}
    sha = (payload.get("integrity") or {}).get("content_sha256", "")

    story: list[Any] = [
        _p("AI EVENT SEARCH & INVESTIGATION PLATFORM", s_sub),
        _p(payload.get("title") or "Báo cáo SOC", s_title),
        HRFlowable(width="100%", thickness=1, color=colors.HexColor("#0f766e"), spaceAfter=8),
    ]

    meta_rows = [
        ["Loại báo cáo", payload.get("report_type", ""), "Khách hàng (Tenant)", meta.get("tenant_id", "")],
        ["Người xuất", meta.get("created_by", ""), "Thời điểm (UTC)", meta.get("generated_at_utc", "")],
    ]
    if payload.get("report_type") == "investigation":
        meta_rows.append([
            "Phiên điều tra", meta.get("session_id", ""),
            "Kiến trúc", meta.get("investigation_architecture", "LLM + RAG"),
        ])
    else:
        flt = meta.get("filters") or {}
        meta_rows.append([
            "Phạm vi lọc", f"{flt.get('hours', 24)} giờ · nguồn: {flt.get('source', 'all')}",
            "Neo dữ liệu tới", meta.get("anchored_to") or "—",
        ])

    meta_tbl = Table(
        [[_p(c, s_cell) for c in r] for r in meta_rows],
        colWidths=[usable_w * 0.18, usable_w * 0.32, usable_w * 0.18, usable_w * 0.32],
    )
    meta_tbl.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (0, -1), colors.HexColor("#f1f5f9")),
        ("BACKGROUND", (2, 0), (2, -1), colors.HexColor("#f1f5f9")),
        ("GRID", (0, 0), (-1, -1), 0.35, colors.HexColor("#cbd5e1")),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
        ("LEFTPADDING", (0, 0), (-1, -1), 5),
        ("RIGHTPADDING", (0, 0), (-1, -1), 5),
    ]))
    story.extend([meta_tbl, Spacer(1, 8)])

    if payload.get("report_type") == "investigation":
        for turn in payload.get("turns") or []:
            story.append(_p(f"Lượt #{turn.get('turn_index')}: {turn.get('prompt', '')}", s_h2))

            ex = turn.get("executive_summary") or {}
            ev_ok = ex.get("evidence_verified")
            ev_txt = "Đã xác minh" if ev_ok is True else ("Cần xem lại" if ev_ok is False else "Không áp dụng")
            story.append(_p("1. Tóm tắt & Kết luận", s_h3))
            story.append(_p(
                f"Mức độ: {ex.get('severity', 'info').upper()}  |  Kiểm chứng bằng chứng: {ev_txt}",
                s_sub,
            ))
            if ex.get("answer"):
                story.append(_p(ex["answer"], s_body))
            for hl in ex.get("highlights") or []:
                story.append(_p(f"• {hl}", s_body))

            qt = turn.get("query_transparency") or {}
            story.append(_p("2. Minh bạch Truy vấn (Audit Trail)", s_h3))
            story.append(_p(
                f"Duyệt bởi: {qt.get('approved_by') or '—'} | "
                f"Sửa SQL tay: {'Có' if qt.get('sql_edited_by_human') else 'Không'} | "
                f"Số dòng trả về: {qt.get('row_count', 0)}",
                s_sub,
            ))
            if qt.get("sql_executed"):
                story.append(Preformatted(qt["sql_executed"][:3000], s_code))
                story.append(Spacer(1, 5))

            res = turn.get("results") or {}
            cols = res.get("columns") or []
            rows = res.get("rows") or []
            story.append(_p(f"3. Bảng Số liệu Tổng hợp ({len(rows)}/{res.get('total_rows', len(rows))} dòng)", s_h3))
            if cols:
                story.append(_pdf_table(
                    cols, rows, body_style=s_cell, head_style=s_head, page_width=usable_w,
                ))
            else:
                story.append(_p("Không có dữ liệu bảng.", s_body))

            sf = turn.get("security_findings") or {}
            story.append(_p("4. Phát hiện An ninh & Khuyến nghị", s_h3))
            if sf.get("summary"):
                story.append(_p(sf["summary"], s_body))
            for f in sf.get("findings") or []:
                if isinstance(f, dict):
                    tid = f.get("technique_id") or f.get("id") or ""
                    name = f.get("name") or f.get("title") or ""
                    desc = f.get("summary") or f.get("detail") or f.get("evidence") or ""
                    story.append(_p(f"• [{tid}] {name}: {desc}", s_body))
                else:
                    story.append(_p(f"• {f}", s_body))
            recs = sf.get("recommendations") or []
            if recs:
                story.append(_p("Khuyến nghị xử lý:", s_h3))
                for rec in recs:
                    story.append(_p(f"• {rec}", s_body))
            story.append(Spacer(1, 8))
    else:
        summary = payload.get("summary") or {}
        story.append(_p("1. Chỉ số Tổng quan", s_h2))
        story.append(_pdf_table(
            ["Chỉ số", "Giá trị"],
            [
                ["Tổng sự kiện", summary.get("total_events", 0)],
                ["IP nguồn phân biệt", summary.get("distinct_ips", 0)],
                ["Tài khoản phân biệt", summary.get("distinct_users", 0)],
                ["Máy chủ (Hosts)", summary.get("distinct_hosts", 0)],
                ["Nguồn log hoạt động", summary.get("distinct_sources", 0)],
                ["Sự kiện thất bại", summary.get("failures", 0)],
                ["Sự kiện thành công", summary.get("successes", 0)],
            ],
            body_style=s_cell, head_style=s_head, page_width=usable_w,
        ))

        signals = payload.get("signals") or []
        story.append(_p("2. Tín hiệu Phát hiện MITRE ATT&CK (Rule-based)", s_h2))
        if signals:
            story.append(_pdf_table(
                ["Kỹ thuật", "Tactic", "Trạng thái", "Số khớp"],
                [
                    [
                        f"{s.get('technique_id', '')} {s.get('name', '')}".strip(),
                        s.get("tactic", ""),
                        "KÍCH HOẠT" if s.get("triggered") else "Bình thường",
                        s.get("count", 0),
                    ]
                    for s in signals
                ],
                body_style=s_cell, head_style=s_head, page_width=usable_w,
            ))
        else:
            story.append(_p("Không có tín hiệu phát hiện trong khoảng thời gian này.", s_body))

        ml = payload.get("ml_shadow") or {}
        ml_heading = (
            "3. Phát hiện ML (MITRE ATT&CK · Tích hợp Security Agent)"
            if ml.get("affects_alerts")
            else "3. ML Shadow · Quan sát Thử nghiệm"
        )
        story.append(_p(ml_heading, s_h2))
        story.append(_p(ml.get("disclaimer") or "", s_warn))
        story.append(Spacer(1, 4))
        ml_items = ml.get("items") or []
        if ml_items:
            story.append(_pdf_table(
                ["Kỹ thuật / Model", "Version", "Cửa sổ", "Vượt ngưỡng", "Tỷ lệ %", "Ngưỡng", "TB", "p95"],
                [
                    [
                        (f"{i.get('technique_id')} · {i.get('model_name', '')}"
                         if i.get("technique_id") else i.get("model_name", "")),
                        i.get("model_version", ""),
                        i.get("windows_scored", 0), i.get("would_alert", 0),
                        i.get("alert_rate_pct", 0), i.get("decision_threshold", 0),
                        i.get("avg_score", 0), i.get("p95_score", 0),
                    ]
                    for i in ml_items
                ],
                body_style=s_cell, head_style=s_head, page_width=usable_w,
            ))
        else:
            story.append(_p("Chưa có batch chấm điểm ML nào trong 30 ngày gần nhất.", s_body))

    def _footer(canvas, doc_obj):
        canvas.saveState()
        canvas.setFont(f_reg, 7.5)
        canvas.setFillColor(colors.HexColor("#64748b"))
        canvas.drawString(margin, 10 * mm, f"AES Report · SHA-256: {sha[:24]}...")
        canvas.drawRightString(A4[0] - margin, 10 * mm, f"Trang {doc_obj.page}")
        canvas.restoreState()

    doc.build(story, onFirstPage=_footer, onLaterPages=_footer)
    return buf.getvalue()
