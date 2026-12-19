#!/usr/bin/env python3
"""Generate clean academic-style PNG figures for the AES E2E evaluation report.

Design rules (academic thesis / IEEE standard):
  - Pure white canvas, crisp left/bottom axes, subtle light-gray gridlines.
  - NO baked-in figure titles, subtitles, pill badges, or long footers
    (captions belong in the Word/Markdown document below each figure).
  - Muted, print-friendly academic color palette (navy, steel blue, teal, warm gray).
  - Plain, clear Vietnamese labels throughout.
"""
from __future__ import annotations

import csv
import math
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[2]
CSV_PATH = ROOT / "evidence" / "scenario-runs" / "e2e_scores.csv"
OUT_DIR = ROOT / "docs" / "figures"
FONT_REG = ROOT / "app" / "reports" / "fonts" / "DejaVuSans.ttf"
FONT_BOLD = ROOT / "app" / "reports" / "fonts" / "DejaVuSans-Bold.ttf"

# Academic print-friendly palette (muted, clean contrast)
WHITE = (255, 255, 255)
INK = (30, 41, 59)
SUB = (71, 85, 105)
AXIS = (100, 116, 139)
GRID = (226, 232, 240)

NAVY = (30, 58, 138)        # Primary series 1
STEEL = (59, 130, 246)      # Primary series 2
TEAL = (15, 118, 110)       # Primary series 3
OCHRE = (180, 83, 9)        # Highlight / contrast series
LIGHT_STEEL = (191, 219, 254)
LIGHT_GRAY = (203, 213, 225)


def _font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(str(FONT_BOLD if bold else FONT_REG), size)


def _tw(draw: ImageDraw.ImageDraw, text: str, font: ImageFont.FreeTypeFont) -> int:
    b = draw.textbbox((0, 0), text, font=font)
    return int(b[2] - b[0])


def _centered(draw: ImageDraw.ImageDraw, x: float, y: float, text: str,
              font: ImageFont.FreeTypeFont, fill: tuple[int, int, int]) -> None:
    draw.text((x - _tw(draw, text, font) / 2, y), text, font=font, fill=fill)


def _right(draw: ImageDraw.ImageDraw, x: float, y: float, text: str,
           font: ImageFont.FreeTypeFont, fill: tuple[int, int, int]) -> None:
    draw.text((x - _tw(draw, text, font), y), text, font=font, fill=fill)


