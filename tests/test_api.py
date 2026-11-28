"""API HTTP — chạy hết luồng qua TestClient (mục 11 của kế hoạch).

    uv run pytest tests/test_api.py -v

Cần CẢ ClickHouse (cổng 18456) lẫn PostgreSQL (cổng 15432):

    POSTGRES_PORT=15432 CLICKHOUSE_PORT=18456 uv run pytest tests/test_api.py

Ba thứ được canh ở đây mà test đơn lẻ không canh được:

  1. `tenant_id` LUÔN lấy từ phiên đăng nhập, không bao giờ từ thân yêu cầu.
  2. Chốt chờ người duyệt sống qua việc GHI/ĐỌC PostgreSQL — không chỉ sống
     trong bộ nhớ một lời gọi.
  3. Đường xem log thô (`/api/events/*`, drilldown) KHÔNG chạm vào ngữ cảnh
     hội thoại của tác tử.
"""

from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient

from app.agents.graph import GraphContext
from app.api.deps import graph_context
from app.llm.fake import FakeProvider, json_response
from app.query.catalog import get_catalog

CH_PORT = 18456


IR = {
    "intent": "topn", "table": "v_auth_1m",
    "metrics": [{"agg": "sum", "field": "failures", "alias": "hong"},
                {"agg": "sum", "field": "successes", "alias": "duoc"}],
    "dimensions": ["source_ip", "host_name"],
    "time_range": {"kind": "relative", "last": "24h"},
    "having": [{"metric_alias": "hong", "op": "gte", "value": 20}],
    "order_by": {"key": "hong", "direction": "desc"}, "limit": 10,
    "chart": {"type": "bar", "x": "source_ip", "y": ["hong"]},
    "explanation": "Đếm lần đăng nhập hỏng theo IP nguồn",
}

ASSESSMENT = {
    "technique_id": "T1078", "technique_name": "Valid Accounts",
    "tactic": "Initial Access", "confidence": "high", "severity": "critical",
    "affected_entities": ["203.0.113.45", "jhall"],
    "evidence": [{"signal": "hong", "observed_value": 87, "threshold": 20,
                  "entity": "203.0.113.45", "source_probe": "T1110"}],
    "reasoning": "87 lần hỏng rồi 1 lần thành công trên cùng IP.",
    "recommended_actions": [{"action": "Khoá tài khoản jhall",
                             "mitre_mitigation_id": "M1027",
                             "priority": "immediate"}],
}


def _deps_ok() -> bool:
    try:
        from app.db.engine import ping
        from app.query.executor import data_max_timestamp
        data_max_timestamp("acme", port=CH_PORT)
        return ping()
    except Exception:  # noqa: BLE001
        return False


needs_deps = pytest.mark.skipif(
    not _deps_ok(),
    reason="cần ClickHouse (18456) và PostgreSQL (15432)")


def _call(tool: str, **args) -> str:
    return json.dumps({"tool": tool, "args": args})


def _turn_script() -> list[str]:
    """Một lượt hoàn chỉnh qua lập phiếu, diễn giải và đánh giá an ninh."""
    return [
        _call("submit_query", ir=IR),
        json.dumps({"answer": "Bảng cho biết số lần đăng nhập theo địa chỉ IP."}),
        _call("submit_assessment", assessment=ASSESSMENT),
    ]


@pytest.fixture
def client(monkeypatch):
    """TestClient với nhà cung cấp GIẢ — kết quả tất định, không tốn tiền.

    Chính vì lớp trừu tượng LLM tồn tại nên thứ này cắm vào được mà không phải
    sửa một dòng nào của `app/agents/` — đó cũng là một luận cứ cho thiết kế.
    """
    from app.api import routes_chat
    from app.main import app

    monkeypatch.setattr(routes_chat, "check_llm_quota", lambda *_: None)
    provider = FakeProvider(_turn_script() * 4)
    app.dependency_overrides[graph_context] = lambda: GraphContext(
        provider=provider, security_provider=provider, catalog=get_catalog(),
        ch_port=CH_PORT)
    c = TestClient(app)
    yield c
    app.dependency_overrides.clear()


def _chat(c, session_headers, **body) -> dict:
    r = c.post("/api/chat", headers=session_headers["acme"],
               json={"prompt": "IP nào đăng nhập hỏng nhiều nhất?", **body})
    assert r.status_code == 200, r.text
    return r.json()


# ══════════════════════════════════════════════════════════════════════
# Xác thực và cách ly khách hàng (mục 2G.5 lớp 1)
# ══════════════════════════════════════════════════════════════════════

def test_khong_co_token_thi_tu_choi():
    from app.main import app
    c = TestClient(app)
    assert c.post("/api/chat", json={"prompt": "x"}).status_code == 401
    assert c.get("/api/runs/abc").status_code == 401
    assert c.post("/api/events/search", json={}).status_code == 401
    assert c.get("/api/sessions/abc").status_code == 401


