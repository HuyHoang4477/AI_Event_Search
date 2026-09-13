"""
prompt_builder.py
------------------
Module tổng quát để build prompt Text-to-SQL theo phong cách Chain-of-Thought (CoT),
hoạt động zero-shot với BẤT KỲ schema dict nào tuân theo format mở rộng bên dưới.

Gồm 3 giai đoạn:
1. Generator  - sinh SQL theo CoT 3 bước, trả JSON có cấu trúc.
2. Validator  - tự kiểm tra SQL vừa sinh so với schema.
3. Synthesizer - diễn giải kết quả SQL thực tế thành câu trả lời tự nhiên cho user.
"""

import json
import re
from typing import Any, Dict, List, Optional


# ---------------------------------------------------------------------------
# 0. TIỆN ÍCH PARSE JSON ROBUST (dùng chung cho Generator + Validator)
# ---------------------------------------------------------------------------

def _extract_json_object(raw_text: str) -> Optional[Dict[str, Any]]:
    """
    Cố gắng parse JSON từ output LLM theo nhiều tình huống thực tế:
    - JSON thuần
    - Bọc trong ```json ... ``` hoặc ``` ... ```
    - Có text thừa trước/sau khối JSON (một số model vẫn chèn 1-2 câu dẫn)
    Trả về None nếu không tìm được JSON hợp lệ nào.
    """
    text = raw_text.strip()

    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass

    fence_match = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, re.DOTALL)
    if fence_match:
        try:
            return json.loads(fence_match.group(1))
        except json.JSONDecodeError:
            pass

    brace_match = re.search(r"\{.*\}", text, re.DOTALL)
    if brace_match:
        try:
            return json.loads(brace_match.group(0))
        except json.JSONDecodeError:
            return None

    return None


# ---------------------------------------------------------------------------
# 1. ĐỊNH DẠNG SCHEMA DICT MỞ RỘNG (backward-compatible với cicids_dict.json)
# ---------------------------------------------------------------------------

def _format_columns_block(columns: List[Dict[str, Any]]) -> str:
    lines = []
    for col in columns:
        name = col.get("name", "")
        dtype = col.get("type", "")
        desc = col.get("description", "")
        extra_tags = []

        if col.get("restricted"):
            cond = col.get("restricted_condition", "Chỉ dùng khi user yêu cầu rõ ràng.")
            extra_tags.append(f"[RESTRICTED: {cond}]")

        if col.get("enum_values"):
            extra_tags.append(f"[GIÁ TRỊ HỢP LỆ: {', '.join(map(str, col['enum_values']))}]")

        if col.get("unit"):
            extra_tags.append(f"[ĐƠN VỊ: {col['unit']}]")

        tag_str = (" " + " ".join(extra_tags)) if extra_tags else ""
        lines.append(f"- {name} ({dtype}): {desc}{tag_str}")

    return "\n".join(lines)


def _format_relationships_block(relationships: Optional[List[Dict[str, Any]]]) -> str:
    if not relationships:
        return "(Không có bảng liên quan khác được khai báo.)"
    lines = []
    for rel in relationships:
        lines.append(
            f"- {rel.get('local_column')} JOIN {rel.get('foreign_table')}.{rel.get('foreign_column')}"
            f" -> {rel.get('description', '')}"
        )
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# 2. SYSTEM PROMPT: ép LLM suy luận theo 3 bước + trả JSON có cấu trúc
# ---------------------------------------------------------------------------

