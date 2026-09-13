import hashlib
import json
from pathlib import Path

import chromadb

# 1. Khởi tạo ChromaDB lưu tại thư mục cục bộ
client = chromadb.PersistentClient(path="./vector_db")
collection = client.get_or_create_collection(name="data_dictionary")

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
dict_path = PROJECT_ROOT / "dictionary" / "cicids_dict.json"

# 2. Đọc file JSON
with open(dict_path, "r", encoding="utf-8") as f:
    data_dict = json.load(f)

tenant_id = data_dict["tenant_id"]
table_name = data_dict["table_name"]


def make_deterministic_id(tenant_id: str, table_name: str, column_name: str) -> str:
    """ID cố định theo (tenant, bảng, cột) -> chạy lại script sẽ upsert (ghi đè),
    không tạo record trùng lặp, kể cả khi số lượng cột thay đổi qua các version."""
    raw = f"{tenant_id}:{table_name}:{column_name}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:32]


# 3. Chunking theo từng cột, enrich text với restricted/enum_values/unit
documents = []
ids = []
metadatas = []

for col in data_dict["columns"]:
    name = col["name"]
    dtype = col["type"]
    desc = col["description"]

    extra_notes = []
    is_restricted = bool(col.get("restricted"))

    if is_restricted:
        cond = col.get("restricted_condition", "Chỉ dùng khi user yêu cầu rõ ràng.")
        extra_notes.append(f"[CẢNH BÁO - CỘT HẠN CHẾ]: {cond}")

    if col.get("enum_values"):
        extra_notes.append(f"[GIÁ TRỊ HỢP LỆ]: {', '.join(map(str, col['enum_values']))}")

    if col.get("unit"):
        extra_notes.append(f"[ĐƠN VỊ]: {col['unit']}")

    notes_str = (" " + " ".join(extra_notes)) if extra_notes else ""

    chunk_text = (
        f"Bảng {table_name}: Cột '{name}' (Kiểu {dtype}). Ý nghĩa: {desc}{notes_str}"
    )

    documents.append(chunk_text)
    ids.append(make_deterministic_id(tenant_id, table_name, name))
    metadatas.append(
        {
            "tenant_id": tenant_id,
            "table_name": table_name,
            "column_name": name,
            "restricted": is_restricted,
        }
    )

# 4. Upsert (ghi đè nếu id đã tồn tại, tạo mới nếu chưa có) -> an toàn khi chạy lại
#    nhiều lần sau khi sửa schema, không cần xóa tay collection nữa.
collection.upsert(
    documents=documents,
    ids=ids,
    metadatas=metadatas,
)

print(f"Đã upsert {len(documents)} chunk (cột) của bảng '{table_name}' vào VectorDB thành công!")