def test_token_hong_thi_tu_choi():
    from app.main import app
    c = TestClient(app)
    for tok in ("Bearer", "Bearer xxx", "Bearer acme:khong-phai-so", "acme:1"):
        r = c.get("/api/meta/time-bounds", headers={"Authorization": tok})
        assert r.status_code == 401, tok


@needs_deps
def test_khach_hang_nay_khong_doc_duoc_luot_cua_khach_hang_kia(client, session_headers):
    """Cách ly ở TẦNG ỨNG DỤNG, song song với ROW POLICY của ClickHouse.

    Không dựa vào một cơ chế duy nhất: kể cả khi policy bên ClickHouse sai,
    `store.load_run` vẫn lọc theo `tenant_id` lấy từ token.
    """
    run_id = _chat(client, session_headers)["run_id"]

    assert client.get(f"/api/runs/{run_id}", headers=session_headers["acme"]).status_code == 200
    assert client.get(f"/api/runs/{run_id}", headers=session_headers["globex"]).status_code == 404
    # Và không duyệt hộ được.
    r = client.post(f"/api/runs/{run_id}/approve", headers=session_headers["globex"], json={})
    assert r.status_code == 404


@needs_deps
def test_tenant_trong_than_yeu_cau_bi_bo_qua(client, session_headers):
    """Người dùng tự khai mình thuộc khách hàng khác thì không có tác dụng."""
    r = client.post("/api/chat", headers=session_headers["acme"],
                    json={"prompt": "thử vượt rào", "tenant_id": "globex"})
    # `extra="forbid"` trên ChatRequest: trường lạ bị từ chối thẳng.
    assert r.status_code == 422


# ══════════════════════════════════════════════════════════════════════
# Luồng chính: hỏi -> duyệt -> kết quả
# ══════════════════════════════════════════════════════════════════════

@needs_deps
def test_chat_dung_lai_cho_duyet_chu_khong_tu_chay(client, session_headers):
    d = _chat(client, session_headers)

    assert d["status"] == "awaiting_approval"
    assert d["result"] is None, "chưa duyệt mà đã có kết quả"
    assert d["sql"], "chuyên viên phải xem được SQL trước khi duyệt"
    assert d["guardrail"]["checks"], "và xem được các mục kiểm duyệt đã qua"
    assert all(c["verdict"] == "pass" for c in d["guardrail"]["checks"])
    assert [t["tool_name"] for t in d["tool_calls"]] == ["submit_query"]


@needs_deps
def test_duyet_roi_lay_ket_qua_day_du(client, session_headers):
    run_id = _chat(client, session_headers)["run_id"]

    r = client.post(f"/api/runs/{run_id}/approve", headers=session_headers["acme"],
                    json={"edited_sql": None})
    assert r.status_code == 202
    assert r.json()["status"] == "executing"

    d = client.get(f"/api/runs/{run_id}", headers=session_headers["acme"]).json()
    assert d["status"] == "done", d["error"]

    # Số liệu — và cờ chứng minh chỉ-tổng-hợp.
    assert d["result"]["aggregate_only_verified"] is True
    assert d["result"]["row_count"] >= 1
    assert "message" not in d["result"]["columns"]

    # Biểu đồ đúng hình dạng Recharts ăn trực tiếp.
    assert d["chart"]["xKey"] == "source_ip"
    assert isinstance(d["chart"]["data"], list)

    # Kết luận MITRE kèm bằng chứng đã kiểm chứng.
    assert d["assessment"]["technique_id"] == "T1078"
    assert d["evidence_verification"]["unverified"] == 0, \
        "ĐÃ VẤP: trường này từng bị rơi mất vì bảng runs không có cột cho nó"

    # Timeline cho màn hình 'tác tử đang suy nghĩ'.
    assert [s["node"] for s in d["steps"]] == [
        "plan", "await_approval", "revalidate_edit", "execute", "chart",
        "narrate", "security"]


@needs_deps
def test_chi_duyet_duoc_mot_lan(client, session_headers):
    """Frontend bấm đúp, hoặc gửi lại yêu cầu — không được chạy hai lần."""
    run_id = _chat(client, session_headers)["run_id"]
    assert client.post(f"/api/runs/{run_id}/approve", headers=session_headers["acme"],
                       json={}).status_code == 202
    r = client.post(f"/api/runs/{run_id}/approve", headers=session_headers["acme"], json={})
    assert r.status_code == 409
    assert "không phải đang chờ duyệt" in r.text


