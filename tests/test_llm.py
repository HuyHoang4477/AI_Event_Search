"""Kiểm lớp trừu tượng nhà cung cấp LLM (mục 6 của kế hoạch).

    uv run pytest tests/test_llm.py -v

Chạy được mà KHÔNG cần khoá API: dùng nhà cung cấp giả có kịch bản định sẵn.
Đó chính là điều lớp trừu tượng cho phép — và là một luận cứ cho thiết kế.
"""

from __future__ import annotations

import json

import pytest
from pydantic import BaseModel, Field

from app.llm.base import (LLMStructuredError, StructuredMode, extract_json_object,
                          system, user)
from app.llm.fake import FakeProvider, json_response
from app.llm.json_schema import to_plain_schema, to_strict_schema
from app.query.ir import QueryIR


class Demo(BaseModel):
    """Mẫu nhỏ để thử."""

    name: str
    count: int = Field(ge=0)
    tags: list[str] = Field(default_factory=list)


MSGS = [system("bạn là trợ lý"), user("cho tôi một Demo")]


# ══════════════════════════════════════════════════════════════════════
# Bóc JSON khỏi văn bản bẩn của model nhỏ
# ══════════════════════════════════════════════════════════════════════

@pytest.mark.parametrize("raw,expected", [
    ('{"a": 1}', {"a": 1}),
    ('```json\n{"a": 1}\n```', {"a": 1}),
    ('```\n{"a": 1}\n```', {"a": 1}),
    ('Đây là kết quả của bạn:\n{"a": 1}', {"a": 1}),
    ('{"a": "có dấu { ngoặc trong chuỗi"}', {"a": "có dấu { ngoặc trong chuỗi"}),
    ('{"a": "thoát \\" dấu nháy"}', {"a": 'thoát " dấu nháy'}),
    ('không có json ở đây', None),
    ('[1, 2, 3]', None),          # mảng không phải object
    ('', None),
])
def test_boc_json_khoi_van_ban_ban(raw, expected):
    """Model nhỏ hay bọc JSON trong khối mã hoặc thêm lời dẫn."""
    assert extract_json_object(raw) == expected


# ══════════════════════════════════════════════════════════════════════
# Vòng lặp sửa lỗi
# ══════════════════════════════════════════════════════════════════════

def test_meter_counts_repairs_once_and_isolates_requests():
    from types import SimpleNamespace
    from unittest.mock import Mock

    from app.llm.openai_compat import OpenAICompatProvider
    from app.llm.usage import TokenUsage, measure_tokens

    provider = OpenAICompatProvider.__new__(OpenAICompatProvider)
    provider.model = "test"
    provider.supported_modes = (StructuredMode.JSON_MODE,)
    provider._client = Mock()

    def response(content, usage):
        return SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content=content))],
            usage=usage)

    report = SimpleNamespace(prompt_tokens=12, completion_tokens=4)
    provider._client.chat.completions.create.side_effect = [
        response("invalid", report), response('{"name":"x","count":1}', report),
        response("ok", None)]
    first, second = TokenUsage(), TokenUsage()
    with measure_tokens(first):
        assert provider.structured(MSGS, Demo).attempts == 2
        with measure_tokens(second):
            provider.complete(MSGS)

    assert first.public() == {
        "prompt_tokens": 24, "completion_tokens": 8, "total_tokens": 32,
        "measured_calls": 2, "incomplete": False}
    assert second.incomplete and second.measured_calls == 0


def test_meter_includes_anthropic_cached_input_and_tool_output():
    from types import SimpleNamespace
    from unittest.mock import Mock

    from app.llm.openai_compat import AnthropicProvider
    from app.llm.usage import TokenUsage, measure_tokens

    provider = AnthropicProvider.__new__(AnthropicProvider)
    provider.model = "test"
    provider._client = Mock()
    provider._client.messages.create.return_value = SimpleNamespace(
        content=[SimpleNamespace(type="tool_use", name="test", input={}, id="1")],
        usage=SimpleNamespace(input_tokens=10, output_tokens=4,
                              cache_creation_input_tokens=2, cache_read_input_tokens=7))
    usage = TokenUsage()
    with measure_tokens(usage):
        provider.call_with_tools(MSGS, [])
    assert (usage.prompt_tokens, usage.completion_tokens, usage.measured_calls) == (19, 4, 1)


def test_dung_ngay_lan_dau_thi_khong_thu_lai():
    p = FakeProvider([json_response({"name": "x", "count": 1})])
    r = p.structured(MSGS, Demo)
    assert r.parsed.name == "x"
    assert r.attempts == 1
    assert r.repair_log == []
    assert p.call_count == 1


def test_json_hong_lan_dau_thi_sua_duoc_o_lan_hai():
    p = FakeProvider([
        "xin lỗi, tôi không chắc",                       # không phải JSON
        json_response({"name": "x", "count": 1}),
    ])
    r = p.structured(MSGS, Demo, max_attempts=3)
    assert r.parsed.name == "x"
    assert r.attempts == 2
    assert len(r.repair_log) == 1
    assert "JSON" in r.repair_log[0]


