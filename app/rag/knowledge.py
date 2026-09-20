"""Tra cứu tri thức MITRE ATT&CK.

Quyết định thiết kế đáng nêu trong báo cáo: với bộ `mitre_attack`, truy xuất
LUÔN được lọc theo mã kỹ thuật — vì các phép kiểm tra phát hiện đã cho biết
đang nghi kỹ thuật nào rồi. Đó là tra cứu CÓ LỌC, không phải tìm ngữ nghĩa mù.

Hệ quả: với 117 đoạn cho 11 kỹ thuật, tra theo khoá là CHÍNH XÁC TUYỆT ĐỐI và
nhanh hơn tìm theo vector. Tìm theo vector chỉ thêm giá trị cho bộ `sql_examples`
— nơi phải khớp câu hỏi tự do của người dùng.

Nói cách khác: không phải bài toán nào có chữ "RAG" cũng cần vector store. Dùng
đúng công cụ cho đúng việc là một lựa chọn kỹ thuật, không phải sự thiếu sót.
"""

from __future__ import annotations

import json
import pathlib
from collections import defaultdict
from functools import lru_cache

DATA = pathlib.Path(__file__).resolve().parents[2] / "data" / "mitre" / "attack_subset.json"


@lru_cache
def _load() -> dict:
    if not DATA.exists():
        return {"chunks": []}
    return json.loads(DATA.read_text(encoding="utf-8"))


@lru_cache
def _by_technique() -> dict[str, list[dict]]:
    idx: dict[str, list[dict]] = defaultdict(list)
    for c in _load().get("chunks", []):
        idx[c["metadata"]["technique_id"]].append(c)
    return dict(idx)


def available() -> bool:
    return bool(_load().get("chunks"))


def techniques() -> list[str]:
    return sorted(_by_technique())


def retrieve(technique_ids: list[str], *,
             chunk_types: tuple[str, ...] = ("overview", "detection", "mitigation"),
             max_per_technique: int = 6) -> list[dict]:
    """Lấy các đoạn tri thức cho đúng những kỹ thuật đang nghi.

    Kèm cả nhánh con: hỏi T1110 thì lấy luôn T1110.001..004, vì ánh xạ tới
    nhánh con là kết luận ấn tượng hơn ánh xạ tới kỹ thuật cha.
    """
    idx = _by_technique()
    wanted: list[str] = []
    for tid in technique_ids:
        wanted += [k for k in idx if k == tid or k.startswith(tid + ".")]

    out: list[dict] = []
    for tid in sorted(set(wanted)):
        chunks = [c for c in idx[tid]
                  if c["metadata"]["chunk_type"] in chunk_types]
        # Ưu tiên theo thứ tự chunk_types truyền vào, không theo thứ tự file.
        chunks.sort(key=lambda c: chunk_types.index(c["metadata"]["chunk_type"]))
        out += chunks[:max_per_technique]
    return out


def render(chunks: list[dict], max_chars: int = 6000) -> str:
    """Dựng khối tri thức đưa vào prompt."""
    if not chunks:
        return "(chưa nạp tri thức MITRE — chạy: python -m app.rag.ingest_mitre)"
    parts, total = [], 0
    for c in chunks:
        m = c["metadata"]
        head = f"[{m['technique_id']} | {m['chunk_type']}]"
        body = f"{head}\n{c['text']}"
        if total + len(body) > max_chars:
            break
        parts.append(body)
        total += len(body)
    return "\n\n".join(parts)


def mitigations(technique_ids: list[str]) -> list[dict]:
    """Danh sách biện pháp khắc phục — nguồn cho phần khuyến nghị.

    Security Agent chỉ được đề xuất từ danh sách này, kèm mã Mxxxx, để khuyến
    nghị có CĂN CỨ chứ không phải lời khuyên chung chung.
    """
    out = []
    for c in retrieve(technique_ids, chunk_types=("mitigation",),
                      max_per_technique=10):
        m = c["metadata"]
        out.append({"id": m.get("mitigation_id", ""),
                    "name": m.get("mitigation_name", ""),
                    "technique_id": m["technique_id"]})
    seen, uniq = set(), []
    for m in out:
        if m["id"] and m["id"] not in seen:
            seen.add(m["id"])
            uniq.append(m)
    return uniq
