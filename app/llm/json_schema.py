"""Chuyển mẫu pydantic sang JSON Schema mà chế độ nghiêm ngặt của OpenAI nhận.

Chế độ `strict` cho độ tin cậy cao nhất (giải mã bị ràng buộc bởi ngữ pháp, tỉ
lệ JSON hợp lệ ~100% ngay lần đầu), nhưng nó đòi một dạng JSON Schema hẹp hơn
chuẩn. Bốn khác biệt phải xử lý:

  1. Mọi object phải có `additionalProperties: false`
  2. MỌI thuộc tính phải nằm trong `required` — không có trường tuỳ chọn.
     Trường tuỳ chọn mô hình hoá bằng `T | None` (tức `anyOf` có `null`).
  3. Không nhận `default`, `format`, `$comment`, `examples`, ...
  4. Ràng buộc số/chuỗi (`minimum`, `pattern`, `minLength`...) bị bỏ qua

Đây là phần lắt léo nhất của cả lớp trừu tượng, nên có test riêng.
"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel

# Khoá mà chế độ nghiêm ngặt từ chối hoặc bỏ qua.
_DROP_KEYS = {
    "default", "format", "$comment", "examples", "example",
    "minimum", "maximum", "exclusiveMinimum", "exclusiveMaximum",
    "minLength", "maxLength", "pattern",
    "minItems", "maxItems", "uniqueItems",
    "multipleOf", "readOnly", "writeOnly", "deprecated", "discriminator",
}


def _strip(node: Any) -> Any:
    if isinstance(node, list):
        return [_strip(x) for x in node]
    if not isinstance(node, dict):
        return node

    out: dict[str, Any] = {}
    for k, v in node.items():
        if k in _DROP_KEYS:
            continue
        out[k] = _strip(v)

    if out.get("type") == "object" or "properties" in out:
        out["additionalProperties"] = False
        props = out.get("properties", {})
        # Chế độ nghiêm ngặt đòi MỌI thuộc tính nằm trong required. Trường tuỳ
        # chọn đã được pydantic mô hình hoá thành `anyOf` có `null`, nên đưa
        # hết vào required không làm mất tính tuỳ chọn.
        out["required"] = list(props.keys())
        if not props:
            out.pop("properties", None)
            out.pop("required", None)
    return out


def to_strict_schema(model: type[BaseModel]) -> dict[str, Any]:
    """JSON Schema dùng được với `response_format` chế độ strict của OpenAI."""
    return _strip(model.model_json_schema())


def inline_refs(schema: dict[str, Any], _depth: int = 0) -> dict[str, Any]:
    """Thay mọi `$ref` bằng chính định nghĩa nó trỏ tới, rồi bỏ `$defs`.

    ĐÃ VẤP — đây là một lỗi làm hỏng hẳn tác tử an ninh, và mất công mới tìm ra
    vì triệu chứng trông như "mô hình kém".

    Với mẫu lồng nhau, pydantic sinh ra:

        {"properties": {"assessment": {"$ref": "#/$defs/SecurityAssessment"}},
         "$defs": {"SecurityAssessment": {...}, "RecommendedAction": {...}}}

    Nhiều nhà cung cấp (và nhiều mô hình) KHÔNG tự đi theo `$ref`. Mô hình chỉ
    thấy "assessment trỏ tới đâu đó" nên nó **đoán tên trường**. Quan sát thật
    với gemma4:31b, năm lượt liên tiếp nó đoán:

        code -> remediation_id -> remediation_code -> remediation_text

    trong khi tên đúng là `action` và `mitre_mitigation_id`. Nội dung phân tích
    của nó hoàn toàn chính xác (dựng đúng chuỗi ba giai đoạn) — chỉ sai tên
    trường, nên vòng lặp cạn ngân sách và cả kết luận bị vứt đi.

    Bài học: khi một mô hình lớn sai một cách LẶP ĐI LẶP LẠI ở cùng một chỗ,
    nghi ngờ đầu tiên nên là "nó không nhìn thấy thứ mình tưởng nó nhìn thấy",
    chứ không phải "mô hình kém".
    """
    defs = schema.get("$defs", {})

    def walk(node: Any, depth: int) -> Any:
        # Chặn đệ quy vô hạn nếu sau này có mẫu tự tham chiếu.
        if depth > 12:
            return {"type": "object"}
        if isinstance(node, list):
            return [walk(x, depth) for x in node]
        if not isinstance(node, dict):
            return node
        ref = node.get("$ref")
        if isinstance(ref, str) and ref.startswith("#/$defs/"):
            target = defs.get(ref.split("/")[-1])
            if target is not None:
                merged = walk(target, depth + 1)
                # Giữ phần mô tả viết tay ở chỗ dùng, vì nó cụ thể hơn.
                extra = {k: v for k, v in node.items() if k != "$ref"}
                return {**merged, **extra} if extra else merged
        return {k: walk(v, depth) for k, v in node.items() if k != "$defs"}

    return walk(schema, _depth)


def to_plain_schema(model: type[BaseModel]) -> dict[str, Any]:
    """JSON Schema chuẩn, ĐÃ TRẢI PHẲNG `$ref`.

    Trải phẳng chứ không để nguyên `$ref`: xem `inline_refs` để biết vì sao —
    đó là khác biệt giữa tác tử an ninh chạy được và không chạy được.
    """
    return inline_refs(model.model_json_schema())


def schema_hint(model: type[BaseModel], max_chars: int = 3000) -> str:
    """Mô tả mẫu bằng chữ, nhét vào prompt cho chế độ JSON_MODE.

    Dùng khi nhà cung cấp chỉ ép được "phải là JSON" chứ không ép được đúng
    mẫu — lúc đó mẫu phải nằm trong prompt.
    """
    import json

    s = json.dumps(to_plain_schema(model), ensure_ascii=False, indent=2)
    if len(s) > max_chars:
        s = s[:max_chars] + "\n... (đã cắt bớt)"
    return f"Trả về JSON đúng theo mẫu sau:\n```json\n{s}\n```"


def inject_schema_into_system(messages: list, model: type[BaseModel]) -> list:
    """Thêm mô tả mẫu vào thông điệp hệ thống."""
    from app.llm.base import Message, system

    hint = schema_hint(model)
    out = list(messages)
    for i, m in enumerate(out):
        if m.role == "system":
            out[i] = Message(role="system", content=f"{m.content}\n\n{hint}")
            return out
    return [system(hint), *out]
