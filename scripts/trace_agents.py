
#!/usr/bin/env python
"""In dau vet day du cua hai tac tu: goi cong cu va dung RAG nhu the nao.

    uv run python scripts/trace_agents.py --port 18456

Dung nha cung cap GIA de ket qua tat dinh — muc dich la xem LUONG DI, khong
phai do chat luong model.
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

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))


def rule(title: str, ch: str = "=") -> None:
    print(f"\n{ch * 78}\n  {title}\n{ch * 78}")


def box(label: str, body: str, limit: int = 1200) -> None:
    print(f"\n┌─ {label} " + "─" * max(0, 70 - len(label)))
    text = body if len(body) <= limit else body[:limit] + f"\n... (cắt bớt, tổng {len(body)} ký tự)"
    for line in text.splitlines():
        print(f"│ {line}")
    print("└" + "─" * 76)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=18456)
    args = ap.parse_args()

    from app.agents.data_agent import build_system_prompt, plan
    from app.agents.security_agent import analyse
    from app.config import Settings
    from app.detect.probes import run_all
    from app.llm.fake import FakeProvider, json_response
    from app.query.catalog import get_catalog
    from app.query.executor import data_max_timestamp
    from app.rag import knowledge

    cat = get_catalog()
    now = data_max_timestamp("acme", port=args.port)
    cfg = Settings()

    # ══════════════════════════════════════════════════════════════════
    rule("PHẦN 1 — DATA AGENT GỌI CÔNG CỤ")
    # ══════════════════════════════════════════════════════════════════

    print("""
Tác tử KHÔNG viết SQL. Nó chọn từ 8 công cụ, rồi kết thúc bằng submit_query.

Có hai chế độ gọi công cụ, che sau cùng một giao diện:

  NATIVE_TOOLS   DeepSeek / OpenAI / Claude — dùng cơ chế gọi công cụ riêng
                 của nhà cung cấp (tham số `tools`, đọc `tool_calls`)
  JSON_EMULATED  model nhỏ không gọi công cụ được — dùng lại chính
                 structured() với mẫu {"tool": ..., "args": {...}}

Ở chế độ giả lập, tên công cụ bị ràng buộc bởi `Literal`, nên model KHÔNG THỂ
phát ra tên công cụ không tồn tại.""")

    sys_prompt = build_system_prompt(cat, "soc_unified_events",
                                     cfg.data_agent_max_tool_calls)
    box("PROMPT HỆ THỐNG mà tác tử nhận (phần đầu)", sys_prompt, 1500)
    print(f"\n  → tổng {len(sys_prompt):,} ký tự, gồm danh mục cột của 4 bảng")

    IR = {
        "intent": "topn", "table": "v_auth_1m",
        "metrics": [{"agg": "sum", "field": "failures", "alias": "so_lan_hong"},
                    {"agg": "sum", "field": "successes", "alias": "thanh_cong"}],
        "dimensions": ["source_ip", "host_name"],
        "time_range": {"kind": "relative", "last": "24h"},
        "having": [{"metric_alias": "so_lan_hong", "op": "gte", "value": 20}],
        "order_by": {"key": "so_lan_hong", "direction": "desc"}, "limit": 10,
        "chart": {"type": "bar", "x": "source_ip", "y": ["so_lan_hong"]},
        "explanation": "Đếm lần đăng nhập hỏng và thành công theo IP nguồn",
    }

    scripted = [
        json.dumps({"tool": "get_distinct_values",
                    "args": {"column": "event_outcome"}}),
        json.dumps({"tool": "get_time_bounds",
                    "args": {"table": "soc_unified_events"}}),
        json.dumps({"tool": "preview_query", "args": {"ir": IR}}),
        json.dumps({"tool": "submit_query", "args": {"ir": IR}}),
    ]
    provider = FakeProvider(scripted)

    r = plan("Đêm qua IP nào đăng nhập hỏng nhiều nhất rồi sau đó thành công?",
             provider, tenant="acme", now=now, cat=cat, cfg=cfg,
             ch_port=args.port)

    print("\n  VÒNG LẶP — mỗi lượt: tác tử chọn công cụ, máy chạy, kết quả nối")
    print("  vào hội thoại làm đầu vào cho lượt sau.\n")

    # Dựng lại hội thoại để thấy chính xác tác tử nhận được gì.
    for i, call in enumerate(r.tool_calls, 1):
        args_short = json.dumps(call.args, ensure_ascii=False)
        if len(args_short) > 90:
            args_short = args_short[:90] + "...}"
        print(f"  Lượt {i}: {call.tool_name}({args_short})")
        print(f"           -> ok={call.ok}, {call.duration_ms} ms")

    # In kết quả mà công cụ trả về cho tác tử.
    from app.tools.base import ToolContext, validate_args
    from app.tools.data_tools import build_data_registry

    reg = build_data_registry()
    ctx = ToolContext(tenant="acme", catalog=cat, now=now, ch_port=args.port)

    for name, raw in (("get_distinct_values", {"column": "event_outcome"}),
                      ("get_time_bounds", {"table": "soc_unified_events"}),
                      ("preview_query", {"ir": IR})):
        t = reg.get(name)
        a, err = validate_args(t, raw)
        res = t.run(a, ctx)
        box(f"KẾT QUẢ của {name} — đây là thứ tác tử đọc", res.content, 700)

    print(f"\n  KẾT THÚC: {r.status}")
    print(f"  SQL do MÁY dịch ra (không phải AI viết):")
    for line in r.sql.splitlines():
        print(f"    {line}")

    # ══════════════════════════════════════════════════════════════════
    rule("PHẦN 2 — SECURITY AGENT DÙNG RAG")
    # ══════════════════════════════════════════════════════════════════

    print("""