def test_sai_kieu_du_lieu_thi_nhan_duoc_thong_bao_co_duong_dan_truong():
    p = FakeProvider([
        json_response({"name": "x", "count": -5}),       # vi phạm ge=0
        json_response({"name": "x", "count": 5}),
    ])
    r = p.structured(MSGS, Demo, max_attempts=3)
    assert r.parsed.count == 5
    assert "count" in r.repair_log[0], \
        "thông báo sửa phải nêu rõ TRƯỜNG nào sai"


def test_can_kiet_so_lan_thu_thi_bao_loi_kem_nhat_ky():
    p = FakeProvider(["rác", "vẫn rác", "rác nữa"])
    with pytest.raises(LLMStructuredError) as e:
        p.structured(MSGS, Demo, max_attempts=3)
    assert e.value.attempts == 3
    assert len(e.value.repair_log) == 3


def test_prompt_sua_loi_duoc_noi_vao_hoi_thoai():
    """Lần gọi thứ hai phải THẤY lỗi của lần một, nếu không thì model sửa mù."""
    p = FakeProvider(["rác", json_response({"name": "x", "count": 1})])
    p.structured(MSGS, Demo, max_attempts=3)

    first, second = p.calls[0], p.calls[1]
    assert len(second) > len(first), "lượt hai phải dài hơn lượt một"
    assert second[-1].role == "user"
    assert "không hợp lệ" in second[-1].content


def test_json_boc_trong_khoi_ma_van_dung_ngay_lan_dau():
    """Kiểu bẩn phổ biến nhất của model nhỏ — không được tính là lần hỏng."""
    p = FakeProvider([json_response({"name": "x", "count": 1},
                                    wrap_code_fence=True,
                                    preamble="Đây là kết quả:")])
    r = p.structured(MSGS, Demo)
    assert r.attempts == 1, "không được lãng phí một vòng gọi cho chuyện này"


def test_ghi_lai_che_do_ep_json():
    """Phải biết CHÍNH XÁC JSON được ép bằng cách nào — phần đánh giá cần số
    liệu theo từng chế độ."""
    p = FakeProvider([json_response({"name": "x", "count": 1})])
    r = p.structured(MSGS, Demo)
    assert r.structured_mode == StructuredMode.PROMPT_AND_REPAIR
    assert r.provider == "fake"


# ══════════════════════════════════════════════════════════════════════
# Chuyển mẫu sang chế độ nghiêm ngặt của OpenAI
# ══════════════════════════════════════════════════════════════════════

def test_strict_schema_dat_additionalProperties_false_o_moi_object():
    s = to_strict_schema(QueryIR)

    def walk(node):
        if isinstance(node, dict):
            if node.get("type") == "object" or "properties" in node:
                assert node.get("additionalProperties") is False
            for v in node.values():
                walk(v)
        elif isinstance(node, list):
            for v in node:
                walk(v)

    walk(s)


def test_strict_schema_dua_moi_thuoc_tinh_vao_required():
    """Chế độ nghiêm ngặt cấm trường tuỳ chọn. Tính tuỳ chọn được giữ bằng
    `T | None` (anyOf có null), nên đưa hết vào required không mất gì."""
    s = to_strict_schema(QueryIR)
    assert set(s["required"]) == set(s["properties"])


def test_strict_schema_bo_cac_khoa_bi_tu_choi():
    s = json.dumps(to_strict_schema(QueryIR))
    for k in ('"default"', '"pattern"', '"format"', '"minimum"', '"maxLength"'):
        assert k not in s, f"còn sót khoá {k}"


def test_plain_schema_giu_nguyen_rang_buoc():
    """Anthropic và Ollama nhận JSON Schema chuẩn — không được thu hẹp."""
    s = json.dumps(to_plain_schema(QueryIR))
    assert '"pattern"' in s or '"maxLength"' in s


# ══════════════════════════════════════════════════════════════════════
# Gọi công cụ, chế độ giả lập cho model nhỏ
# ══════════════════════════════════════════════════════════════════════

def test_goi_cong_cu_gia_lap_bang_json():
    """Model nhỏ không cần biết cơ chế gọi công cụ của nhà cung cấp — nó chỉ
    điền một JSON. Đúng lập luận đã dùng cho phiếu truy vấn, áp lại một tầng
    cao hơn."""
    p = FakeProvider([json.dumps(
        {"tool": "get_distinct_values", "args": {"column": "event_outcome"}})])
    r = p.call_with_tools(MSGS, tools=[])
    assert r.invocation is not None
    assert r.invocation.name == "get_distinct_values"
    assert r.invocation.args["column"] == "event_outcome"


