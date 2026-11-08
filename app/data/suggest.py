"""Gợi ý câu hỏi sau khi nạp một nguồn mới.

Người dùng vừa nạp xong thường đứng trước ô hỏi trống và không biết hỏi gì. Hàm
này nhìn vào quy tắc ánh xạ (cột nào có, loại sự kiện gì) và đưa ra vài câu hỏi
CÓ THỂ TRẢ LỜI ĐƯỢC trên nguồn đó — lấy từ các câu đã nằm trong bộ chuẩn
`eval/gold/nl2sql_gold.jsonl`, nên hệ thống biết dịch được chúng.

Tất định, không gọi AI.
"""

from __future__ import annotations

from app.data.mapping.spec import MappingRule


def _cols(rule: MappingRule) -> set[str]:
    return set(rule.map.keys())


def _category(rule: MappingRule) -> str:
    spec = rule.map.get("event_category")
    return (spec.const or "") if spec is not None and spec.const else ""


def suggest_questions(rule: MappingRule, limit: int = 4) -> list[str]:
    cols, cat = _cols(rule), _category(rule)
    out: list[str] = []

    has_ip = "source_ip" in cols
    if (cat == "authentication" or "event_outcome" in cols) and has_ip:
        out += ["IP nào đăng nhập hỏng nhiều nhất trong 24 giờ qua?",
                "Có bao nhiêu lần đăng nhập thất bại trong 24 giờ qua?"]
        if "user_name" in cols:
            out.append("IP nào thử nhiều tài khoản khác nhau nhất?")
    if (cat == "web" or "url_path" in cols or "http_response_status_code" in cols) and has_ip:
        out += ["IP nào truy cập nhiều đường dẫn web khác nhau nhất?",
                "Top 5 IP có nhiều request 404 nhất"]
    if (cat == "network" or "destination_port" in cols) and has_ip:
        out.append("IP nào quét nhiều cổng khác nhau nhất?")
    if cat == "process" or "process_name" in cols:
        out.append("Tiến trình nào xuất hiện nhiều nhất?")
    if "rule_name" in cols:
        out.append("Cảnh báo nào xuất hiện nhiều nhất?")

    # Luôn có ít nhất một câu cho mọi nguồn.
    out.append(f"Nguồn {rule.id} có bao nhiêu sự kiện theo từng giờ?")

    seen, uniq = set(), []
    for q in out:
        if q not in seen:
            seen.add(q)
            uniq.append(q)
    return uniq[:limit]
