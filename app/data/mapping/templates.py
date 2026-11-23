"""Thư viện mẫu dựng sẵn + nhận ra file tải lên khớp mẫu nào.

Hai thư mục:
  mappings/sources/    quy tắc ĐANG CHẠY trên dữ liệu demo (sshd, apache, ...)
  mappings/templates/  mẫu cho thiết bị phổ biến (FortiGate, Cisco ASA, Sysmon,
                       CloudTrail) — kiểm trên log thật của elastic/integrations

So khớp là TẤT ĐỊNH và không gọi AI: chạy chính bộ máy nạp trên vài trăm dòng
mẫu với từng mẫu, chấm điểm theo tỉ lệ bóc tách và độ lấp cột. Người dùng tải
log FortiGate lên thì thấy ngay "khớp mẫu FortiGate 98%" thay vì ánh xạ tay
30 trường.
"""

from __future__ import annotations

from app.data.mapping.engine import split_lines  # noqa: E402
import logging
import pathlib
from functools import lru_cache

log = logging.getLogger("aes.ingest.templates")

REPO = pathlib.Path(__file__).resolve().parents[3]
DIRS = (REPO / "mappings" / "sources", REPO / "mappings" / "templates")

# Ngưỡng nhận là "khớp": dưới mức này thì gợi ý gây nhiễu hơn là giúp.
MIN_PARSE_RATE = 0.8
MIN_SCORE = 0.5


def template_files() -> list[pathlib.Path]:
    out: list[pathlib.Path] = []
    for d in DIRS:
        if d.is_dir():
            out += sorted(d.glob("*.yaml"))
    return out


@lru_cache(maxsize=1)
def _load_all() -> tuple:
    from app.data.mapping import spec

    rules = []
    for f in template_files():
        try:
            rules.append((f.stem, spec.load(f), f))
        except Exception as e:  # noqa: BLE001 — một mẫu hỏng không được chặn cả tính năng
            log.warning("templates.load_failed file=%s error=%s", f.name, e)
    return tuple(rules)


def _fill(rule, rows: list[dict]) -> float:
    """Độ lấp trung bình của các cột lấy TỪ DỮ LIỆU (bỏ `const`).

    Cột hằng luôn đầy nên không nói gì về việc mẫu có hợp file hay không.
    """
    cols = [c for c, s in rule.map.items() if s.const is None]
    if not rows or not cols:
        return 0.0
    tot = 0.0
    for c in cols:
        tot += sum(1 for r in rows if r.get(c) not in (None, "")) / len(rows)
    return tot / len(cols)


def match(sample_text: str, max_lines: int = 300, top: int = 2) -> list[dict]:
    """Chấm điểm mọi mẫu trên file mẫu. Trả các mẫu đạt ngưỡng, tốt nhất trước.

    điểm = tỉ lệ bóc tách × (0.5 + 0.5 × độ lấp cột)
    """
    from app.data import pipeline

    all_lines = [x for x in split_lines(sample_text) if x.strip()]
    lines = all_lines[:max_lines]
    if not lines:
        return []
    found = []
    for key, rule, path in _load_all():
        # JSON/XML in thụt lề: cắt theo dòng là cắt giữa object -> hỏng cả
        # file. Mẫu dạng bản ghi đọc nguyên văn bản (đã bị giới hạn kích
        # thước ở bước tải lên).
        data = all_lines if rule.parse.format in ("jsonl", "xml") else lines
        try:
            rows, _, st = pipeline.map_rows(rule, data, "_match")
        except Exception:  # noqa: BLE001 — sai định dạng (JSON vs text) là "không khớp"
            continue
        if st.total == 0 or st.parse_rate < MIN_PARSE_RATE:
            continue
        fill = _fill(rule, rows)
        score = st.parse_rate * (0.5 + 0.5 * fill)
        if score < MIN_SCORE:
            continue
        found.append({"key": key, "name": rule.display_name or key,
                      "parse_rate": round(st.parse_rate, 4),
                      "fill_rate": round(fill, 4), "score": round(score, 4),
                      "yaml": path.read_text(encoding="utf-8")})
    found.sort(key=lambda x: -x["score"])
    # Gợi ý phụ chỉ khi điểm GẦN mẫu tốt nhất (Sysmon / Windows Security cùng là
    # log Windows). Chênh xa thì chỉ làm người dùng phân vân — Suricata 0,92 mà
    # kèm "Kubernetes 0,62" là nhiễu.
    if found:
        found = [m for m in found if m["score"] >= found[0]["score"] - 0.2]
    log.info("templates.match lines=%d matches=%s", len(lines),
             [(m["key"], m["score"]) for m in found[:top]])
    return found[:top]
