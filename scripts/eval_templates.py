"""Chạy mỗi mẫu dựng sẵn trên log THẬT và in độ phủ từng cột.

    bash scripts/fetch_vendor_samples.sh
    uv run python scripts/eval_templates.py            # cả bốn
    uv run python scripts/eval_templates.py fortigate  # một mẫu

Đây là con số đưa vào báo cáo: "mẫu X bóc được Y% log thật, lấp Z cột".
"""

from __future__ import annotations

import collections
import logging
import pathlib
import sys

REPO = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))
logging.disable(logging.INFO)

from app.data import pipeline, quality  # noqa: E402
from app.data.mapping import spec, templates  # noqa: E402

SAMPLES = {
    "fortigate": "fortigate.log",
    "cisco_asa": "cisco_asa.log",
    "sysmon": "sysmon.json",
    "aws_cloudtrail": "aws_cloudtrail.jsonl",
    "windows_security": "windows_security.json",
    "suricata_eve": "suricata_eve.jsonl",
    "zeek_json": "zeek.jsonl",
    "paloalto": "paloalto.log",
}
VENDOR = REPO / "datasets" / "raw" / "_vendor"


def evaluate(key: str, path: pathlib.Path) -> None:
    rule = spec.load(REPO / "mappings" / "templates" / f"{key}.yaml")
    text = path.read_text(encoding="utf-8")
    rows, unparsed, st = pipeline.map_rows(rule, text.splitlines(), "eval")
    print(f"\n══ {key}  ({path.name})")
    print(f"   bản ghi {st.total} · nạp được {len(rows)} · loại {len(unparsed)} "
          f"· bóc tách {st.parse_rate:.1%} · thiếu giờ {st.no_timestamp}")
    if st.cast_failures:
        print("   ép kiểu hỏng:", {k: (v, st.cast_samples.get(k)) for k, v in st.cast_failures.items()})
    if st.ipv6:
        print("   chỉ có IPv6 (nằm ở *_address):", st.ipv6)
    for n, line in unparsed[:5]:
        print(f"   ✗ dòng {n}: {line[:140]}")
    for col in rule.map:
        vals = [r.get(col) for r in rows if r.get(col) not in (None, "")]
        top = collections.Counter(str(v)[:32] for v in vals).most_common(3)
        print(f"   {col:24} {len(vals) / max(len(rows), 1):5.0%}  {top}")
    res = quality.run_checks(rule, rows, st.parse_rate)
    bad = [f"{c.check}({c.column})" for c in res if not c.passed and c.severity == "error"]
    warn = [f"{c.check}({c.column})" for c in res if not c.passed and c.severity != "error"]
    print("   kiểm chất lượng:", "đạt" if not bad else f"KHÔNG ĐẠT {bad}",
          f"· cảnh báo {warn}" if warn else "")
    # Dùng đúng đoạn mẫu mà /api/ingest/analyze dùng (tách theo bản ghi).
    from app.api.routes_ingest import _doc_sample
    m = templates.match(_doc_sample(text))
    print("   nhận diện mẫu:", [(x["key"], x["score"]) for x in m] or "không khớp")


def evaluate_evtx(path: pathlib.Path) -> None:
    """File .evtx: chạy đúng đường tải lên -> nhận diện mẫu -> nạp thử."""
    from app.api.routes_ingest import _doc_sample
    from app.data import upload

    dec = upload.read_upload(path.read_bytes())
    m = templates.match(_doc_sample(dec.text))
    print(f"\n══ evtx  {path.name}  · {'; '.join(dec.notes)}")
    if not m:
        print("   nhận diện mẫu: không khớp")
        return
    rule = spec.load(REPO / "mappings" / "templates" / f"{m[0]['key']}.yaml")
    rows, _, st = pipeline.map_rows(rule, dec.text.splitlines(), "eval")
    codes = collections.Counter((r["event_code"], r["event_action"]) for r in rows)
    print(f"   mẫu {m[0]['key']} ({m[0]['score']}) · nạp {len(rows)}/{st.total} "
          f"· bóc {st.parse_rate:.0%} · {codes.most_common(4)}")


def main() -> int:
    want = sys.argv[1:] or list(SAMPLES) + ["evtx"]
    if not VENDOR.is_dir():
        print("Chưa có log mẫu. Chạy: bash scripts/fetch_vendor_samples.sh")
        return 1
    for key in want:
        if key == "evtx":
            for p in sorted((VENDOR / "evtx").glob("*.evtx")):
                evaluate_evtx(p)
            continue
        p = VENDOR / SAMPLES[key]
        if p.exists():
            evaluate(key, p)
        else:
            print(f"\n══ {key}: thiếu {p}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
