"""Chấm 60 câu hỏi chuẩn: câu hỏi tiếng Việt -> phiếu -> SQL -> kết quả.

    uv run python eval/run_nl2sql_eval.py --self-test     # kiểm thước đo, không cần LLM
    uv run python eval/run_nl2sql_eval.py                 # chấm thật
    uv run python eval/run_nl2sql_eval.py --limit 10      # chạy thử 10 câu
    uv run python eval/run_nl2sql_eval.py --no-rag        # tắt kho ví dụ mẫu

## Chỉ số chính là "RA ĐÚNG KẾT QUẢ", không phải "SQL giống hệt"

`count(*)` và `count()` khác chữ nhưng giống nghĩa. `sum(failures)` và
`SUM(failures)` cũng vậy. Chấm theo chuỗi SQL là chấm sai thứ cần chấm.

Nên cách chấm là: chạy CẢ HAI câu (phiếu của tác tử và phiếu đáp án) trên
ClickHouse rồi so **tập kết quả**. Trùng nhau thì đúng, bất kể viết thế nào.

## Vì sao phải tách hai con số

25 câu đã nằm trong kho ví dụ mẫu, 35 câu thì không. Trộn chung để báo một con
số duy nhất là tự khen mình. Chênh lệch giữa hai con số chính là **mức độ RAG
giúp được** — đó mới là kết quả nghiên cứu.

## Chế độ --self-test

Đưa chính phiếu đáp án vào làm "phiếu tác tử dự đoán". Thước đo phải cho 100%.
Nếu không, thước đo sai — và một thước đo sai thì mọi con số báo cáo đều vô
giá trị. Chạy được mà không cần LLM, nên đặt luôn vào CI.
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
import time

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

from eval import provenance                       # noqa: E402
from app.config import Settings                    # noqa: E402
from app.query.catalog import get_catalog          # noqa: E402
from app.query.compiler import compile_ir          # noqa: E402
from app.query.ir import QueryIR                   # noqa: E402

EVAL = pathlib.Path(__file__).resolve().parent
CFG = Settings()
CAT = get_catalog()
TENANT = "acme"


# ══════════════════════════════════════════════════════════════════════
# Chấm điểm từng phần
# ══════════════════════════════════════════════════════════════════════

def _metrics_key(ir: QueryIR) -> set[tuple]:
    """So phép đếm theo (phép tính, cột) — KHÔNG so bí danh.

    Bí danh là tên do tác tử tự đặt; `so_lan_hong` và `failed_count` là cùng
    một thứ. Bắt trùng cả bí danh là chấm phong cách đặt tên, không phải chấm
    khả năng hiểu câu hỏi.
    """
    return {(m.agg, m.field or "*") for m in ir.metrics}


def score_parts(pred: QueryIR, gold: QueryIR) -> dict[str, bool]:
    """Độ chính xác từng phần — cho biết tác tử sai Ở ĐÂU, không chỉ sai."""
    return {
        "table": pred.table == gold.table,
        "metrics": _metrics_key(pred) == _metrics_key(gold),
        "dimensions": set(pred.dimensions) == set(gold.dimensions),
        "time_range": (pred.time_range.model_dump()
                       == gold.time_range.model_dump()),
        "time_bucket": pred.time_bucket == gold.time_bucket,
        "filters": ({(f.field, f.op, str(f.value)) for f in pred.filters}
                    == {(f.field, f.op, str(f.value)) for f in gold.filters}),
        "having": (len(pred.having) == len(gold.having)),
        "chart_type": pred.chart.type == gold.chart.type,
        "intent": pred.intent == gold.intent,
    }


def _rows_as_set(r) -> set[tuple]:
    return {tuple(str(c) for c in row) for row in r.rows}


def compare_results(pred_sql: str, gold_sql: str, port: int
                    ) -> tuple[bool, str]:
    """Chạy cả hai rồi so TẬP kết quả. Đây là chỉ số chính."""
    from app.query.executor import QueryError, run_aggregate
    try:
        a = run_aggregate(pred_sql, TENANT, verified=True, port=port)
    except QueryError as e:
        return False, f"phiếu tác tử chạy lỗi: {str(e)[:80]}"
    try:
        b = run_aggregate(gold_sql, TENANT, verified=True, port=port)
    except QueryError as e:
        return False, f"phiếu ĐÁP ÁN chạy lỗi (lỗi của bộ đề): {str(e)[:80]}"

    sa, sb = _rows_as_set(a), _rows_as_set(b)
    if sa == sb:
        return True, f"trùng khớp ({len(sa)} dòng)"
    # Cùng số dòng, cùng các con số, chỉ khác thứ tự cột -> vẫn tính đúng.
    if (a.row_count == b.row_count
            and {frozenset(x) for x in sa} == {frozenset(x) for x in sb}):
        return True, f"trùng khớp, khác thứ tự cột ({len(sa)} dòng)"
    return False, f"khác: tác tử {a.row_count} dòng, đáp án {b.row_count} dòng"


# ══════════════════════════════════════════════════════════════════════

def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--self-test", action="store_true",
                    help="dùng chính đáp án làm dự đoán — kiểm thước đo")
    ap.add_argument("--limit", type=int, help="chỉ chạy N câu đầu")
    ap.add_argument("--no-rag", action="store_true",
                    help="tắt kho ví dụ mẫu để so sánh")
    ap.add_argument("--port", type=int, default=CFG.clickhouse_port)
    ap.add_argument("--tag", default="", help="nhãn cho file kết quả")
    args = ap.parse_args()

    rows = [json.loads(ln) for ln in
            (EVAL / "gold" / "nl2sql_gold.jsonl").read_text(
                encoding="utf-8").splitlines() if ln.strip()]
    if args.limit:
        rows = rows[:args.limit]

    provider = None
    if not args.self_test:
        from app.llm.registry import build_provider, provider_info
        provider = build_provider()
        print(f" Nhà cung cấp: {provider_info(provider)}")

    from app.query.executor import data_max_timestamp
    try:
        now = data_max_timestamp(TENANT, port=args.port)
    except Exception:  # noqa: BLE001
        now = dt.datetime.now(dt.timezone.utc)
    print(f" Mốc thời gian: {now:%Y-%m-%d %H:%M} UTC (neo theo sự kiện mới nhất)")

    mode = "TỰ KIỂM THƯỚC ĐO" if args.self_test else "CHẤM THẬT"
    print(f"\n {mode} — {len(rows)} câu\n" + "=" * 78)

    results: list[dict] = []
    for i, g in enumerate(rows, 1):
        t0 = time.perf_counter()
        gold_ir = QueryIR.model_validate(g["ir"])
        rec = {"id": g["id"], "category": g["category"],
               "rag_example": g["rag_example"], "question": g["question"]}

        # ── Lấy phiếu dự đoán ───────────────────────────────────────
        if args.self_test:
            pred_ir, attempts, llm_calls, err = gold_ir, 1, 0, ""
        else:
            from app.agents.data_agent import plan
            extra = {"example_retriever": (lambda *_: [])} if args.no_rag else {}
            r = plan(g["question"], provider, tenant=TENANT, now=now, cat=CAT,
                     cfg=CFG, ch_port=args.port, extra=extra)
            attempts, llm_calls = r.attempts, r.llm_calls
            if r.status != "ready" or r.ir is None:
                rec |= {"ok_ir": False, "ok_sql": False, "ok_result": False,
                        "error": f"{r.status}: {r.error[:120]}",
                        "attempts": attempts, "llm_calls": llm_calls,
                        "ms": int((time.perf_counter() - t0) * 1000)}
                results.append(rec)
                print(f"  [X] {g['id']} {g['question'][:44]:46} {rec['error'][:40]}")
                continue
            pred_ir, err = r.ir, ""

        rec["parts"] = score_parts(pred_ir, gold_ir)
        rec["ok_ir"] = all(rec["parts"].values())

        # ── Dịch cả hai ra SQL rồi so kết quả ───────────────────────
        try:
            pred_sql = compile_ir(pred_ir, CAT, now, tenant=TENANT,
                                  k_anonymity_min=CFG.k_anonymity_min,
                                  max_limit=CFG.max_limit).sql
            gold_sql = compile_ir(gold_ir, CAT, now, tenant=TENANT,
                                  k_anonymity_min=CFG.k_anonymity_min,
                                  max_limit=CFG.max_limit).sql
            rec["ok_sql"] = True
        except Exception as e:  # noqa: BLE001
            rec |= {"ok_sql": False, "ok_result": False,
                    "error": f"dịch SQL lỗi: {str(e)[:110]}"}
            results.append(rec)
            print(f"  [X] {g['id']} {g['question'][:44]:46} dịch SQL lỗi")
            continue

        ok_res, why = compare_results(pred_sql, gold_sql, args.port)
        rec |= {"ok_result": ok_res, "detail": why, "attempts": attempts,
                "llm_calls": llm_calls, "error": err,
                "ms": int((time.perf_counter() - t0) * 1000)}
        results.append(rec)

        mark = "[v]" if ok_res else "[X]"
        wrong = [k for k, v in rec["parts"].items() if not v]
        print(f"  {mark} {g['id']} {g['question'][:44]:46} {why[:30]:32}"
              + (f" sai: {','.join(wrong)}" if wrong else ""))

    # ══════════════════════════════════════════════════════════════
    print("\n" + "=" * 78)

    def pct(sel, key="ok_result") -> str:
        s = [r for r in results if sel(r)]
        if not s:
            return "  n/a"
        return f"{sum(1 for r in s if r.get(key)) / len(s):6.1%} ({len(s)} câu)"

    print(" CHỈ SỐ CHÍNH — ra đúng kết quả")
    print(f"   toàn bộ              {pct(lambda r: True)}")
    print(f"   25 câu ĐÃ THẤY       {pct(lambda r: r['rag_example'])}")
    print(f"   35 câu GIỮ KÍN       {pct(lambda r: not r['rag_example'])}")

    print("\n CÁC KHÂU")
    print(f"   phiếu đúng hoàn toàn {pct(lambda r: True, 'ok_ir')}")
    print(f"   dịch được ra SQL     {pct(lambda r: True, 'ok_sql')}")

    print("\n ĐỘ CHÍNH XÁC TỪNG PHẦN")
    keys = ["table", "intent", "metrics", "dimensions", "time_range",
            "time_bucket", "filters", "having", "chart_type"]
    withp = [r for r in results if "parts" in r]
    for k in keys:
        if withp:
            v = sum(1 for r in withp if r["parts"].get(k)) / len(withp)
            print(f"   {k:14} {v:6.1%}")

    print("\n THEO NHÓM CÂU HỎI")
    for cat in sorted({r["category"] for r in results}):
        print(f"   {cat:14} {pct(lambda r, c=cat: r['category'] == c)}")

    done = [r for r in results if r.get("attempts")]
    if done and not args.self_test:
        print(f"\n Trung bình {sum(r['attempts'] for r in done) / len(done):.2f} "
              f"lần thử mới ra phiếu hợp lệ")
        print(f" Trung bình {sum(r.get('ms', 0) for r in results) / len(results):.0f} ms mỗi câu")

    tag = args.tag or ("selftest" if args.self_test else
                       ("norag" if args.no_rag else "main"))
    out = EVAL / "results" / f"nl2sql_{tag}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    # `--self-test` chỉ kiểm thước đo, không gọi mô hình — ghi rõ như vậy.
    provenance.ghi(out, {"mode": mode, "n": len(results), "results": results,
                         "rag": not args.no_rag},
                   dung_llm=not args.self_test)
    print(f"\n [v] đã ghi {out}")

    if args.self_test:
        bad = [r["id"] for r in results if not r.get("ok_result")]
        if bad:
            print(f"\n THƯỚC ĐO SAI — {len(bad)} câu không tự khớp: {bad[:8]}")
            print(" Đáp án phải khớp với CHÍNH NÓ. Sửa thước đo hoặc bộ đề "
                  "trước khi chấm thật.")
            return 1
        print("\n [v] Thước đo đúng: đáp án tự khớp 100%.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