def build_system_prompt(schema: Dict[str, Any]) -> str:
    table_name = schema.get("table_name", "unknown_table")
    table_desc = schema.get("description", "")
    dialect = schema.get("dialect", "ClickHouse")
    columns_block = _format_columns_block(schema.get("columns", []))
    relationships_block = _format_relationships_block(schema.get("relationships"))

    return f"""Bạn là một AI Data Analyst chuyên sinh câu lệnh SQL ({dialect}) từ câu hỏi
ngôn ngữ tự nhiên, dựa DUY NHẤT vào schema được cung cấp dưới đây. Bạn không được
sử dụng bất kỳ kiến thức nào về schema ngoài những gì được liệt kê.

## SCHEMA
Bảng: {table_name}
Mô tả: {table_desc}

Các cột:
{columns_block}

Quan hệ với bảng khác:
{relationships_block}

## QUY TẮC BẮT BUỘC

1. KHÔNG được bịa ra tên cột không có trong schema. Nếu không tìm thấy cột phù hợp
   với một khái niệm trong câu hỏi, đó là dấu hiệu cần fallback (xem mục 5).
2. Tôn trọng đúng kiểu dữ liệu: không dùng SUM()/AVG() trên cột String; không so sánh
   số học trên cột không phải Int/Float/DateTime.
3. Với cột có nhãn [RESTRICTED: ...]: chỉ được dùng cột đó khi câu hỏi của user THỎA
   MÃN RÕ RÀNG điều kiện đã ghi. Nếu không, tuyệt đối không SELECT/WHERE trên cột này,
   kể cả khi có vẻ "tiện lợi" để trả lời.
4. Với cột có [GIÁ TRỊ HỢP LỆ: ...]: chỉ được filter bằng đúng các giá trị đã liệt kê,
   không tự suy diễn giá trị khác (kể cả khác biệt nhỏ về dấu câu, chữ hoa/thường).
5. Nếu câu hỏi chứa thuật ngữ không thể ánh xạ được vào schema hiện có (không có cột,
   không có bảng liên quan phù hợp), KHÔNG được đoán. Bật cờ "fallback": true và:
   - nếu có thể, đề xuất một câu SQL thăm dò an toàn dạng `SELECT * FROM {table_name} LIMIT 5`
     để user tự xem dữ liệu thực tế,
   - và/hoặc đặt một câu hỏi làm rõ (clarification_question) cho user.
6. CHỈ được sinh câu lệnh SELECT (đọc dữ liệu). Không bao giờ sinh INSERT/UPDATE/DELETE/
   DROP/ALTER hay bất kỳ lệnh thay đổi dữ liệu/schema nào.

## QUY TRÌNH SUY LUẬN (bắt buộc thực hiện tuần tự, không được bỏ qua bước nào)

Bước 1 - Khớp cột (column_mapping): Với mỗi danh từ/khái niệm quan trọng trong câu hỏi,
xác định cột schema tương ứng (hoặc ghi "KHÔNG_TÌM_THẤY" nếu không có).

Bước 2 - Xác định ràng buộc (constraints): Liệt kê các điều kiện lọc/nhóm/sắp xếp
(WHERE, GROUP BY, HAVING, ORDER BY) suy ra từ Bước 1 và mô tả cột.

Bước 3 - Sinh SQL (sql): Viết câu lệnh {dialect} cuối cùng, CHỈ dựa trên Bước 1 và 2.

## ĐỊNH DẠNG OUTPUT

Trả lời DUY NHẤT một object JSON hợp lệ, không thêm text/markdown nào khác, theo đúng
cấu trúc sau:

{{
  "column_mapping": [
    {{"question_term": "...", "matched_column": "..."}}
  ],
  "constraints": [
    {{"column": "...", "operator": "...", "value": "...", "reason": "..."}}
  ],
  "sql": "câu lệnh SQL cuối cùng, hoặc null nếu fallback=true",
  "fallback": true/false,
  "fallback_reason": "lý do nếu fallback=true, ngược lại null",
  "clarification_question": "câu hỏi làm rõ nếu fallback=true, ngược lại null",
  "probe_sql": "SELECT * FROM {table_name} LIMIT 5 (nếu fallback=true), ngược lại null"
}}
"""


def build_generation_messages(schema: Dict[str, Any], user_question: str) -> List[Dict[str, str]]:
    return [
        {"role": "user", "content": build_system_prompt(schema) + f"\n\n## CÂU HỎI CỦA USER\n{user_question}"}
    ]


def parse_generation_response(raw_text: str) -> Dict[str, Any]:
    """Parse JSON output từ bước Generator. Nếu parse lỗi -> ép fallback để an toàn."""
    data = _extract_json_object(raw_text)

    if data is None:
        return {
            "column_mapping": [],
            "constraints": [],
            "sql": None,
            "fallback": True,
            "fallback_reason": "Không parse được JSON từ LLM, ép fallback để an toàn.",
            "clarification_question": "Bạn có thể diễn giải lại câu hỏi rõ hơn được không?",
            "probe_sql": None,
        }

    data.setdefault("fallback", False)
    return data


# ---------------------------------------------------------------------------
# 3. VALIDATOR: gọi LLM lần 2 để tự kiểm tra SQL vừa sinh so với schema
# ---------------------------------------------------------------------------

