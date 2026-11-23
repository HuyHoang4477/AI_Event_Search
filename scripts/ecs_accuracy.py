"""Đo độ đúng ECS của từng mẫu so với đầu ra của Elastic (B9, M1–M4).

    bash scripts/fetch_vendor_samples.sh      # tải cả cặp log + *-expected.json
    uv run python scripts/ecs_accuracy.py               # cả tám mẫu
    uv run python scripts/ecs_accuracy.py fortigate -v  # một mẫu, kèm từng trường
"""

from __future__ import annotations

import logging
import pathlib
import sys

REPO = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))
logging.disable(logging.WARNING)

from app.data import coverage  # noqa: E402
from app.data.mapping import spec  # noqa: E402

EVAL = REPO / "datasets" / "raw" / "_vendor" / "ecs_eval"


def run(template: str) -> coverage.Report:
    rule = spec.load(REPO / "mappings" / "templates" / f"{template}.yaml")
    rep = coverage.Report(template)
    for inp in sorted((EVAL / template).iterdir()):
        if inp.name.endswith("-expected.json"):
            continue
        exp_path = inp.with_name(inp.name + "-expected.json")
        if not exp_path.exists():
            continue
        text = inp.read_text(encoding="utf-8")
        kind = "events" if text.lstrip().startswith("{\n") or '"events"' in text[:200] else "lines"
        recs = coverage.split_records(text, kind)
        exp = coverage.load_expected(exp_path.read_text(encoding="utf-8"))
        pairs = coverage.align(recs, exp)
        if not pairs:
            rep.skipped_files.append(f"{inp.name} ({len(recs)} vs {len(exp)})")
            continue
        coverage.compare_pair(rule, [r for r, _ in pairs], [e for _, e in pairs], rep)
    return rep


def main() -> int:
    args = [a for a in sys.argv[1:] if not a.startswith("-")]
    verbose = "-v" in sys.argv or bool(args)
    if not EVAL.is_dir():
        print("Chưa có dữ liệu. Chạy: bash scripts/fetch_vendor_samples.sh")
        return 1
    names = args or sorted(p.name for p in EVAL.iterdir() if p.is_dir())
    reports = [run(n) for n in names]
    for r in reports:
        text = coverage.format_report(r)
        print(text if verbose else text.splitlines()[0])
    print("\n" + coverage.summary(reports))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
