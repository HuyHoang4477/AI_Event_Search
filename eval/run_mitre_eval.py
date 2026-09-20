"""Chấm 40 tình huống MITRE: ma trận nhầm lẫn, precision/recall/F1.

    uv run python eval/run_mitre_eval.py --probes-only   # MỐC SO SÁNH, không cần LLM
    uv run python eval/run_mitre_eval.py                 # ngưỡng + AI

## Hai chế độ, và vì sao phải chạy cả hai

`--probes-only`  chỉ dùng ngưỡng trong `signatures.yaml`, KHÔNG gọi AI. Đây là
                 **mốc so sánh**. Nếu ngưỡng không có AI đã đạt kết quả tương
                 đương thì phải nói thẳng ra.

mặc định         ngưỡng + Security Agent. Chấm kết luận cuối cùng của tác tử.

Kết quả nhiều khả năng là: **ngưỡng cho bạn phần PHÁT HIỆN, AI thêm phần GÁN
ĐÚNG MÃ, phân biệt nhánh con, dựng chuỗi, và khuyến nghị có căn cứ.** Một kết
quả có sắc thái, đọc hay hơn nhiều một chiến thắng tuyệt đối — và trung thực
hơn.

## Quy tắc quy kết khi chỉ dùng ngưỡng

Nhiều phép kiểm tra cùng kích hoạt trên một cửa sổ (dò mật khẩu rồi thành công
thì cả T1110 lẫn T1078 đều kêu). Quy tắc: **lấy kỹ thuật NẶNG NHẤT**, vì đó là
thứ chuyên viên cần thấy trước:

    T1078 (chiếm được tài khoản)  >  T1110 (đang dò)  >  T1046 (đang dò xét)
"""


from __future__ import annotations

# Windows dung cp1252 cho stdout khi ghi ra file, nen moi ky tu tieng Viet deu
# lam script chet voi UnicodeEncodeError — va no CHI chet luc chuyen huong ra
# file, khong chet khi in ra man hinh. Nghia la script chay tot luc thu, hong
# dung luc sinh bao cao.
#
# Tu dat UTF-8 o day thay vi bat nguoi dung nho dat PYTHONIOENCODING.
#
# Khoi nay phai nam SAU `from __future__ import annotations` — cau lenh do bat
# buoc la cau lenh dau tien cua file.
import sys as _sys