@needs_deps
def test_tu_choi_thi_khong_chay_truy_van(client, session_headers):
    run_id = _chat(client, session_headers)["run_id"]
    r = client.post(f"/api/runs/{run_id}/reject", headers=session_headers["acme"],
                    json={"reason": "khoảng thời gian sai"})
    assert r.status_code == 200
    assert r.json()["status"] == "rejected"

    d = client.get(f"/api/runs/{run_id}", headers=session_headers["acme"]).json()
    assert d["result"] is None


@needs_deps
def test_sql_sua_tay_tra_dong_tho_thi_bi_chan(client, session_headers):
    """Chuyên viên được sửa SQL, nhưng KHÔNG được biến nó thành câu lấy dòng
    thô — vì kết quả câu đó chảy ngược vào ngữ cảnh đa lượt và prompt của
    Security Agent (mục 8C.4)."""
    run_id = _chat(client, session_headers)["run_id"]
    client.post(f"/api/runs/{run_id}/approve", headers=session_headers["acme"],
                json={"edited_sql":
                      "SELECT * FROM soc.soc_unified_events LIMIT 100"})

    d = client.get(f"/api/runs/{run_id}", headers=session_headers["acme"]).json()
    assert d["status"] == "failed"
    assert d["result"] is None
    assert d["guardrail"]["passed"] is False


# ══════════════════════════════════════════════════════════════════════
# Chat đa lượt (mục 8B)
# ══════════════════════════════════════════════════════════════════════

@needs_deps
def test_luot_sau_mang_theo_ngu_canh_luot_truoc(client, session_headers):
    d1 = _chat(client, session_headers)
    session = d1["session_id"]
    client.post(f"/api/runs/{d1['run_id']}/approve", headers=session_headers["acme"], json={})

    d2 = _chat(client, session_headers, session_id=session,
               prompt="IP 203.0.113.45 còn làm gì khác đêm qua?")

    assert d2["turn_index"] == 2
    assert d2["session_id"] == session
    used = d2["context_used"]
    assert used is not None, "ĐÃ VẤP: context_used từng bị rơi khi lưu"
    assert used["based_on_turn"] == 1
    assert "203.0.113.45" in used["entities_referenced"], \
        "chuyên viên phải THẤY hệ thống hiểu 'IP đó' là IP nào"


@needs_deps
def test_ve_lai_duoc_khung_chat(client, session_headers):
    d1 = _chat(client, session_headers)
    session = d1["session_id"]
    client.post(f"/api/runs/{d1['run_id']}/approve", headers=session_headers["acme"], json={})
    _chat(client, session_headers, session_id=session, prompt="chỉ xem trên máy mail thôi")

    d = client.get(f"/api/sessions/{session}", headers=session_headers["acme"]).json()
    assert [t["turn_index"] for t in d["turns"]] == [1, 2]
    assert d["context_summary"]["entities"]["source_ip"]
    assert d["context_summary"]["findings"][0]["technique_id"] == "T1078"


@needs_deps
def test_bat_dau_lai_xoa_ngu_canh_nhung_giu_lich_su(client, session_headers):
    d1 = _chat(client, session_headers)
    session = d1["session_id"]
    client.post(f"/api/runs/{d1['run_id']}/approve", headers=session_headers["acme"], json={})

    r = client.delete(f"/api/sessions/{session}/context", headers=session_headers["acme"])
    assert r.status_code == 200 and r.json()["context_cleared"] is True

    d = client.get(f"/api/sessions/{session}", headers=session_headers["acme"]).json()
    assert d["turns"], "lịch sử các lượt phải CÒN"
    assert not d["context_summary"]["entities"], "ngữ cảnh phải RỖNG"


@needs_deps
def test_phien_cua_khach_hang_khac_khong_thay_duoc(client, session_headers):
    session = _chat(client, session_headers)["session_id"]
    assert client.get(f"/api/sessions/{session}",
                      headers=session_headers["globex"]).status_code == 404


# ══════════════════════════════════════════════════════════════════════
# Đường xem log thô — chỉ con người (mục 8C)
# ══════════════════════════════════════════════════════════════════════

@needs_deps
def test_dao_sau_ra_dong_tho_nhung_khong_vao_ngu_canh(client, session_headers):
    """Ranh giới của cả đề tài: dòng log thô tới TRÌNH DUYỆT chuyên viên thì
    được, tới MÔ HÌNH NGÔN NGỮ thì không."""
    d1 = _chat(client, session_headers)
    session, run_id = d1["session_id"], d1["run_id"]
    client.post(f"/api/runs/{run_id}/approve", headers=session_headers["acme"], json={})

    row = client.get(f"/api/runs/{run_id}", headers=session_headers["acme"]).json()["result"]["rows"][0]
    r = client.post(f"/api/runs/{run_id}/drilldown", headers=session_headers["acme"],
                    json={"row": {"source_ip": row[0], "host_name": row[1]},
                          "limit": 10})
    assert r.status_code == 200, r.text
    dd = r.json()
    assert dd["items"], "phải ra được dòng log thật"
    assert "message" in dd["items"][0], "con người ĐƯỢC xem nguyên văn"
    assert dd["sql"], "và xem được câu lệnh đã chạy"

    # Nhưng không một mẩu nào của nó đi vào ngữ cảnh hội thoại.
    ctx = client.get(f"/api/sessions/{session}",
                     headers=session_headers["acme"]).json()["context_summary"]
    blob = json.dumps(ctx, ensure_ascii=False)
    assert dd["items"][0]["message"][:40] not in blob
    assert "raw_source" not in blob