def _rotated_y_label(img: Image.Image, text: str, font: ImageFont.FreeTypeFont,
                     x_center: int, y_center: int, fill: tuple[int, int, int]) -> None:
    tmp = Image.new("RGBA", (800, 100), (255, 255, 255, 0))
    d = ImageDraw.Draw(tmp)
    w = _tw(d, text, font)
    d.text((10, 10), text, font=font, fill=fill + (255,))
    crop = tmp.crop((0, 0, w + 20, 60)).rotate(90, expand=True)
    img.paste(crop, (x_center - crop.width // 2, y_center - crop.height // 2), crop)


def _percentile(values: list[float], p: float) -> float:
    if not values:
        return 0.0
    s = sorted(values)
    k = (len(s) - 1) * (p / 100.0)
    f, c = math.floor(k), math.ceil(k)
    return s[int(k)] if f == c else s[f] + (s[c] - s[f]) * (k - f)


def _load_rows() -> list[dict[str, str]]:
    with CSV_PATH.open("r", encoding="utf-8-sig") as fh:
        return list(csv.DictReader(fh))


# ── Hình 1: Tỷ lệ phát hiện đúng theo nhóm kỹ thuật và từng tầng ──────────────
def fig1_detection_by_technique(rows: list[dict[str, str]], out_path: Path) -> None:
    W, H = 1600, 860
    img = Image.new("RGB", (W, H), WHITE)
    draw = ImageDraw.Draw(img)

    series = [
        ("Bộ luật SQL", NAVY, lambda r: r["probe_matched"] == "True"),
        ("Mô hình học máy (ML)", OCHRE, lambda r: r["ml_matched"] == "True"),
        ("Kết hợp Luật + ML", TEAL, lambda r: r["probe_matched"] == "True" or r["ml_matched"] == "True"),
        ("Tác tử AI (LLM + RAG)", STEEL, lambda r: r["agent_matched"] == "True"),
    ]
    groups = [
        ("T1046", "Quét dịch vụ mạng (n=5)", lambda r: r["expected_technique"] == "T1046"),
        ("T1110", "Dò / Rải mật khẩu (n=5)", lambda r: r["expected_technique"] == "T1110"),
        ("T1078", "Tài khoản hợp lệ (n=5)", lambda r: r["expected_technique"] == "T1078"),
        ("Tổng 15 kịch bản", "Tất cả 3 nhóm (n=15)", lambda r: r["expected_technique"] != "none"),
    ]

    # Compact centered top legend
    f_leg = _font(21)
    total_lw = sum(_tw(draw, lbl, f_leg) + 74 for lbl, _, _ in series) - 36
    lx = int((W - total_lw) / 2)
    ly = 36
    for lbl, col, _ in series:
        draw.rectangle([lx, ly + 4, lx + 24, ly + 24], fill=col)
        draw.text((lx + 34, ly + 1), lbl, font=f_leg, fill=INK)
        lx += _tw(draw, lbl, f_leg) + 74

    x0, y0, x1, y1 = 140, 110, W - 60, H - 125
    pw, ph = x1 - x0, y1 - y0

    # Grid & Y axis
    f_ax = _font(20)
    for pct in (0, 20, 40, 60, 80, 100):
        yy = int(y1 - (pct / 100.0) * ph)
        draw.line([(x0, yy), (x1, yy)], fill=AXIS if pct == 0 else GRID, width=2 if pct == 0 else 1)
        _right(draw, x0 - 16, yy - 12, f"{pct}%", f_ax, SUB)
    draw.line([(x0, y0), (x0, y1)], fill=AXIS, width=2)
    _rotated_y_label(img, "Tỷ lệ phát hiện đúng (%)", _font(22, bold=True), 44, (y0 + y1) // 2, INK)

    sc_rows = [r for r in rows if r["phase"] == "scenario"]
    gw = pw / len(groups)
    bw, bgap = 52, 10
    tot_bw = len(series) * bw + (len(series) - 1) * bgap

    f_val = _font(19, bold=True)
    f_g1 = _font(22, bold=True)
    f_g2 = _font(18)

    for gi, (g1, g2, gpred) in enumerate(groups):
        sub = [r for r in sc_rows if gpred(r)]
        n = len(sub) or 1
        xc = x0 + (gi + 0.5) * gw
        sx = xc - tot_bw / 2
        for si, (_, col, spred) in enumerate(series):
            pct = (sum(1 for r in sub if spred(r)) / n) * 100.0
            bx0 = int(sx + si * (bw + bgap))
            bh = int((pct / 100.0) * ph)
            by0 = y1 - bh
            if bh > 2:
                draw.rectangle([bx0, by0, bx0 + bw, y1], fill=col)
            else:
                draw.rectangle([bx0, y1 - 3, bx0 + bw, y1], fill=col)
            _centered(draw, bx0 + bw / 2, by0 - 28, f"{pct:.0f}%", f_val, INK if pct > 0 else SUB)

        _centered(draw, xc, y1 + 18, g1, f_g1, INK)
        _centered(draw, xc, y1 + 48, g2, f_g2, SUB)

    img.save(out_path, dpi=(300, 300))


# ── Hình 2: Hiệu quả bộ lọc chống báo giả (Guardrail) trên 15 lượt bình thường ─
def fig2_ml_guardrail_separation(rows: list[dict[str, str]], out_path: Path) -> None:
    W, H = 1500, 780
    img = Image.new("RGB", (W, H), WHITE)
    draw = ImageDraw.Draw(img)

    bl_rows = [r for r in rows if r["phase"] == "baseline"]
    techs = [
        ("T1046", "Ngưỡng 0,15 · Lọc ≥ 5 kết nối"),
        ("T1110", "Ngưỡng 0,80 · Lọc ≥ 3 lỗi đăng nhập"),
        ("T1078", "Ngưỡng 0,65 · Lọc ≥ 1 đăng nhập đạt"),
        ("Tổng 15 lượt bình thường", "Tất cả 3 mô hình ML"),
    ]

    # Legend
    f_leg = _font(21)
    leg = [
        ("Số cửa sổ vượt ngưỡng thô (chưa có bộ lọc)", OCHRE),
        ("Số cảnh báo giả sau bộ lọc (hệ thống AES)", TEAL),
    ]
    tot_lw = sum(_tw(draw, t, f_leg) + 74 for t, _ in leg) - 36
    lx, ly = int((W - tot_lw) / 2), 36
    for lbl, col in leg:
        draw.rectangle([lx, ly + 4, lx + 24, ly + 24], fill=col)
        draw.text((lx + 34, ly + 1), lbl, font=f_leg, fill=INK)
        lx += _tw(draw, lbl, f_leg) + 74

    x0, y0, x1, y1 = 140, 110, W - 60, H - 125
    pw, ph = x1 - x0, y1 - y0
    max_y = 12

    f_ax = _font(20)
    for v in (0, 2, 4, 6, 8, 10, 12):
        yy = int(y1 - (v / max_y) * ph)
        draw.line([(x0, yy), (x1, yy)], fill=AXIS if v == 0 else GRID, width=2 if v == 0 else 1)
        _right(draw, x0 - 16, yy - 12, str(v), f_ax, SUB)
    draw.line([(x0, y0), (x0, y1)], fill=AXIS, width=2)
    _rotated_y_label(img, "Số cửa sổ cảnh báo trên tập bình thường", _font(21, bold=True), 44, (y0 + y1) // 2, INK)

    gw = pw / len(techs)
    bw, bgap = 76, 18
    f_val = _font(21, bold=True)
    f_g1 = _font(21, bold=True)
    f_g2 = _font(17)

    for gi, (tid, desc) in enumerate(techs):
        if tid.startswith("Tổng"):
            sub = bl_rows
        else:
            sub = [r for r in bl_rows if tid.lower() in r["tenant"].lower()]
        raw_over = sum(int(r["ml_guardrail_blocked"] or 0) + int(r["ml_windows_triggered"] or 0) for r in sub)
        after_fp = sum(int(r["ml_windows_triggered"] or 0) for r in sub)

        xc = x0 + (gi + 0.5) * gw
        sx = xc - (2 * bw + bgap) / 2

        for si, (val, col) in enumerate([(raw_over, OCHRE), (after_fp, TEAL)]):
            bx0 = int(sx + si * (bw + bgap))
            bh = int((val / max_y) * ph)
            by0 = y1 - bh
            if bh > 2:
                draw.rectangle([bx0, by0, bx0 + bw, y1], fill=col)
            else:
                draw.rectangle([bx0, y1 - 4, bx0 + bw, y1], fill=col)
            _centered(draw, bx0 + bw / 2, by0 - 30, str(val), f_val, INK)

        _centered(draw, xc, y1 + 18, tid, f_g1, INK)
        _centered(draw, xc, y1 + 48, desc, f_g2, SUB)

    img.save(out_path, dpi=(300, 300))


# ── Hình 3: Phân rã độ trễ theo từng bước xử lý ───────────────────────────────
def fig3_e2e_latency_breakdown(rows: list[dict[str, str]], out_path: Path) -> None:
    W, H = 1600, 860
    img = Image.new("RGB", (W, H), WHITE)
    draw = ImageDraw.Draw(img)

    stages = [
        ("Thực thi SQL (ClickHouse)", "nl2sql_exec_ms"),
        ("Kiểm tra 3 bộ luật SQL", "probe_duration_ms"),
        ("Tác tử phân tích an ninh", "llm_security_ms"),
        ("Chấm điểm học máy (ML)", "ml_duration_ms"),
        ("Sinh câu lệnh SQL (NL2SQL)", "nl2sql_plan_ms"),
        ("Diễn giải kết quả tiếng Việt", "llm_narrate_ms"),
        ("Chờ thu thập & đồng bộ log", "ingest_wait_ms"),
        ("Tổng thời gian luồng AI", "llm_total_ms"),
    ]

    # Legend
    f_leg = _font(21)
    leg = [("Trung vị (p50)", NAVY), ("Phân vị 95% (p95)", LIGHT_STEEL)]
    tot_lw = sum(_tw(draw, t, f_leg) + 74 for t, _ in leg) - 36
    lx, ly = int((W - tot_lw) / 2), 34
    for lbl, col in leg:
        draw.rectangle([lx, ly + 4, lx + 26, ly + 24], fill=col, outline=NAVY if col == LIGHT_STEEL else None, width=1)
        draw.text((lx + 36, ly + 1), lbl, font=f_leg, fill=INK)
        lx += _tw(draw, lbl, f_leg) + 74

    x0, y0, x1, y1 = 385, 100, W - 135, H - 105
    pw, ph = x1 - x0, y1 - y0
    max_s = 40.0

    f_ax = _font(19)
    for s in (0, 5, 10, 15, 20, 25, 30, 35, 40):
        xx = int(x0 + (s / max_s) * pw)
        draw.line([(xx, y0), (xx, y1)], fill=AXIS if s == 0 else GRID, width=2 if s == 0 else 1)
        _centered(draw, xx, y1 + 14, f"{s}", f_ax, SUB)
    draw.line([(x0, y1), (x1, y1)], fill=AXIS, width=2)
    _centered(draw, (x0 + x1) / 2, y1 + 52, "Thời gian xử lý (giây)", _font(21, bold=True), INK)

    row_h = ph / len(stages)
    f_lbl = _font(20)
    f_v50 = _font(18, bold=True)
    f_v95 = _font(17)

    def _fmt(ms: float) -> str:
        return f"{ms:.0f} ms" if ms < 1000 else f"{ms / 1000:.2f} s"

    for i, (label, key) in enumerate(stages):
        vals = [float(r[key]) for r in rows if r.get(key) not in (None, "")]
        p50 = _percentile(vals, 50)
        p95 = _percentile(vals, 95)
        yc = y0 + (i + 0.5) * row_h

        _right(draw, x0 - 18, yc - 12, label, f_lbl, INK)

        w50 = max(4, int((min(p50 / 1000.0, max_s) / max_s) * pw))
        w95 = max(4, int((min(p95 / 1000.0, max_s) / max_s) * pw))

        draw.rectangle([x0, int(yc - 24), x0 + w50, int(yc - 2)], fill=NAVY)
        draw.rectangle([x0, int(yc + 2), x0 + w95, int(yc + 24)], fill=LIGHT_STEEL, outline=STEEL, width=1)

        draw.text((x0 + w50 + 10, int(yc - 23)), _fmt(p50), font=f_v50, fill=NAVY)
        draw.text((x0 + w95 + 10, int(yc + 3)), _fmt(p95), font=f_v95, fill=SUB)

    img.save(out_path, dpi=(300, 300))


# ── Hình 4: Độ tin cậy hệ thống (a) và Chi phí token trung bình (b) ───────────
def fig4_trust_grounding_and_tokens(rows: list[dict[str, str]], out_path: Path) -> None:
    W, H = 1680, 760
    img = Image.new("RGB", (W, H), WHITE)
    draw = ImageDraw.Draw(img)

    # ── Panel (a): Left — Reliability & Anti-hallucination ──
    ax0, ay0, ax1, ay1 = 60, 80, 960, H - 70
    _centered(draw, (ax0 + ax1) / 2, 28, "(a) Tỷ lệ kiểm soát an toàn và đối chiếu số liệu (%)", _font(22, bold=True), INK)

    n_llm = sum(1 for r in rows if r["llm_status"])
    valid_sql = sum(1 for r in rows if r["nl2sql_valid"] == "True")
    ev_tot = sum(int(r["evidence_total"] or 0) for r in rows if r["evidence_total"])
    ev_unv = sum(int(r["evidence_unverified"] or 0) for r in rows if r["evidence_total"])
    ev_ok = ev_tot - ev_unv
    narr_clean = sum(1 for r in rows if r["narrator_unverified_count"] == "0")
    bl_clean = sum(1 for r in rows if r["phase"] == "baseline" and r["e2e_verdict"] == "PASS_BENIGN")

    items_a = [
        ("Chặn truy vấn vượt rào (32/32)", 100.0, NAVY),
        ("Không báo giả trên nền bình thường (15/15)", (bl_clean / 15) * 100.0, NAVY),
        ("Sinh SQL hợp lệ qua 4 lớp lọc (30/30)", (valid_sql / n_llm) * 100.0, TEAL),
        ("Đối chiếu đúng bằng chứng an ninh (53/61)", (ev_ok / ev_tot) * 100.0, STEEL),
        ("Diễn giải không có số ngoài bảng (24/30)", (narr_clean / n_llm) * 100.0, OCHRE),
    ]

    bx0, bx1 = ax0 + 20, ax1 - 105
    bspan = bx1 - bx0
    step = 114
    yc = ay0 + 18
    for lbl, pct, col in items_a:
        draw.text((bx0, yc), lbl, font=_font(20), fill=INK)
        draw.rectangle([bx0, yc + 34, bx1, yc + 68], fill=(241, 245, 249), outline=GRID, width=1)
        draw.rectangle([bx0, yc + 34, bx0 + int((pct / 100.0) * bspan), yc + 68], fill=col)
        draw.text((bx1 + 14, yc + 38), f"{pct:.1f}%", font=_font(20, bold=True), fill=INK)
        yc += step

    # Vertical divider
    draw.line([(1005, 35), (1005, H - 45)], fill=GRID, width=2)

    # ── Panel (b): Right — Average Token Usage ──
    px0, py0, px1, py1 = 1135, 130, W - 55, H - 120
    _centered(draw, (1010 + W - 40) / 2, 28, "(b) Số token trung bình mỗi lượt chạy", _font(22, bold=True), INK)

    # Legend
    f_leg = _font(18)
    draw.rectangle([1145, 76, 1167, 94], fill=NAVY)
    draw.text((1175, 73), "Đầu vào (Prompt)", font=f_leg, fill=INK)
    draw.rectangle([1375, 76, 1397, 94], fill=LIGHT_STEEL, outline=NAVY, width=1)
    draw.text((1405, 73), "Đầu ra (Output)", font=f_leg, fill=INK)

    bl_rows = [r for r in rows if r["phase"] == "baseline"]
    sc_rows = [r for r in rows if r["phase"] == "scenario"]
    ag_rows = [r for r in sc_rows if r["agent_matched"] == "True"]

    def _avg(sub: list[dict[str, str]]) -> tuple[float, float]:
        n = len(sub) or 1
        return (
            sum(int(r["llm_prompt_tokens"] or 0) for r in sub) / n,
            sum(int(r["llm_completion_tokens"] or 0) for r in sub) / n,
        )

    bars = [
        ("Bình thường", "(n=15)", *_avg(bl_rows)),
        ("Tấn công", "(n=15)", *_avg(sc_rows)),
        ("Có phân tích", "chuyên sâu (n=7)", *_avg(ag_rows)),
    ]

    pw, ph = px1 - px0, py1 - py0
    max_t = 70000.0
    for t in (0, 20000, 40000, 60000):
        yy = int(py1 - (t / max_t) * ph)
        draw.line([(px0, yy), (px1, yy)], fill=AXIS if t == 0 else GRID, width=2 if t == 0 else 1)
        _right(draw, px0 - 12, yy - 10, f"{t // 1000}k", _font(19), SUB)
    draw.line([(px0, py0), (px0, py1)], fill=AXIS, width=2)
    _rotated_y_label(img, "Số token (nghìn)", _font(20, bold=True), 1052, (py0 + py1) // 2, INK)

    cw = pw / len(bars)
    bw = 94
    for i, (l1, l2, p_val, c_val) in enumerate(bars):
        xc = px0 + (i + 0.5) * cw
        hp = int((p_val / max_t) * ph)
        hc = int((c_val / max_t) * ph)
        draw.rectangle([int(xc - bw / 2), py1 - hp, int(xc + bw / 2), py1], fill=NAVY)
        draw.rectangle([int(xc - bw / 2), py1 - hp - hc, int(xc + bw / 2), py1 - hp], fill=LIGHT_STEEL, outline=NAVY, width=1)
        _centered(draw, xc, py1 - hp - hc - 30, f"{(p_val + c_val) / 1000:.1f}k", _font(20, bold=True), INK)
        _centered(draw, xc, py1 + 14, l1, _font(19, bold=True), INK)
        _centered(draw, xc, py1 + 40, l2, _font(17), SUB)

    img.save(out_path, dpi=(300, 300))


# ── Hình 5: Ma trận nhầm lẫn 4×4 (chuẩn học thuật, thang xanh đơn sắc) ─────────
def fig5_confusion_matrices(rows: list[dict[str, str]], out_path: Path) -> None:
    W, H = 1800, 680
    img = Image.new("RGB", (W, H), WHITE)
    draw = ImageDraw.Draw(img)

    labels = ["T1046", "T1110", "T1078", "Bình thường"]
    raw_keys = ["T1046", "T1110", "T1078", "none"]

    def _norm(val: str) -> str:
        if not val or val == "none":
            return "none"
        return val.split(",")[0].split(".")[0].upper()

    panels = [
        ("(a) Bộ luật SQL", lambda r: _norm(r.get("probe_techniques") or "")),
        ("(b) Mô hình học máy (ML + bộ lọc)", lambda r: (r["ml_technique"] if r.get("ml_triggered") == "True" else "none")),
        ("(c) Tác tử phân tích an ninh (AI)", lambda r: _norm(r.get("agent_technique") or "")),
    ]

    gap = 48
    left_m, right_m = 48, 48
    pw = (W - left_m - right_m - 2 * gap) // 3
    top_y = 32

    f_pt = _font(22, bold=True)
    f_hdr = _font(18, bold=True)
    f_ax = _font(17)
    f_cell = _font(25, bold=True)

    for idx, (ptitle, pred_fn) in enumerate(panels):
        px0 = left_m + idx * (pw + gap)
        px1 = px0 + pw

        gx0 = px0 + 132
        gy0 = top_y + 106
        cell_w = (px1 - 12 - gx0) // 4
        cell_h = 112

        _centered(draw, gx0 + 2 * cell_w, top_y, ptitle, f_pt, INK)

        mat = {a: {p: 0 for p in raw_keys} for a in raw_keys}
        for r in rows:
            a = r["expected_technique"]
            p = pred_fn(r)
            if p not in raw_keys:
                p = "none"
            if a in mat:
                mat[a][p] += 1

        _centered(draw, gx0 + 2 * cell_w, gy0 - 54, "Dự đoán của hệ thống", f_ax, SUB)
        for ci, plbl in enumerate(["T1046", "T1110", "T1078", "B.thường"]):
            _centered(draw, gx0 + ci * cell_w + cell_w / 2, gy0 - 28, plbl, f_hdr, INK)

        _rotated_y_label(img, "Nhãn thực tế", f_ax, px0 + 16, gy0 + 2 * cell_h, SUB)

        for ri, ak in enumerate(raw_keys):
            ry = gy0 + ri * cell_h
            _right(draw, gx0 - 12, ry + cell_h / 2 - 11, labels[ri], f_hdr, INK)
            for ci, pk in enumerate(raw_keys):
                val = mat[ak][pk]
                cx0 = gx0 + ci * cell_w
                cy0 = ry
                cx1 = cx0 + cell_w
                cy1 = cy0 + cell_h

                is_esc = (ak == "T1110" and pk == "T1078" and val > 0)
                if val == 0:
                    fill = WHITE
                    tcol = (180, 190, 205)
                else:
                    # Sequential academic blue colormap (clean & print-safe)
                    ratio = min(1.0, 0.16 + 0.84 * (val / 15.0))
                    fill = (
                        int(241 - ratio * (241 - 30)),
                        int(245 - ratio * (245 - 58)),
                        int(255 - ratio * (255 - 138)),
                    )
                    tcol = WHITE if ratio > 0.52 else INK

                draw.rectangle([cx0, cy0, cx1, cy1], fill=fill, outline=AXIS, width=1)
                txt = f"{val}*" if is_esc else str(val)
                _centered(draw, (cx0 + cx1) / 2, (cy0 + cy1) / 2 - 14, txt, f_cell, tcol)

        # Outer border around matrix
        draw.rectangle([gx0, gy0, gx0 + 4 * cell_w, gy0 + 4 * cell_h], outline=INK, width=2)

    img.save(out_path, dpi=(300, 300))


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    rows = _load_rows()
    figs = [
        (OUT_DIR / "fig1_detection_by_technique.png", fig1_detection_by_technique),
        (OUT_DIR / "fig2_ml_guardrail_separation.png", fig2_ml_guardrail_separation),
        (OUT_DIR / "fig3_e2e_latency_breakdown.png", fig3_e2e_latency_breakdown),
        (OUT_DIR / "fig4_trust_grounding_and_tokens.png", fig4_trust_grounding_and_tokens),
        (OUT_DIR / "fig5_confusion_matrices.png", fig5_confusion_matrices),
    ]
    for path, fn in figs:
        fn(rows, path)
        print(f"Generated: {path}")


if __name__ == "__main__":
    main()