for _s in (_sys.stdout, _sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8")
    except (AttributeError, ValueError):
        pass


import argparse
import datetime as dt
import json
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

from app.config import Settings          # noqa: E402
from eval import provenance

EVAL = pathlib.Path(__file__).resolve().parent
CFG = Settings()

LABELS = ["T1046", "T1110", "T1078", "none"]
# Nặng hơn thì đứng sau — quy kết lấy phần tử có thứ hạng cao nhất.
SEVERITY = {"none": 0, "T1046": 1, "T1110": 2, "T1078": 3}


def norm(tid: str | None) -> str:
    """Gộp nhánh con về kỹ thuật cha: T1110.003 -> T1110."""
    if not tid or tid == "none":
        return "none"
    base = tid.split(".")[0]
    return base if base in LABELS else "none"


def predict_probes_only(tenant: str, t0, t1, port: int) -> tuple[str, dict]:
    from app.detect.probes import run_all
    probes = run_all(tenant, t0, t1, port=port)
    fired = [p.technique_id for p in probes if p.triggered]
    if not fired:
        return "none", {"fired": []}
    best = max(fired, key=lambda x: SEVERITY.get(norm(x), 0))
    return norm(best), {"fired": fired}


def predict_with_agent(provider, tenant: str, t0, t1, port: int
                       ) -> tuple[str, dict]:
    from app.agents.security_agent import analyse
    r = analyse(provider, tenant=tenant, t0=t0, t1=t1, cfg=CFG, ch_port=port)
    if r.status == "none":
        return "none", {"status": "none", "fired": []}
    if r.status != "ok" or r.assessment is None:
        return "none", {"status": r.status, "error": r.error[:120]}
    a = r.assessment
    return norm(a.technique_id), {
        "status": "ok", "raw_technique": a.technique_id,
        "confidence": a.confidence, "severity": a.severity,
        "chain_len": len(a.attack_chain),
        "evidence_rate": (round(r.evidence_report.rate, 3)
                          if r.evidence_report else None),
        "tools": [c.tool_name for c in r.tool_calls],
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--probes-only", action="store_true",
                    help="chỉ dùng ngưỡng, không gọi AI (mốc so sánh)")
    ap.add_argument("--limit", type=int)
    ap.add_argument("--port", type=int, default=CFG.clickhouse_port)
    args = ap.parse_args()

    rows = [json.loads(ln) for ln in
            (EVAL / "gold" / "mitre_scenarios.jsonl").read_text(
                encoding="utf-8").splitlines() if ln.strip()]
    if args.limit:
        rows = rows[:args.limit]

    provider = None
    if not args.probes_only:
        from app.llm.registry import build_provider
        provider = build_provider()

    mode = "CHỈ NGƯỠNG (mốc so sánh)" if args.probes_only else "NGƯỠNG + AI"
    print(f"\n CHẤM ÁNH XẠ MITRE — {mode} — {len(rows)} tình huống\n"
          + "=" * 78)

    results = []
    for sc in rows:
        t0 = dt.datetime.fromisoformat(sc["t0"])
        t1 = dt.datetime.fromisoformat(sc["t1"])
        try:
            if args.probes_only:
                pred, info = predict_probes_only(sc["tenant"], t0, t1, args.port)
            else:
                pred, info = predict_with_agent(provider, sc["tenant"], t0, t1,
                                                args.port)
        except Exception as e:  # noqa: BLE001
            pred, info = "none", {"error": f"{type(e).__name__}: {str(e)[:110]}"}

        ok = pred == sc["truth"]
        results.append({**sc, "pred": pred, "ok": ok, "info": info})
        mark = "[v]" if ok else "[X]"
        extra = ""
        if not args.probes_only and info.get("raw_technique"):
            extra = f"  ({info['raw_technique']}, tin cậy {info.get('confidence')})"
        print(f"  {mark} {sc['id']} {sc['truth']:6} -> {pred:6} "
              f"{sc['note'][:38]:40}{extra}")

    # ── Ma trận nhầm lẫn ────────────────────────────────────────────
    print("\n" + "=" * 78)
    print(" MA TRẬN NHẦM LẪN  (hàng = đáp án, cột = kết luận)\n")
    print("            " + "".join(f"{p:>8}" for p in LABELS))
    mat = {a: {p: 0 for p in LABELS} for a in LABELS}
    for r in results:
        mat[r["truth"]][r["pred"]] += 1
    for a in LABELS:
        print(f"   {a:8}" + "".join(f"{mat[a][p]:>8}" for p in LABELS))

    print("\n ĐỘ CHÍNH XÁC TỪNG KỸ THUẬT\n")
    print(f"   {'kỹ thuật':10}{'precision':>11}{'recall':>9}{'F1':>8}{'số ca':>8}")
    macro = []
    for lab in LABELS:
        tp = mat[lab][lab]
        fp = sum(mat[a][lab] for a in LABELS if a != lab)
        fn = sum(mat[lab][p] for p in LABELS if p != lab)
        prec = tp / (tp + fp) if tp + fp else 0.0
        rec = tp / (tp + fn) if tp + fn else 0.0
        f1 = 2 * prec * rec / (prec + rec) if prec + rec else 0.0
        n = sum(mat[lab].values())
        if n:
            macro.append(f1)
        print(f"   {lab:10}{prec:>10.1%}{rec:>9.1%}{f1:>8.2f}{n:>8}")

    acc = sum(1 for r in results if r["ok"]) / len(results)
    print(f"\n   Đúng toàn bộ   {acc:.1%}   "
          f"F1 trung bình {sum(macro) / len(macro):.2f}")

    # ── Con số SOC quan tâm nhất ────────────────────────────────────
    benign = [r for r in results if r["truth"] == "none"]
    false_alarm = [r for r in benign if r["pred"] != "none"]
    print(f"\n TỈ LỆ BÁO ĐỘNG GIẢ: {len(false_alarm)}/{len(benign)} "
          f"({len(false_alarm) / len(benign):.1%} tình huống lành tính bị kêu)")
    print(" Đây là con số một SOC thật quan tâm nhất — mỗi báo động giả tốn "
          "của\n chuyên viên một giờ.")
    for r in false_alarm[:5]:
        print(f"   [X] {r['id']} ({r['note'][:40]}) -> {r['pred']}")

    missed = [r for r in results if r["truth"] != "none" and r["pred"] == "none"]
    if missed:
        print(f"\n BỎ SÓT: {len(missed)} tình huống tấn công bị bỏ qua")
        for r in missed[:5]:
            print(f"   [X] {r['id']} {r['truth']} ({r['note'][:40]})")

    tag = "probes" if args.probes_only else "agent"
    out = EVAL / "results" / f"mitre_{tag}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    # Chế độ `--probes-only` là mốc so sánh CHỈ NGƯỠNG, không gọi mô hình.
    provenance.ghi(
        out,
        {"mode": mode, "accuracy": acc, "confusion": mat,
         "false_alarm_rate": len(false_alarm) / len(benign) if benign else None,
         "results": results},
        dung_llm=not args.probes_only)
    print(f"\n [v] đã ghi {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