@needs_deps
def test_dao_sau_cua_khach_hang_khac_bi_chan(client, session_headers):
    run_id = _chat(client, session_headers)["run_id"]
    r = client.post(f"/api/runs/{run_id}/drilldown", headers=session_headers["globex"],
                    json={"row": {}})
    assert r.status_code == 404


# ══════════════════════════════════════════════════════════════════════
# Danh mục, trạng thái
# ══════════════════════════════════════════════════════════════════════

def test_danh_muc_cot_khong_lo_cot_quan_tri():
    """AI thấy 50 cột trong 57; `tenant_id` và các cột meta không có ở đây."""
    from app.main import app
    d = TestClient(app).get("/api/schema").json()
    names = {c["name"] for c in d["columns"]}
    assert "user_name" in names and "source_ip" in names
    for hidden in ("tenant_id", "raw_source", "extra_fields", "ingested_at"):
        assert hidden not in names, f"{hidden} không được lộ cho AI"


def test_badge_model_lay_tu_api_khong_ghi_cung():
    """Badge trong `app-shell.jsx` đang ghi cứng 'Qwen 2.5-3B'; nó phải hỏi
    API. Ở đây chỉ khẳng định điểm cuối TRẢ LỜI THEO CẤU HÌNH — kể cả khi chưa
    cấu hình LLM thì nó cũng phải nói rõ là chưa, chứ không bịa ra một tên."""
    from app.main import app
    d = TestClient(app).get("/api/meta/provider").json()
    assert set(d) >= {"available", "provider", "model"}
    if d["available"]:
        assert d["provider"] and d["model"]
    else:
        assert d["provider"] is None and d["error"]


def test_health_khong_doi_token():
    from app.main import app
    assert TestClient(app).get("/health").json()["status"] == "ok"


@needs_deps
def test_moc_thoi_gian_neo_theo_du_lieu(client, session_headers):
    """Dữ liệu là log LỊCH SỬ, nên 'bây giờ' phải là sự kiện mới nhất trong
    bảng chứ không phải giờ máy tính — nếu không, mọi câu hỏi '24 giờ qua'
    đều trả về rỗng (mục 4.4)."""
    d = client.get("/api/meta/time-bounds", headers=session_headers["acme"]).json()
    assert d["available"] is True
    assert d["time_anchor_mode"] == "data_max"
    assert d["event_count"] > 0


# ══════════════════════════════════════════════════════════════════════
# Hợp đồng với giao diện
# ══════════════════════════════════════════════════════════════════════
# Giao diện đọc đúng những khoá này. Đổi tên một khoá ở backend mà không đổi
# bên kia thì giao diện hiện `undefined` — im lặng, không lỗi, và chỉ phát
# hiện ra khi có người nhìn vào màn hình. Test này biến cái đó thành lỗi đỏ.

@needs_deps
def test_hop_dong_voi_giao_dien_luot_cho_duyet(client, session_headers):
    d = _chat(client, session_headers)
    for k in ("run_id", "session_id", "turn_index", "status", "prompt",
              "sql", "guardrail", "plan", "steps", "tool_calls", "llm",
              "error", "context_used", "reject_reason"):
        assert k in d, f"thiếu khoá '{k}' — giao diện đọc khoá này"

    for c in d["guardrail"]["checks"]:
        assert set(c) >= {"layer", "rule", "verdict"}
    assert "ir" in d["plan"]
    assert "explanation" in d["plan"]["ir"]
    for s in d["steps"]:
        assert set(s) >= {"seq", "node", "ok", "duration_ms"}


@needs_deps
def test_hop_dong_voi_giao_dien_luot_da_xong(client, session_headers):
    run_id = _chat(client, session_headers)["run_id"]
    client.post(f"/api/runs/{run_id}/approve", headers=session_headers["acme"], json={})
    d = client.get(f"/api/runs/{run_id}", headers=session_headers["acme"]).json()

    assert set(d["result"]) >= {"columns", "rows", "row_count",
                                "aggregate_only_verified"}
    # Biểu đồ phải đúng hình dạng Recharts ăn TRỰC TIẾP — không để giao diện
    # phải tự ghép lại, vì đó là chỗ dễ lệch tên cột mà không ai phát hiện.
    assert set(d["chart"]) >= {"type", "xKey", "yKeys", "title", "data"}
    assert isinstance(d["chart"]["data"], list)
    for point in d["chart"]["data"]:
        assert d["chart"]["xKey"] in point

    a = d["assessment"]
    assert set(a) >= {"technique_id", "technique_name", "confidence",
                      "severity", "evidence", "recommended_actions"}
    assert set(d["evidence_verification"]) >= {"total", "unverified", "rate"}


