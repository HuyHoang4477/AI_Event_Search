"""Kho câu hỏi mẫu cho công cụ `search_examples`.

Đây là bộ RAG THỨ HAI của hệ thống, và nó khác hẳn bộ MITRE:

    mitre_attack    tra theo MÃ KỸ THUẬT — phép kiểm tra đã cho biết đang nghi
                    kỹ thuật nào, nên là tra cứu có khoá chính xác.
    sql_examples    phải khớp CÂU HỎI TỰ DO của người dùng với câu hỏi mẫu gần
                    giống. Không có khoá nào để tra — đây mới là chỗ cần tìm
                    theo độ tương đồng.

## Hai cách tra, chọn được

`LexicalRetriever`   chấm điểm theo từ trùng nhau, có trọng số IDF (từ hiếm
                     đáng giá hơn từ phổ biến). Không cần cài thêm gì, chạy
                     ngay, tất định, test nhanh. **Mặc định.**

`EmbeddingRetriever` dùng `fastembed` + mô hình `BAAI/bge-small-en-v1.5` chạy
                     LOCAL. Chỉ bật khi thư viện có mặt.

Vì sao mô hình embedding **bắt buộc phải chạy local**, không phải tuỳ chọn: gọi
API embedding là gửi chính văn bản đang xử lý cho bên thứ ba — chọc thủng cam
kết không lộ dữ liệu đúng tại lớp mình đang tuyên bố bảo vệ.

Vì sao mặc định là cách tra từ khoá: kho chỉ có ~25 ví dụ và người dùng hỏi
bằng tiếng Việt trong khi mô hình embedding kia huấn luyện trên tiếng Anh. Với
quy mô đó, từ trùng nhau đã đủ, mà lại không phải tải 130 MB về máy — thứ sẽ
hỏng đúng lúc bảo vệ nếu máy không có mạng.

Có CẢ HAI để so sánh được trong báo cáo: chạy bộ 60 câu hỏi chuẩn hai lần, một
lần mỗi cách, và báo cáo chênh lệch. Đó là một con số đo được, không phải một
lời khẳng định.
"""

from __future__ import annotations

import json
import math
import pathlib
import re
import unicodedata
from functools import lru_cache

STORE = (pathlib.Path(__file__).resolve().parents[2]
         / "data" / "rag" / "sql_examples.json")

# Từ quá phổ biến trong câu hỏi SOC tiếng Việt — giữ lại thì mọi câu đều giống
# nhau. Danh sách ngắn có chủ đích: cắt quá tay sẽ mất luôn tín hiệu.
STOP = {
    "co", "bao", "nhieu", "la", "cua", "trong", "va", "cho", "toi", "xem",
    "nao", "the", "nay", "do", "mot", "cac", "nhung", "voi", "tu", "den",
    "ra", "len", "duoc", "khong", "gi", "hay", "thi", "ma", "ve", "tren",
    "theo", "qua", "va", "hon", "bi", "se", "dang", "da", "o", "di", "lai",
    "the", "nhat", "giup", "thu", "sao", "vay",
}


def strip_tones(s: str) -> str:
    """Bỏ dấu tiếng Việt: 'đăng nhập' -> 'dang nhap'.

    Lý do: chuyên viên gõ nhanh thường bỏ dấu ('dang nhap hong'), và câu hỏi
    mẫu thì viết có dấu. Không chuẩn hoá thì hai câu cùng nghĩa không khớp
    được một từ nào.

    `đ` phải xử lý riêng — nó không phải `d` cộng dấu phụ nên NFD không tách
    ra được.
    """
    s = s.replace("đ", "d").replace("Đ", "D")
    return "".join(c for c in unicodedata.normalize("NFD", s)
                   if unicodedata.category(c) != "Mn")


def tokens(s: str) -> list[str]:
    raw = re.findall(r"[a-z0-9_.]+", strip_tones(s.lower()))
    return [t for t in raw if t not in STOP and len(t) > 1]


# ══════════════════════════════════════════════════════════════════════
# Tra theo từ khoá
# ══════════════════════════════════════════════════════════════════════