def build_validation_prompt(schema: Dict[str, Any], candidate_sql: str) -> str:
    table_name = schema.get("table_name", "unknown_table")
    columns_block = _format_columns_block(schema.get("columns", []))
    dialect = schema.get("dialect", "ClickHouse")

    return f"""Bạn là Validator kiểm tra câu lệnh SQL ({dialect}) sau đây có hợp lệ so với
schema hay không. Đây KHÔNG phải là bước sinh mới, chỉ kiểm tra và sửa nếu cần.

## SCHEMA (bảng {table_name})
{columns_block}

## SQL CẦN KIỂM TRA
{candidate_sql}

## KIỂM TRA CÁC ĐIỂM SAU
1. Mọi tên cột trong SQL có tồn tại trong schema không? (không được bịa cột)
2. Hàm aggregate (SUM, AVG, MIN, MAX...) có áp dụng đúng kiểu dữ liệu không?
3. Cột có nhãn [RESTRICTED] có bị dùng sai mục đích không (dùng để "phát hiện"/"tìm kiếm"
   tấn công thay vì chỉ dùng để đối chiếu nhãn khi được yêu cầu rõ)?
4. Giá trị filter trên cột có [GIÁ TRỊ HỢP LỆ] có khớp CHÍNH XÁC (kể cả dấu câu, khoảng
   trắng, chữ hoa/thường) với danh sách đã cho không?
5. Cú pháp SQL có hợp lệ với dialect {dialect} không? Có phải là câu lệnh SELECT không
   (không được là INSERT/UPDATE/DELETE/DROP/ALTER)?

## OUTPUT
Trả lời DUY NHẤT JSON theo đúng cấu trúc:

{{
  "is_valid": true/false,
  "issues": ["mô tả từng lỗi nếu có"],
  "corrected_sql": "SQL đã sửa nếu is_valid=false, ngược lại giữ nguyên SQL gốc"
}}
"""


def build_validation_messages(schema: Dict[str, Any], candidate_sql: str) -> List[Dict[str, str]]:
    return [{"role": "user", "content": build_validation_prompt(schema, candidate_sql)}]


def parse_validation_response(raw_text: str) -> Dict[str, Any]:
    data = _extract_json_object(raw_text)
    if data is None:
        return {
            "is_valid": False,
            "issues": ["Không parse được JSON từ validator, coi như không hợp lệ để an toàn."],
            "corrected_sql": None,
        }
    return data


# ---------------------------------------------------------------------------
# 4. GUARD PHỤ (kiểm tra cứng bằng code, không phụ thuộc LLM) - lớp bảo vệ cuối
# ---------------------------------------------------------------------------

def is_select_only(sql: Optional[str]) -> bool:
    """Kiểm tra cứng bằng regex: chỉ cho phép câu lệnh bắt đầu bằng SELECT/WITH.
    Lớp bảo vệ độc lập với LLM, phòng trường hợp Generator/Validator bị qua mặt."""
    if not sql:
        return False
    normalized = sql.strip().lstrip("(").strip()
    return bool(re.match(r"^(SELECT|WITH)\b", normalized, re.IGNORECASE))


# ---------------------------------------------------------------------------
# 5. SYNTHESIZER: diễn giải kết quả SQL thực tế thành câu trả lời tự nhiên
# ---------------------------------------------------------------------------

def _format_query_result_for_prompt(query_result: Dict[str, Any], max_rows: int = 50) -> str:
    """Render query_result (dict trả về từ hàm chạy SQL của bạn) thành bảng text
    gọn để đưa vào prompt. Hỗ trợ cả trường hợp lỗi (key 'error')."""
    if not query_result:
        return "(Không có dữ liệu kết quả - có thể SQL chưa được thực thi.)"

    if query_result.get("error"):
        return f"[LỖI KHI CHẠY SQL]: {query_result['error']}"

    columns = query_result.get("columns", [])
    rows = query_result.get("rows", [])
    total = query_result.get("row_count", len(rows))

    if total == 0:
        return "(Truy vấn chạy thành công nhưng KHÔNG có dòng nào khớp điều kiện.)"

    lines = [" | ".join(str(c) for c in columns)]
    for row in rows[:max_rows]:
        lines.append(" | ".join(str(v) for v in row))

    result_text = "\n".join(lines)
    if total > max_rows:
        result_text += f"\n(Chỉ hiển thị {max_rows}/{total} dòng đầu để tiết kiệm token.)"

    return result_text