@needs_deps
def test_hop_dong_dao_sau_tra_ve_object(client, session_headers):
    """`items` phải là danh sách OBJECT, không phải mảng — giao diện đọc
    `ev.message`, `ev.timestamp`… chứ không đọc theo chỉ số cột."""
    d1 = _chat(client, session_headers)
    run_id = d1["run_id"]
    client.post(f"/api/runs/{run_id}/approve", headers=session_headers["acme"], json={})
    row = client.get(f"/api/runs/{run_id}", headers=session_headers["acme"]).json()["result"]["rows"][0]

    dd = client.post(f"/api/runs/{run_id}/drilldown", headers=session_headers["acme"],
                     json={"row": {"source_ip": row[0], "host_name": row[1]},
                           "limit": 5}).json()
    assert set(dd) >= {"sql", "columns", "items", "row_count"}
    assert isinstance(dd["items"][0], dict)
    for k in ("event_id", "timestamp", "host_name", "user_name",
              "event_outcome", "source_ip", "message"):
        assert k in dd["items"][0], f"giao diện đào sâu đọc '{k}'"


@needs_deps
def test_hop_dong_luot_bi_tu_choi(client, session_headers):
    run_id = _chat(client, session_headers)["run_id"]
    client.post(f"/api/runs/{run_id}/reject", headers=session_headers["acme"],
                json={"reason": "khoảng thời gian sai"})
    d = client.get(f"/api/runs/{run_id}", headers=session_headers["acme"]).json()
    assert d["status"] == "rejected"
    assert d["reject_reason"] == "khoảng thời gian sai", \
        "ĐÃ VẤP: public() từng không trả reject_reason, giao diện hiện trống"


# ══════════════════════════════════════════════════════════════════════
# Không được quay lại dữ liệu giả
# ══════════════════════════════════════════════════════════════════════

def test_khong_con_file_du_lieu_gia():
    """`mock-data.js` đã bị XOÁ, không phải để lại đó.

    Còn file thì còn người import lại, và màn hình sẽ âm thầm quay về số bịa —
    đúng kiểu lỗi im lặng mà dự án này đã vấp ba lần.
    """
    import pathlib
    fe = pathlib.Path(__file__).resolve().parents[1] / "frontend" / "src"
    assert not (fe / "lib" / "mock-data.js").exists(), \
        "mock-data.js đã quay lại — xoá nó đi"


def test_khong_file_nao_import_du_lieu_gia():
    import pathlib
    import re

    fe = pathlib.Path(__file__).resolve().parents[1] / "frontend" / "src"
    if not fe.exists():
        import pytest
        pytest.skip("không có thư mục frontend")

    xau = []
    for f in list(fe.rglob("*.jsx")) + list(fe.rglob("*.js")):
        for i, line in enumerate(f.read_text(encoding="utf-8").splitlines(), 1):
            # Chỉ bắt IMPORT thật, bỏ qua chú thích nhắc tới tên file.
            if re.search(r"""^\s*import\b.*["']@?/?.*mock-data""", line):
                xau.append(f"{f.name}:{i}")
    assert not xau, f"còn import dữ liệu giả: {xau}"


@needs_deps
def test_dashboard_tra_so_lieu_that(client, session_headers):
    """Ba màn hình từng chạy số bịa nay phải đọc từ cơ sở dữ liệu thật."""
    s = client.get("/api/dashboard/summary?hours=24", headers=session_headers["acme"]).json()
    assert s["total_events"] > 0
    assert s["distinct_ips"] > 0
    # Neo theo sự kiện mới nhất, không phải giờ máy tính — dữ liệu là log
    # lịch sử nên tính theo giờ thật thì mọi thẻ đều bằng 0.
    assert s["anchored_to"]

    assert client.get("/api/dashboard/timeline?bucket=1h",
                      headers=session_headers["acme"]).json()["items"]
    assert client.get("/api/dashboard/distribution?by=event_category",
                      headers=session_headers["acme"]).json()["items"]
    assert client.get("/api/dashboard/top?field=source_ip",
                      headers=session_headers["acme"]).json()["items"]
    assert client.get("/api/dashboard/recent?limit=5",
                      headers=session_headers["acme"]).json()["items"]