class LexicalRetriever:
    """Chấm điểm theo từ trùng nhau, có trọng số IDF.

    IDF = nghịch đảo tần suất tài liệu: một từ xuất hiện trong MỌI ví dụ (như
    'dang nhap') gần như không phân biệt được gì, trong khi từ chỉ có ở một ví
    dụ ('404', 'quet', 'cong') thì rất đáng giá. Không có trọng số này thì câu
    nào dài nhất sẽ luôn thắng.
    """

    name = "lexical"

    def __init__(self, examples: list[dict]) -> None:
        self.examples = examples
        self._toks = [set(tokens(e["question"] + " " + e.get("question_en", "")))
                      for e in examples]
        n = max(1, len(examples))
        df: dict[str, int] = {}
        for ts in self._toks:
            for t in ts:
                df[t] = df.get(t, 0) + 1
        self._idf = {t: math.log(1 + n / c) for t, c in df.items()}

    def search(self, query: str, k: int = 3) -> list[tuple[float, dict]]:
        qt = set(tokens(query))
        if not qt:
            return []
        scored = []
        for ts, ex in zip(self._toks, self.examples):
            shared = qt & ts
            if not shared:
                continue
            score = sum(self._idf.get(t, 1.0) for t in shared)
            # Chuẩn hoá theo độ dài để câu mẫu dài không thắng chỉ vì dài.
            score /= math.sqrt(len(ts) or 1)
            scored.append((score, ex))
        scored.sort(key=lambda p: -p[0])
        return scored[:k]


# ══════════════════════════════════════════════════════════════════════
# Tra theo vector (tuỳ chọn)
# ══════════════════════════════════════════════════════════════════════

class EmbeddingRetriever:
    """Dùng `fastembed` chạy local. Chỉ dựng được khi thư viện có mặt.

    `fastembed` chạy bằng ONNX nên KHÔNG kéo theo PyTorch — tiết kiệm khoảng
    2,5 GB. Mô hình khoảng 130 MB, tải một lần rồi nằm trong cache.
    """

    name = "embedding"
    MODEL = "BAAI/bge-small-en-v1.5"

    def __init__(self, examples: list[dict]) -> None:
        from fastembed import TextEmbedding          # noqa: PLC0415

        self.examples = examples
        self._model = TextEmbedding(model_name=self.MODEL)
        texts = [e["question"] + " " + e.get("question_en", "")
                 for e in examples]
        self._vecs = list(self._model.embed(texts))

    @staticmethod
    def _cos(a, b) -> float:
        num = sum(x * y for x, y in zip(a, b))
        na = math.sqrt(sum(x * x for x in a))
        nb = math.sqrt(sum(y * y for y in b))
        return 0.0 if not na or not nb else num / (na * nb)

    def search(self, query: str, k: int = 3) -> list[tuple[float, dict]]:
        qv = next(iter(self._model.embed([query])))
        scored = [(self._cos(qv, v), ex)
                  for v, ex in zip(self._vecs, self.examples)]
        scored.sort(key=lambda p: -p[0])
        return scored[:k]


def embedding_available() -> bool:
    try:
        import fastembed  # noqa: F401,PLC0415
        return True
    except ImportError:
        return False


# ══════════════════════════════════════════════════════════════════════
# Nạp và dựng
# ══════════════════════════════════════════════════════════════════════

@lru_cache
def load_examples() -> list[dict]:
    if not STORE.exists():
        return []
    return json.loads(STORE.read_text(encoding="utf-8")).get("examples", [])


def available() -> bool:
    return bool(load_examples())


def render(ex: dict) -> str:
    """Một ví dụ, đúng hình dạng đưa vào prompt.

    Kèm luôn PHIẾU TRUY VẤN, vì đó mới là thứ tác tử cần học — biết câu hỏi
    tương tự mà không thấy phiếu tương ứng thì chẳng giúp được gì.
    """
    return (f"Câu hỏi: {ex['question']}\n"
            f"Phiếu:   {json.dumps(ex['ir'], ensure_ascii=False)}")


@lru_cache
def build_retriever(kind: str = "auto"):
    """Dựng bộ tra cứu. `kind`: auto | lexical | embedding.

    `auto` = ưu tiên từ khoá. Xem phần đầu file để biết vì sao mặc định KHÔNG
    phải vector, dù kế hoạch ban đầu nêu ChromaDB.
    """
    ex = load_examples()
    if not ex:
        return None
    if kind == "embedding" or (kind == "auto" and False):
        return EmbeddingRetriever(ex)
    if kind == "auto" or kind == "lexical":
        return LexicalRetriever(ex)
    raise ValueError(f"kind không hợp lệ: {kind}")


def search(query: str, k: int = 3, kind: str = "auto") -> list[str]:
    """Hàm mà công cụ `search_examples` gọi."""
    r = build_retriever(kind)
    if r is None:
        return []
    return [render(ex) for _, ex in r.search(query, k)]