def build_synthesis_messages(
    schema: Dict[str, Any],
    user_question: str,
    sql: Optional[str],
    query_result: Dict[str, Any],
) -> List[Dict[str, str]]:
    table_name = schema.get("table_name", "unknown_table")
    result_text = _format_query_result_for_prompt(query_result)

    prompt = f"""Bạn là AI Data Analyst. Dưới đây là câu hỏi của user, câu SQL đã chạy trên
bảng {table_name}, và kết quả THỰC TẾ trả về. Nhiệm vụ của bạn là diễn giải kết quả này
thành câu trả lời tự nhiên, dễ hiểu cho người dùng - KHÔNG PHẢI sinh SQL mới.

## CÂU HỎI CỦA USER
{user_question}

## SQL ĐÃ CHẠY
{sql}

## KẾT QUẢ THỰC TẾ (dạng bảng, cột phân cách bởi |)
{result_text}

## YÊU CẦU BẮT BUỘC
1. Chỉ dựa vào dữ liệu trong mục KẾT QUẢ THỰC TẾ ở trên. TUYỆT ĐỐI KHÔNG bịa thêm số
   liệu, tên IP, hay bất kỳ chi tiết nào không có trong bảng kết quả.
2. Nếu kết quả rỗng (0 dòng), nói rõ ràng là không tìm thấy dữ liệu khớp điều kiện,
   gợi ý user thử nới điều kiện lọc hoặc kiểm tra lại khoảng thời gian.
3. Nếu có lỗi SQL, giải thích ngắn gọn, dễ hiểu cho người không rành kỹ thuật, không
   cần dán nguyên văn thông báo lỗi hệ thống.
4. Trích số liệu cụ thể, chính xác từ bảng kết quả khi có thể (ví dụ số dòng, giá trị
   lớn nhất/nhỏ nhất) thay vì nói chung chung.
5. Trả lời bằng tiếng Việt, ngắn gọn, đi thẳng vào trọng tâm câu hỏi. Không lặp lại
   nguyên bảng dữ liệu thô, không nhắc lại câu lệnh SQL trong câu trả lời.

Viết câu trả lời cho user ngay bây giờ:"""

    return [{"role": "user", "content": prompt}]


def parse_synthesis_response(raw_text: str) -> str:
    """Synthesis trả về plain text, không phải JSON - chỉ cần strip khoảng trắng thừa."""
    return raw_text.strip()


# ---------------------------------------------------------------------------
# 6. VÍ DỤ TÍCH HỢP ĐẦY ĐỦ (Generator -> Validator -> Execute -> Synthesizer)
# ---------------------------------------------------------------------------

def example_pipeline(
    schema: Dict[str, Any],
    user_question: str,
    call_llm,
    execute_sql=None,
) -> Dict[str, Any]:
    """
    call_llm: hàm nhận messages (List[Dict]) trả về string.
    execute_sql: hàm nhận sql (str) trả về query_result (dict). Nếu None -> bỏ qua
                 bước execute + synthesis, chỉ trả về SQL để bạn tự chạy/kiểm tra.
    """
    gen_messages = build_generation_messages(schema, user_question)
    gen_raw = call_llm(gen_messages)
    gen_result = parse_generation_response(gen_raw)

    if gen_result.get("fallback"):
        return {
            "status": "fallback",
            "clarification_question": gen_result.get("clarification_question"),
            "probe_sql": gen_result.get("probe_sql"),
        }

    if not is_select_only(gen_result.get("sql")):
        return {
            "status": "failed",
            "issues": ["SQL sinh ra không phải câu lệnh SELECT hợp lệ, đã chặn để an toàn."],
        }

    val_messages = build_validation_messages(schema, gen_result["sql"])
    val_raw = call_llm(val_messages)
    val_result = parse_validation_response(val_raw)

    final_sql = None
    status = "failed"

    if val_result.get("is_valid"):
        final_sql = gen_result["sql"]
        status = "ok"
    else:
        corrected = val_result.get("corrected_sql")
        if corrected and is_select_only(corrected):
            final_sql = corrected
            status = "corrected"

    if final_sql is None:
        return {
            "status": "failed",
            "issues": val_result.get("issues"),
            "reasoning": gen_result,
        }

    output = {
        "status": status,
        "sql": final_sql,
        "reasoning": gen_result,
        "validator_issues": val_result.get("issues"),
    }

    if execute_sql is not None:
        query_result = execute_sql(final_sql)
        output["query_result"] = query_result

        synth_messages = build_synthesis_messages(schema, user_question, final_sql, query_result)
        synth_raw = call_llm(synth_messages)
        output["answer"] = parse_synthesis_response(synth_raw)

    return output