def test_model_tra_loi_thang_thay_vi_goi_cong_cu():
    p = FakeProvider(["Tôi đã đủ thông tin rồi."])
    r = p.call_with_tools(MSGS, tools=[])
    assert r.invocation is None
    assert "đủ thông tin" in r.text


# ══════════════════════════════════════════════════════════════════════
# Sinh được PHIẾU TRUY VẤN THẬT qua lớp trừu tượng
# ══════════════════════════════════════════════════════════════════════

VALID_IR = {
    "intent": "topn", "table": "v_auth_1m",
    "metrics": [{"agg": "sum", "field": "failures", "alias": "hong"}],
    "dimensions": ["source_ip"],
    "time_range": {"kind": "relative", "last": "24h"},
    "order_by": {"key": "hong", "direction": "desc"},
    "limit": 10,
    "chart": {"type": "bar", "x": "source_ip", "y": ["hong"]},
    "explanation": "Đếm số lần đăng nhập hỏng theo IP nguồn",
}


def test_sinh_duoc_phieu_truy_van_thuc_te():
    p = FakeProvider([json_response(VALID_IR)])
    r = p.structured(MSGS, QueryIR)
    assert isinstance(r.parsed, QueryIR)
    assert r.parsed.table == "v_auth_1m"
    assert r.parsed.output_columns == ["source_ip", "hong"]


def test_phieu_sai_duoc_sua_o_vong_hai():
    """Lỗi hay gặp: chart trỏ tới cột không sinh ra."""
    bad = {**VALID_IR, "chart": {"type": "bar", "x": "khong_ton_tai",
                                 "y": ["hong"]}}
    p = FakeProvider([json_response(bad), json_response(VALID_IR)])
    r = p.structured(MSGS, QueryIR, max_attempts=3)
    assert r.attempts == 2
    assert "chart.x" in r.repair_log[0] or "chart" in r.repair_log[0]


# ══════════════════════════════════════════════════════════════════════
# Schema gửi cho mô hình phải TRẢI PHẲNG, không để $ref
# ══════════════════════════════════════════════════════════════════════

def test_schema_cong_cu_khong_con_ref():
    """ĐÃ VẤP — lỗi làm hỏng hẳn tác tử an ninh, và trông như 'mô hình kém'.

    Với mẫu lồng nhau, pydantic sinh `{"$ref": "#/$defs/X"}` cộng một khối
    `$defs` riêng. Nhiều nhà cung cấp không tự đi theo `$ref`, nên mô hình chỉ
    thấy một con trỏ và **đoán tên trường**. Quan sát thật với gemma4:31b: năm
    lượt liên tiếp nó đoán `code` → `remediation_id` → `remediation_code` →
    `remediation_text`, trong khi tên đúng là `action`.

    Nội dung phân tích của nó hoàn toàn chính xác — chỉ sai tên trường, nên
    vòng lặp cạn ngân sách và cả kết luận bị vứt đi.
    """
    import json

    from app.llm.json_schema import to_plain_schema
    from app.tools.security_tools import SubmitAssessmentArgs

    s = to_plain_schema(SubmitAssessmentArgs)
    blob = json.dumps(s)
    assert "$ref" not in blob, "còn $ref — mô hình sẽ không thấy tên trường"
    assert "$defs" not in blob

    # Tên trường phải hiện ra TẬN NƠI, không phải qua con trỏ.
    a = s["properties"]["assessment"]["properties"]
    assert {"technique_id", "confidence", "evidence",
            "recommended_actions"} <= set(a)
    act = a["recommended_actions"]["items"]["properties"]
    assert {"action", "priority", "mitre_mitigation_id"} <= set(act)
    assert act["priority"]["enum"] == ["immediate", "short_term", "long_term"]


def test_schema_phieu_truy_van_cung_trai_phang():
    """Cùng lỗi ấy cũng làm tác tử dữ liệu chậm hẳn: đo được 6 lượt gọi công
    cụ trước khi sửa, còn 2 lượt sau khi sửa."""
    import json

    from app.llm.json_schema import to_plain_schema
    from app.tools.data_tools import SubmitQueryArgs

    s = to_plain_schema(SubmitQueryArgs)
    assert "$ref" not in json.dumps(s)
    ir = s["properties"]["ir"]["properties"]
    assert {"intent", "table", "metrics", "dimensions", "time_range",
            "chart"} <= set(ir)


def test_inline_refs_khong_treo_voi_mau_tu_tham_chieu():
    """Chặn đệ quy vô hạn — phòng khi sau này có mẫu trỏ về chính nó."""
    from app.llm.json_schema import inline_refs

    out = inline_refs({
        "$defs": {"Node": {"type": "object",
                           "properties": {"con": {"$ref": "#/$defs/Node"}}}},
        "properties": {"goc": {"$ref": "#/$defs/Node"}},
    })
    assert "$defs" not in out
    assert out["properties"]["goc"]["type"] == "object"