Khác hẳn Data Agent. Security Agent KHÔNG gọi RAG như một công cụ.

Lý do: các phép kiểm tra phát hiện đã cho biết đang nghi kỹ thuật nào rồi, nên
tri thức được truy xuất theo ĐÚNG mã kỹ thuật đó và nhét sẵn vào prompt TRƯỚC
khi gọi model. Đó là tra cứu CÓ LỌC, không phải tìm ngữ nghĩa mù.

  Bước 1  chạy 3 phép kiểm tra (SQL viết sẵn)  -> biết kỹ thuật nào kích hoạt
  Bước 2  tra tri thức MITRE theo mã kỹ thuật  -> lọc chính xác, không đoán
  Bước 3  ghép số liệu + tri thức vào prompt   -> model suy luận trên SỐ THẬT
  Bước 4  kiểm tra chống bịa số                -> mọi số phải có trong bảng""")

    t0 = now - dt.timedelta(days=2)
    probes = run_all("acme", t0, now, port=args.port)
    triggered = [p for p in probes if p.triggered]

    print(f"\n  BƯỚC 1 — {len(triggered)}/{len(probes)} phép kiểm tra kích hoạt:")
    for p in probes:
        mark = "KÍCH HOẠT" if p.triggered else "không    "
        print(f"    [{mark}] {p.technique_id} {p.name} — {p.row_count} dòng")

    tids = [p.technique_id for p in triggered]
    print(f"\n  BƯỚC 2 — truy xuất tri thức cho: {tids}")
    chunks = knowledge.retrieve(tids)
    by_tech: dict[str, int] = {}
    by_type: dict[str, int] = {}
    for c in chunks:
        m = c["metadata"]
        by_tech[m["technique_id"]] = by_tech.get(m["technique_id"], 0) + 1
        by_type[m["chunk_type"]] = by_type.get(m["chunk_type"], 0) + 1
    print(f"    lấy được {len(chunks)} đoạn")
    print(f"    theo kỹ thuật (kéo theo cả nhánh con): {by_tech}")
    print(f"    theo loại đoạn: {by_type}")

    det = [c for c in chunks if c["metadata"]["chunk_type"] == "detection"
           and c["metadata"]["technique_id"] == "T1110"]
    if det:
        box("MỘT ĐOẠN TRI THỨC được nhét vào prompt", det[0]["text"], 800)

    mits = knowledge.mitigations(tids)
    print(f"\n    {len(mits)} biện pháp khắc phục được phép đề xuất:")
    for m in mits[:6]:
        print(f"      {m['id']:8} {m['name']}")
    print("    -> model CHỈ được chọn từ danh sách này, kèm mã Mxxxx,")
    print("       nên khuyến nghị có căn cứ chứ không phải lời khuyên chung chung")

    print("\n  BƯỚC 3 — ghép prompt")
    ASSESS = {
        "technique_id": "T1078", "technique_name": "Valid Accounts",
        "tactic": "Initial Access", "confidence": "high", "severity": "critical",
        "affected_entities": ["203.0.113.45", "mail", "jhall"],
        "evidence": [
            {"signal": "so_lan_hong", "observed_value": 87, "threshold": 20,
             "entity": "203.0.113.45", "source_probe": "T1110"},
            {"signal": "duong_dan_khac_nhau", "observed_value": 412,
             "threshold": 50, "entity": "203.0.113.45", "source_probe": "T1046"}],
        "attack_chain": [
            {"step": 1, "technique": "T1046", "time": "03:05",
             "detail": "quét 412 đường dẫn web"},
            {"step": 2, "technique": "T1110", "time": "03:12",
             "detail": "87 lần đăng nhập hỏng"},
            {"step": 3, "technique": "T1078", "time": "03:14",
             "detail": "đăng nhập thành công jhall"}],
        "reasoning": "Chuỗi ba giai đoạn từ cùng một IP.",
        "recommended_actions": [
            {"action": "Khoá tài khoản jhall", "mitre_mitigation_id": "M1027",
             "priority": "immediate"}],
        "false_positive_considerations": "",
    }
    sec_provider = FakeProvider([json_response(ASSESS)])
    sr = analyse(sec_provider, tenant="acme", t0=t0, t1=now, ch_port=args.port)

    if sec_provider.calls:
        sent = sec_provider.calls[0][0].content
        print(f"    prompt gửi đi: {len(sent):,} ký tự")
        for label in ("SỐ LIỆU TỪ CÁC PHÉP KIỂM TRA",
                      "TÀI LIỆU MITRE ATT&CK",
                      "BIỆN PHÁP KHẮC PHỤC"):
            print(f"      có mục '{label}': {label in sent}")

    print("\n  BƯỚC 4 — kiểm tra chống bịa số")
    er = sr.evidence_report
    print(f"    {er.total - er.unverified}/{er.total} giá trị kiểm chứng được "
          f"({er.rate:.0%})")
    print(f"    độ tin cậy sau kiểm: {sr.assessment.confidence}")

    print(f"\n  KẾT LUẬN: {sr.assessment.technique_id} "
          f"{sr.assessment.technique_name} / {sr.assessment.severity}")
    for s in sr.assessment.attack_chain:
        print(f"    {s.step}. {s.time}  {s.technique:6} {s.detail}")

    # ══════════════════════════════════════════════════════════════════
    rule("TÓM TẮT: HAI CÁCH DÙNG RAG")
    # ══════════════════════════════════════════════════════════════════
    print("""
  Data Agent      RAG là MỘT CÔNG CỤ (`search_examples`)
                  Tác tử tự quyết có gọi hay không, truy xuất theo NGỮ NGHĨA
                  để tìm câu hỏi mẫu gần giống. Cần vector store.

  Security Agent  RAG là BƯỚC CHUẨN BỊ PROMPT, không phải công cụ
                  Tri thức lấy theo MÃ KỸ THUẬT mà phép kiểm tra đã xác định.
                  Tra theo khoá, chính xác tuyệt đối, không cần vector store.

  Vì sao khác nhau: Data Agent phải khớp câu hỏi TỰ DO của người dùng — đó là
  bài toán ngữ nghĩa. Security Agent đã biết chính xác cần tra gì — dùng vector
  search ở đây chỉ thêm sai số.""")
    return 0


if __name__ == "__main__":
    sys.exit(main())