@needs_deps
def test_dashboard_chi_nhan_cot_trong_danh_sach(client, session_headers):
    """Không nhận tên cột tuỳ ý — nếu không thì đây là một đường sinh SQL tự do."""
    assert client.get("/api/dashboard/top?field=message",
                      headers=session_headers["acme"]).status_code == 400
    assert client.get("/api/dashboard/distribution?by=raw_source",
                      headers=session_headers["acme"]).status_code == 400


@needs_deps
def test_dashboard_cach_ly_khach_hang(client, session_headers):
    a = client.get("/api/dashboard/summary", headers=session_headers["acme"]).json()
    g = client.get("/api/dashboard/summary", headers=session_headers["globex"]).json()
    assert a["total_events"] != g["total_events"], \
        "hai khách hàng phải thấy số khác nhau"


@needs_deps
def test_nguon_du_lieu_va_lich_su_nap(client, session_headers):
    """Bộ nạp phải GHI LẠI việc nó vừa làm, không thì giao diện không có gì
    để liệt kê và phải bịa."""
    src = client.get("/api/sources", headers=session_headers["acme"]).json()["items"]
    assert src, "chưa có nguồn nào — chạy `python -m app.data.load --all`"
    assert all(s["event_count"] > 0 for s in src)
    assert all(s["rule_version"] for s in src), "thiếu phiên bản quy tắc ánh xạ"

    jobs = client.get("/api/ingest/jobs", headers=session_headers["acme"]).json()["items"]
    assert jobs
    assert all(j["quality_total"] > 0 for j in jobs), \
        "phải lưu cả kết quả kiểm chất lượng, không chỉ số dòng"


@needs_deps
def test_chon_nguon_thi_loc_dung_nguon_do(client, session_headers):
    """Bộ lọc nguồn do BỘ DỊCH chèn, không phải do tác tử tự đặt."""
    d = client.post("/api/chat", headers=session_headers["acme"],
                    json={"prompt": "IP nào đăng nhập hỏng nhiều nhất?",
                          "source_systems": ["sshd_auth"]})
    assert d.status_code == 200, d.text
    assert "source_system IN ('sshd_auth')" in d.json()["sql"]


@needs_deps
def test_khong_chon_duoc_nguon_cua_khach_hang_khac(client, session_headers):
    """`winsec_logon` là nguồn của globex — acme không được dùng."""
    r = client.post("/api/chat", headers=session_headers["acme"],
                    json={"prompt": "x", "source_systems": ["winsec_logon"]})
    assert r.status_code == 400
    assert "không có nguồn dữ liệu" in r.text


# ══════════════════════════════════════════════════════════════════════
# Xác thực và danh mục giá trị (nhóm A và E)
# ══════════════════════════════════════════════════════════════════════

@needs_deps
def test_me_tra_ca_ten_khach_hang(client, session_headers):
    d = client.get("/api/auth/me", headers=session_headers["acme"]).json()
    assert d["email"] == "analyst@acme.vn"
    assert d["tenant_name"], "giao diện hiện tên khách hàng, không hiện mã"


@needs_deps
def test_danh_muc_gia_tri_dung_chung_hang_rao_voi_tac_tu(client, session_headers):
    """Con người và tác tử phải theo CÙNG một luật ở đây.

    Nếu hai đường có hai luật khác nhau thì luật lỏng hơn mới là luật thật,
    và lúc đó lớp kiểm duyệt chỉ còn là trang trí.
    """
    ok = client.get("/api/schema/values?column=event_category", headers=session_headers["acme"])
    assert ok.status_code == 200
    assert ok.json()["items"]

    # Cột văn bản: mỗi dòng một giá trị, liệt kê nó CHÍNH LÀ trả hết dữ liệu.
    for cot in ("message", "url_path", "process_command_line"):
        r = client.get(f"/api/schema/values?column={cot}", headers=session_headers["acme"])
        assert r.status_code == 400, f"cột văn bản '{cot}' phải bị từ chối"

    assert client.get("/api/schema/values?column=khong_co_cot_nay",
                      headers=session_headers["acme"]).status_code == 400


def test_health_bao_so_endpoint():
    """ĐÃ VẤP — một lỗi vận hành mất rất nhiều thời gian mới nhìn ra.

    Trên Windows, `uvicorn --reload` đẻ tiến trình con bằng multiprocessing.
    Dừng tiến trình CHA thì CON sống sót và vẫn giữ socket cổng 8000. Lần chạy
    sau, server mới bind được nhưng mọi yêu cầu vẫn tới tiến trình CŨ — nên
    giao diện nhận 404 ở các điểm cuối vừa thêm, còn log của server mới thì
    sạch bong vì nó không nhận được gì.

    `/health` báo số điểm cuối để so sánh được ngay.
    """
    from app.main import app
    c = TestClient(app)
    d = c.get("/health").json()
    assert d["status"] == "ok"
    assert d["endpoints"] >= 25, "thiếu điểm cuối — có router nào chưa đăng ký?"
    assert d["started_at"]


