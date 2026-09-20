"""Kiểm chất lượng dữ liệu sau khi ánh xạ, trước khi nạp.

Các phép kiểm khai báo trong mục `quality` của file YAML, nên thêm phép kiểm
cho một nguồn không cần sửa Python.

Nguyên tắc: **hỏng ở mức `error` thì DỪNG, không nạp.** Nạp dữ liệu sai vào rồi
mới phát hiện thì phải xoá phân vùng và làm lại — mà lúc đó bảng đếm sẵn đã
cộng nhầm rồi.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from app.data.mapping.spec import MappingRule, QualityCheck


@dataclass
class CheckResult:
    check: str
    column: str
    severity: str
    passed: bool
    observed: float | None
    threshold: float | None
    detail: str = ""

    @property
    def is_blocking(self) -> bool:
        return not self.passed and self.severity == "error"


def _fill_rate(rows: list[dict], column: str) -> float:
    if not rows:
        return 0.0
    filled = sum(1 for r in rows if r.get(column) not in (None, "", {}))
    return filled / len(rows)


def run_checks(
    rule: MappingRule,
    rows: list[dict[str, Any]],
    parse_rate: float,
) -> list[CheckResult]:
    out: list[CheckResult] = []

    for c in rule.quality:
        out.append(_run_one(c, rows, parse_rate))

    # Hai phép kiểm LUÔN chạy, bất kể file YAML khai báo gì.
    # event_id trùng nghĩa là băm sai (thiếu trường phân biệt) — sẽ làm hỏng
    # khử trùng lặp và mọi phép ghép theo event_id.
    ids = [r.get("event_id") for r in rows]
    dupes = len(ids) - len(set(ids))
    out.append(CheckResult(
        "event_id_unique", "event_id", "error", dupes == 0,
        float(dupes), 0.0,
        "" if dupes == 0 else f"{dupes} mã trùng — kiểm lại event_id.fields"))

    missing_ts = sum(1 for r in rows if r.get("timestamp") is None)
    out.append(CheckResult(
        "timestamp_not_null", "timestamp", "error", missing_ts == 0,
        float(missing_ts), 0.0,
        "" if missing_ts == 0 else f"{missing_ts} bản ghi không có thời gian"))

    return out


def _run_one(c: QualityCheck, rows: list[dict], parse_rate: float) -> CheckResult:
    if c.check == "parse_rate":
        t = c.threshold or 0.0
        return CheckResult(c.check, "", c.severity, parse_rate >= t,
                           parse_rate, t)

    if c.check == "not_null":
        n = sum(1 for r in rows if r.get(c.column) is None)
        rate = 1.0 - (n / len(rows) if rows else 0)
        t = c.threshold or 1.0
        return CheckResult(c.check, c.column or "", c.severity, rate >= t, rate, t)

    if c.check == "fill_rate":
        rate = _fill_rate(rows, c.column or "")
        t = c.threshold or 0.0
        return CheckResult(c.check, c.column or "", c.severity, rate >= t, rate, t)

    if c.check == "enum_closed":
        allowed = set(c.values or [])
        seen = {r.get(c.column) for r in rows}
        seen = {"" if v is None else v for v in seen}
        bad = sorted(seen - allowed)
        return CheckResult(c.check, c.column or "", c.severity, not bad,
                           float(len(bad)), 0.0,
                           "" if not bad else f"giá trị lạ: {bad[:5]}")

    if c.check == "unique":
        vals = [r.get(c.column) for r in rows]
        dupes = len(vals) - len(set(vals))
        return CheckResult(c.check, c.column or "", c.severity, dupes == 0,
                           float(dupes), 0.0)

    return CheckResult(c.check, c.column or "", "warn", False, None, None,
                       f"phép kiểm không hỗ trợ: {c.check}")


def render_dicts(results: list[dict]) -> str:
    """Như `render()` nhưng nhận dạng dict mà `IngestResult.quality` mang theo.

    Có hai dạng vì kết quả phải đi qua JSON để tới giao diện web, còn dòng lệnh
    thì in thẳng. Gom về một hàm in duy nhất để hai đường không hiện khác nhau.
    """
    return render([CheckResult(**r) for r in results])


def render(results: list[CheckResult]) -> str:
    lines = []
    for r in results:
        mark = "[v]" if r.passed else ("[X]" if r.severity == "error" else "[!]")
        obs = f"{r.observed:.3f}" if isinstance(r.observed, float) else "-"
        thr = f"{r.threshold:.3f}" if isinstance(r.threshold, float) else "-"
        label = f"{r.check}({r.column})" if r.column else r.check
        line = f"   {mark} {label:36} {obs:>8} / {thr:<8}"
        if r.detail:
            line += f"  {r.detail}"
        lines.append(line)
    return "\n".join(lines)
