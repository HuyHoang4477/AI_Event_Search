import json
import os
from pathlib import Path
from typing import Any, Dict, List, Optional

from dotenv import load_dotenv

from langchain_chroma import Chroma
from langchain_google_genai import ChatGoogleGenerativeAI
from langchain_community.embeddings.fastembed import FastEmbedEmbeddings

import clickhouse_connect

from prompt_builder import (
    build_generation_messages,
    parse_generation_response,
    build_validation_messages,
    parse_validation_response,
    build_synthesis_messages,
    parse_synthesis_response,
    is_select_only,
)

load_dotenv()

CURRENT_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = CURRENT_DIR.parent.parent
VECTOR_DB_DIR = CURRENT_DIR / "vector_db"
DICTIONARY_DIR = PROJECT_ROOT / "dictionary"

# ---------------------------------------------------------------------------
# 1. LOAD TOÀN BỘ SCHEMA DICT GỐC TỪ FILE JSON (không dùng chunk lẻ từ VectorDB)
# ---------------------------------------------------------------------------

def load_all_schema_dicts() -> Dict[str, Dict[str, Any]]:
    schemas = {}
    if not DICTIONARY_DIR.exists():
        return schemas
    for path in DICTIONARY_DIR.glob("*.json"):
        with open(path, "r", encoding="utf-8") as f:
            d = json.load(f)
        key = f"{d.get('tenant_id')}::{d.get('table_name')}"
        schemas[key] = d
    return schemas


SCHEMA_REGISTRY = load_all_schema_dicts()

if not SCHEMA_REGISTRY:
    raise RuntimeError(
        f"Không tìm thấy file schema nào trong {DICTIONARY_DIR}. "
        f"Kiểm tra lại đường dẫn hoặc đã có file cicids_dict.json chưa."
    )

# ---------------------------------------------------------------------------
# 2. VECTOR DB — chỉ dùng để định tuyến câu hỏi tới đúng bảng/tenant
# ---------------------------------------------------------------------------

embedding_function = FastEmbedEmbeddings(model_name="BAAI/bge-small-en-v1.5")
db = Chroma(
    persist_directory=str(VECTOR_DB_DIR),
    collection_name="data_dictionary",
    embedding_function=embedding_function,
)
retriever = db.as_retriever(search_kwargs={"k": 4})


def find_relevant_schema(question: str) -> Dict[str, Any]:
    if len(SCHEMA_REGISTRY) == 1:
        return next(iter(SCHEMA_REGISTRY.values()))

    docs = retriever.invoke(question)
    if docs:
        meta = docs[0].metadata
        key = f"{meta.get('tenant_id')}::{meta.get('table_name')}"
        if key in SCHEMA_REGISTRY:
            return SCHEMA_REGISTRY[key]

    return next(iter(SCHEMA_REGISTRY.values()))


# ---------------------------------------------------------------------------
# 3. LLM — Gemini qua LangChain, wrap thành hàm call_llm(messages) -> str
# ---------------------------------------------------------------------------

llm = ChatGoogleGenerativeAI(
    model="gemini-3.1-flash-lite",
    temperature=0.1,
    google_api_key=os.getenv("GOOGLE_API_KEY"),
)


def call_llm(messages: List[Dict[str, str]]) -> str:
    text = messages[0]["content"]
    response = llm.invoke(text)
    content = response.content
    if isinstance(content, list):
        return content[0].get("text", "")
    return content


# ---------------------------------------------------------------------------
# 4. THỰC THI SQL TRÊN CLICKHOUSE (chỉ cho phép SELECT, guard cứng bằng code)
# ---------------------------------------------------------------------------

def run_sql_on_clickhouse(sql: str, limit_rows: int = 200) -> Dict[str, Any]:
    if not is_select_only(sql):
        return {"error": "SQL không phải câu lệnh SELECT hợp lệ, đã chặn để an toàn."}

    client = clickhouse_connect.get_client(
        host=os.getenv("CLICKHOUSE_HOST", "localhost"),
        port=int(os.getenv("CLICKHOUSE_PORT", "8123")),
        database=os.getenv("CLICKHOUSE_DATABASE", "cic_ids"),
        username=os.getenv("CLICKHOUSE_USER", "soc_admin"),
        password=os.getenv("CLICKHOUSE_PASSWORD", "soc_pass"),
    )
    try:
        result = client.query(sql)
        rows = result.result_rows[:limit_rows]
        return {"columns": result.column_names, "rows": rows, "row_count": len(rows)}
    except Exception as e: 
        return {"error": str(e)}


# ---------------------------------------------------------------------------
# 5. PIPELINE CHÍNH: Generator (CoT) -> Validator -> Execute -> Synthesizer
# ---------------------------------------------------------------------------

def ask_network_data(question: str, execute: bool = True) -> Dict[str, Any]:
    schema = find_relevant_schema(question)

    gen_messages = build_generation_messages(schema, question)
    gen_raw = call_llm(gen_messages)
    gen_result = parse_generation_response(gen_raw)

    if gen_result.get("fallback"):
        return {
            "status": "fallback",
            "clarification_question": gen_result.get("clarification_question"),
            "probe_sql": gen_result.get("probe_sql"),
            "reasoning": gen_result,
        }

    if not is_select_only(gen_result.get("sql")):
        return {
            "status": "failed",
            "issues": ["SQL sinh ra không phải câu lệnh SELECT hợp lệ, đã chặn để an toàn."],
            "reasoning": gen_result,
        }

    val_messages = build_validation_messages(schema, gen_result["sql"])
    val_raw = call_llm(val_messages)
    val_result = parse_validation_response(val_raw)

    final_sql: Optional[str] = None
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

    output: Dict[str, Any] = {
        "status": status,
        "sql": final_sql,
        "reasoning": gen_result,
        "validator_issues": val_result.get("issues"),
    }

    if execute:
        query_result = run_sql_on_clickhouse(final_sql)
        output["query_result"] = query_result

        # --- Answer Synthesis: diễn giải kết quả thực tế thành câu trả lời tự nhiên ---
        synth_messages = build_synthesis_messages(schema, question, final_sql, query_result)
        synth_raw = call_llm(synth_messages)
        output["answer"] = parse_synthesis_response(synth_raw)

    return output


if __name__ == "__main__":
    test_questions = [
        "Đếm số flow có nhãn Web Attack XSS",
        "Làm sao để lọc các IP có số lượng cờ SYN tăng đột biến nghi ngờ bị tấn công?",
        "Tìm các đơn hàng bị huỷ trong tháng trước",
    ]

    for q in test_questions:
        print("=" * 80)
        print(f"CÂU HỎI: {q}\n")
        # execute=True: chạy thật trên ClickHouse + tổng hợp câu trả lời tự nhiên.
        # Đổi thành False nếu ClickHouse chưa sẵn sàng, chỉ muốn xem SQL sinh ra.
        result = ask_network_data(q, execute=True)

        if result["status"] == "fallback":
            print("[FALLBACK]", result["clarification_question"])
            print("Gợi ý SQL thăm dò:", result["probe_sql"])
        elif result["status"] == "failed":
            print("[FAILED]", result.get("issues"))
        else:
            print(f"[{result['status'].upper()}] SQL:\n{result['sql']}\n")
            print("TRẢ LỜI:", result.get("answer"))
            print("\n(Chi tiết reasoning/query_result nằm trong dict trả về, không in hết ở đây)")