# ══════════════════════════════════════════════════════════════════════
# Người dùng chọn mô hình — khoá vẫn ở .env
# ══════════════════════════════════════════════════════════════════════

def test_danh_muc_provider_khong_lo_khoa(client):
    """Endpoint danh mục nói ĐÃ CÓ KHOÁ hay CHƯA, không bao giờ nói khoá là gì.

    Một endpoint tiện tay trả cả khoá ra cho giao diện là cách làm rò rỉ khoá
    phổ biến nhất, và nó không bao giờ báo lỗi.
    """
    from app.config import settings

    r = client.get("/api/meta/providers")
    assert r.status_code == 200
    items = r.json()["items"]
    assert len(items) >= 6

    than = r.text
    for k in (settings.llm_api_key, settings.deepseek_api_key,
              settings.openai_api_key, settings.gemini_api_key):
        if k:
            assert k not in than, "KHOÁ BỊ LỘ RA GIAO DIỆN"
    for it in items:
        assert "api_key" not in it and "key" not in it
        assert isinstance(it["available"], bool)


def test_provider_chay_tren_may_khong_can_khoa(client):
    """`local` không phải nhãn trang trí: chỉ khi nó đúng thì câu 'dữ liệu
    không rời khỏi hệ thống' mới đúng. `ollama_cloud` KHÔNG phải local."""
    items = {x["kind"]: x for x in client.get("/api/meta/providers").json()["items"]}
    assert items["ollama"]["local"] is True
    assert items["ollama"]["available"] is True     # local thì luôn dùng được
    assert items["ollama_cloud"]["local"] is False  # chạy trên máy chủ Ollama


@needs_deps
def test_chon_provider_la_khong_biet_thi_bao_loi_doc_duoc(client, session_headers):
    r = client.post("/api/chat", headers=session_headers["acme"],
                    json={"prompt": "thử", "llm_provider": "khong_ton_tai"})
    assert r.status_code == 400
    assert "Chọn lại" in r.json()["detail"]


@needs_deps
def test_khong_nhap_duoc_khoa_tu_giao_dien(client, session_headers):
    """Khoá là bí mật của TỔ CHỨC, không phải của người dùng. `extra=forbid`
    biến điều đó thành một ràng buộc chứ không phải một lời dặn."""
    r = client.post("/api/chat", headers=session_headers["acme"],
                    json={"prompt": "thử", "llm_api_key": "sk-doc-trom"})
    assert r.status_code == 422


def test_khoa_khong_dung_cheo_giua_cac_nha_cung_cap():
    """LLM_API_KEY chỉ dùng cho nhà cung cấp đang đặt trong LLM_PROVIDER.

    Nếu không có luật này thì chọn Gemini trong khi .env chỉ có khoá DeepSeek
    sẽ GỬI KHOÁ DEEPSEEK SANG GOOGLE — vừa chắc chắn hỏng, vừa là rò rỉ khoá
    sang bên thứ ba.
    """
    from app.config import Settings

    # `_env_file=None`: KHÔNG đọc .env thật. Nếu đọc thì test đo môi trường
    # của máy đang chạy chứ không đo logic — và nó sẽ đỏ/xanh tuỳ máy.
    cfg = Settings(_env_file=None, llm_provider="deepseek",
                   llm_api_key="sk-" + "d" * 32)
    assert cfg.key_for("deepseek") == "sk-" + "d" * 32
    assert cfg.key_for("gemini") is None
    assert cfg.key_for("openai") is None
    assert cfg.key_for("ollama") is None      # chạy trên máy, không cần khoá

    cfg2 = Settings(_env_file=None, llm_provider="deepseek",
                    llm_api_key="sk-" + "d" * 32,
                    gemini_api_key="g" * 30)
    assert cfg2.key_for("gemini") == "g" * 30


def test_nguoi_dung_khong_tro_duoc_he_thong_sang_may_chu_la():
    """Cho nhập base_url là mở đường SSRF: người dùng trỏ hệ thống sang máy
    chủ của họ và đọc được mọi prompt, trong đó có danh mục cột và số liệu
    tổng hợp. `base_url` luôn lấy từ danh sách cứng trong registry."""
    from app.api.routes_chat import ChatRequest

    with pytest.raises(Exception):
        ChatRequest(prompt="x", llm_base_url="http://ke-tan-cong/v1")


