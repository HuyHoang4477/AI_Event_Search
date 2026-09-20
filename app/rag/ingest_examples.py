"""Nạp kho câu hỏi mẫu cho `search_examples`.

    uv run python -m app.rag.ingest_examples

## Điều quan trọng nhất ở file này: chỉ nạp 25 câu ĐƯỢC ĐÁNH DẤU

Bộ 60 câu hỏi chuẩn vừa là **đề thi** vừa là **nguồn ví dụ mẫu**. Nếu nạp cả 60
vào kho ví dụ thì lúc chấm, tác tử sẽ tra ra CHÍNH CÂU ĐANG BỊ HỎI kèm sẵn đáp
án — và điểm số thành vô nghĩa.

Nên chỉ nạp 25 câu có `rag_example: true`. 35 câu còn lại là tập giữ kín.

Script này **tự kiểm tra lại** điều đó rồi mới ghi: nếu có một câu giữ kín lọt
vào kho, nó dừng và báo lỗi. Một cơ chế chống gian lận mà chính mình cũng
không vượt qua được là một cơ chế đáng tin; một dòng chú thích "nhớ đừng nạp cả
60 nhé" thì không.
"""

from __future__ import annotations

import json
import pathlib
import sys

REPO = pathlib.Path(__file__).resolve().parents[2]
GOLD = REPO / "eval" / "gold" / "nl2sql_gold.jsonl"
OUT = REPO / "data" / "rag" / "sql_examples.json"


def main() -> int:
    if not GOLD.exists():
        print(f" Chưa có {GOLD}. Chạy trước: uv run python eval/build_gold.py")
        return 1

    rows = [json.loads(ln) for ln in
            GOLD.read_text(encoding="utf-8").splitlines() if ln.strip()]
    chosen = [r for r in rows if r.get("rag_example")]
    held_out = [r for r in rows if not r.get("rag_example")]

    if not chosen:
        print(" Không câu nào được đánh dấu rag_example.")
        return 1

    # Chốt chống gian lận: không một câu giữ kín nào được có mặt trong kho.
    ids = {r["id"] for r in chosen}
    leaked = sorted(ids & {r["id"] for r in held_out})
    if leaked:
        print(f" RÒ RỈ TẬP GIỮ KÍN: {leaked}")
        return 1

    examples = [{"id": r["id"], "question": r["question"],
                 "question_en": r.get("question_en", ""),
                 "category": r["category"], "ir": r["ir"]}
                for r in chosen]

    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(
        {"examples": examples,
         "note": "Chỉ gồm các câu đánh dấu rag_example trong bộ 60 câu chuẩn. "
                 "35 câu còn lại được giữ kín để chấm điểm."},
        ensure_ascii=False, indent=1), encoding="utf-8")

    size_kb = OUT.stat().st_size / 1024
    print(f" [v] {len(examples)} ví dụ mẫu -> {OUT}  ({size_kb:.0f} KB)")
    print(f"     giữ kín {len(held_out)} câu để chấm điểm")

    by_cat: dict[str, int] = {}
    for e in examples:
        by_cat[e["category"]] = by_cat.get(e["category"], 0) + 1
    print("     theo nhóm: " + ", ".join(f"{k}={v}"
                                         for k, v in sorted(by_cat.items())))

    # Thử ngay một lượt tra để biết kho dùng được.
    sys.path.insert(0, str(REPO))
    from app.rag import examples as ex_mod
    ex_mod.load_examples.cache_clear()
    ex_mod.build_retriever.cache_clear()
    hits = ex_mod.search("IP nào đăng nhập hỏng nhiều nhất rồi thành công?", 2)
    print(f"\n Thử tra cứu — {len(hits)} kết quả:")
    for h in hits:
        print("   " + h.splitlines()[0])
    print(f"\n Tra theo vector có sẵn không: "
          f"{'có' if ex_mod.embedding_available() else 'chưa cài fastembed'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