def test_chon_provider_khac_thi_khong_muon_base_url_cua_provider_mac_dinh():
    """Người dùng chọn Gemini mà hệ thống vẫn lấy base_url của Ollama trong
    .env thì gọi thẳng vào máy sai — im lặng và rất khó lần ra."""
    from app.config import Settings
    from app.llm.registry import KNOWN_BASE_URLS, build_provider

    cfg = Settings(_env_file=None, llm_provider="ollama",
                   llm_base_url="http://127.0.0.1:11434/v1",
                   gemini_api_key="k" * 30)
    p = build_provider(cfg=cfg, kind="gemini", model="gemini-2.0-flash")
    assert p.base_url == KNOWN_BASE_URLS["gemini"]

    # Còn nhà cung cấp MẶC ĐỊNH thì vẫn tôn trọng base_url trong .env —
    # đó là cách trỏ sang một máy Ollama hoặc vLLM khác trong mạng nội bộ.
    p2 = build_provider(cfg=cfg, kind="ollama", model="qwen2.5:7b-instruct")
    assert p2.base_url == "http://127.0.0.1:11434/v1"


def test_api_liet_ke_model_kem_available(client):
    """`GET /api/meta/models` — danh sách phẳng từng model, mỗi model có
    `available` nói nó bật được chưa."""
    r = client.get("/api/meta/models")
    assert r.status_code == 200
    d = r.json()
    assert d["total"] == len(d["items"]) >= 10
    assert d["available_count"] == sum(1 for x in d["items"] if x["available"])

    for it in d["items"]:
        assert set(it) >= {"id", "provider", "model", "label", "available",
                           "reason", "admin_hint", "local", "is_default"}
        assert it["id"] == f"{it['provider']}:{it['model']}"
        # Bật được thì không có lý do; chưa bật thì PHẢI có lý do đọc được.
        assert bool(it["reason"]) is not it["available"]

    # Model chạy trên máy luôn dùng được — không cần khoá.
    tren_may = [x for x in d["items"] if x["local"]]
    assert tren_may and all(x["available"] for x in tren_may)


@needs_deps
def test_ly_do_viet_cho_chuyen_vien_khong_phai_cho_nguoi_van_hanh(client, session_headers, monkeypatch):
    """Người dùng hệ thống này là chuyên viên SOC. Họ không biết `.env` là gì
    và cũng không sửa được nó.

    Bảo họ "thêm DEEPSEEK_API_KEY vào .env" là đẩy một việc không phải của họ
    sang cho họ, bằng một thuật ngữ họ không có ngữ cảnh để hiểu. Tên biến vẫn
    có, nhưng ở `admin_hint` — dành cho người vận hành.
    """
    from app.config import Settings

    monkeypatch.setattr(Settings, "key_for", lambda self, kind: None)
    d = client.get("/api/meta/models").json()
    chua_bat = [x for x in d["items"] if not x["available"]]

    for it in chua_bat:
        assert ".env" not in it["reason"], "lý do cho chuyên viên không được nhắc .env"
        assert "API_KEY" not in it["reason"]
        assert it["admin_hint"].endswith("_API_KEY")   # phần này cho vận hành

    # Model OpenAI xuất hiện trong danh mục và phải được nhận diện khi chọn.
    model = next(item for item in chua_bat if item["provider"] == "openai")
    r = client.post("/api/chat", headers=session_headers["acme"],
                    json={"prompt": "thử", "llm_provider": model["provider"],
                          "llm_model": model["model"]})
    assert r.status_code == 400
    assert ".env" not in r.json()["detail"]
    assert "quản trị" in r.json()["detail"]


def test_gia_tri_mau_trong_env_khong_tinh_la_da_co_khoa():
    """ĐÃ VẤP: `.env` chép từ `.env.example` nên mang theo nguyên `sk-...`,
    `...`, `gsk_...`. Hệ thống đếm chúng là "đã có khoá" và báo MỌI nhà cung
    cấp đều dùng được — rồi hỏng lúc gọi thật, với thông báo lỗi của bên thứ
    ba chẳng liên quan gì tới nguyên nhân.

    Báo `available: true` rồi hỏng lúc gọi còn TỆ HƠN báo thẳng là chưa có
    khoá: cái sau là một câu hành động được, cái trước là một cái bẫy.
    """
    from app.config import Settings, la_kho_trong

    for mau in ("", "   ", "sk-...", "...", "<khoa-cua-ban>", "changeme",
                "gsk_...", "sk-ant-...", "xxx"):
        assert la_kho_trong(mau), f"{mau!r} phải bị coi là chưa điền"

    # Khoá thật thì không bị nhận nhầm. Khoá ngắn nhất trong các nhà cung cấp
    # đang hỗ trợ là DeepSeek `sk-` + 32 ký tự = 35.
    that = "sk-" + "a" * 32
    assert not la_kho_trong(that)

    cfg = Settings(_env_file=None, llm_provider="deepseek",
                   deepseek_api_key="sk-...", llm_api_key="sk-...")
    assert cfg.key_for("deepseek") is None, "giá trị mẫu không phải khoá"
    cfg2 = Settings(_env_file=None, llm_provider="deepseek",
                    deepseek_api_key=that)
    assert cfg2.key_for("deepseek") == that
