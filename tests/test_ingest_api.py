"""Khách hàng tự nạp dữ liệu — ba bước và hai cái bẫy đã vấp.

    POSTGRES_PORT=15432 CLICKHOUSE_PORT=18456 uv run pytest tests/test_ingest_api.py
"""

from __future__ import annotations

import io

import pytest
from fastapi.testclient import TestClient


# Định dạng log CHƯA TỪNG có trong hệ thống — đó mới là phép thử thật cho câu
# "khách hàng tự nạp nguồn của mình được không".
VPN_LOG = (
    "2026-03-07T03:20:11Z level=warn vpn_gw=vpn-01 user=tnguyen "
    "src=203.0.113.45 action=auth result=fail reason=bad_credentials tunnel=ssl\n"
    "2026-03-07T03:20:19Z level=warn vpn_gw=vpn-01 user=pham "
    "src=203.0.113.45 action=auth result=fail reason=unknown_user tunnel=ssl\n"
    "2026-03-07T03:21:02Z level=info vpn_gw=vpn-01 user=tnguyen "
    "src=203.0.113.45 action=auth result=ok reason=- tunnel=ssl\n"
)

# Quy tắc viết theo cú pháp NGẮN như tài liệu mô tả — `transform: lower` không
# phải `[lower]`, `when: "..."` không phải `{field:..., op:...}`, và `- else:`.
YAML_NGAN = r"""
id: vpn_test
version: 1
display_name: "VPN test"
observer: {vendor: T, product: vpn, type: network}
parse:
  format: text
  patterns:
    - name: vpn_kv
      regex: '^(?P<ts>\S+) level=(?P<lv>\w+) vpn_gw=(?P<gw>\S+) user=(?P<user>\S+) src=(?P<src>\S+) action=(?P<act>\w+) result=(?P<res>\w+) reason=(?P<rs>\S+) tunnel=(?P<tn>\S+)'
  on_no_match: keep_unparsed
map:
  timestamp: {from: ts, parse: iso8601}
  host_name: {from: gw, transform: lower}
  user_name: {from: user, transform: lower}
  source_ip: {from: src}
  message:   {from: _raw}
  event_category: {const: authentication}
  event_action:   {const: logon}
  event_outcome:
    from: res
    lookup: {fail: failure, ok: success}
    default: unknown
  auth_failure_reason:
    rules:
      - when: "rs == 'unknown_user'"
        then: unknown_user
      - when: "rs == 'bad_credentials'"
        then: bad_password
      - else: ''
extra_fields: {mode: rest, prefix: "vpn."}
event_id:
  strategy: hash
  fields: [timestamp, host_name, user_name, source_ip, event_action]
quality:
  - {check: parse_rate, threshold: 0.9, severity: error}
"""


def _deps_ok() -> bool:
    try:
        from app.db.engine import ping
        from app.query.executor import data_max_timestamp
        data_max_timestamp("acme", port=18456)
        return ping()
    except Exception:  # noqa: BLE001
        return False


needs_deps = pytest.mark.skipif(not _deps_ok(),
                                reason="cần ClickHouse (18456) + PostgreSQL")


@pytest.fixture
def client():
    from app.main import app
    return TestClient(app)


# Nguồn mà bộ test này nạp vào. Gom thành hằng số vì phần dọn ở dưới phải
# khớp chính xác — dọn nhầm tên là xoá dữ liệu thật.
NGUON_TEST = ("vpn_test", "thu_bang", "toi_gian", "x_test", "mau_chung")
MAU_TEST = ("mau_thu_nghiem", "mau_hong")


@pytest.fixture(scope="module", autouse=True)
def don_sau_khi_chay():
    """Bộ test này nạp dữ liệu THẬT vào PostgreSQL và ClickHouse, nên nó phải
    tự dọn.

    ĐÃ VẤP ở `verify_postgres.py`: một script kiểm chứng dùng đúng tên nguồn
    thật (`sshd_auth`), và phần dọn của nó xoá luôn nguồn thật lẫn quy tắc ánh
    xạ thật. Nên ở đây chỉ dọn đúng những tên trong `NGUON_TEST`, không bao giờ
    dọn theo kiểu "xoá hết những gì mới tạo".
    """
    yield
    if not _deps_ok():
        return
    try:
        from app.data.pipeline import admin_client
        from app.db import engine

        ch = admin_client()
        for key in NGUON_TEST:
            for bang in ("soc_unified_events", "event_raw"):
                ch.command(f"ALTER TABLE soc.{bang} DELETE "
                           f"WHERE source_system = '{key}'")
        ids = [r["id"] for r in engine.fetch_all(
            "SELECT id FROM data_sources WHERE source_key = ANY(%s)",
            (list(NGUON_TEST),))]
        if ids:
            # dq_results -> ingest_jobs -> {mapping_rules, collectors} -> data_sources
            engine.execute("DELETE FROM dq_results WHERE job_id IN "
                           "(SELECT id FROM ingest_jobs WHERE source_id = ANY(%s))",
                           (ids,))
            engine.execute("DELETE FROM ingest_jobs WHERE source_id = ANY(%s)", (ids,))
            engine.execute("DELETE FROM collectors WHERE source_id = ANY(%s)", (ids,))
            engine.execute("DELETE FROM mapping_rules WHERE source_id = ANY(%s)", (ids,))
            engine.execute("DELETE FROM data_sources WHERE id = ANY(%s)", (ids,))
        engine.execute("DELETE FROM mapping_templates "
                       "WHERE builtin = false AND template_key = ANY(%s)",
                       (list(MAU_TEST),))
    except Exception as e:  # noqa: BLE001
        # Dọn hỏng thì cảnh báo, đừng làm cả bộ test báo đỏ.
        print(f"\n[canh bao] khong don duoc du lieu test: {str(e)[:120]}")


def _upload(c, session_headers, name="vpn.log", text=VPN_LOG, account="acme_lead"):
    return c.post("/api/ingest/analyze", headers=session_headers[account],
                  files={"file": (name, io.BytesIO(text.encode()), "text/plain")},
                  data={"source_key": "vpn_test"})


# ══════════════════════════════════════════════════════════════════════
# Cú pháp ngắn — để khách hàng viết được quy tắc ĐẦU TIÊN
# ══════════════════════════════════════════════════════════════════════

def test_dieu_kien_dang_ngan_khong_dung_eval():
    """Tài liệu mô tả `when: "x == 'y'"` nhưng mô hình chỉ nhận Condition có
    cấu trúc — nên khách viết theo tài liệu là hỏng ngay quy tắc đầu tiên.

    Nay nhận cả hai. Dạng ngắn được DỊCH sang cấu trúc bằng một bộ tách nhỏ,
    KHÔNG qua `eval` — nên quy tắc do khách hàng viết vẫn không chạy được mã
    tuỳ ý, dù họ viết gì vào đó.
    """
    from app.data.mapping.spec import parse_condition

    assert parse_condition("res == 'fail'") == {
        "field": "res", "op": "eq", "value": "fail"}
    # `x != ''` là "có giá trị" — phép riêng, KHÔNG nhận `value`.
    assert parse_condition("invalid != ''") == {
        "field": "invalid", "op": "not_empty"}
    assert parse_condition("path contains admin")["op"] == "contains"
    assert parse_condition("code in ['401','403']")["value"] == ["401", "403"]

    with pytest.raises(ValueError, match="khong hieu dieu kien"):
        parse_condition("rác rưởi")


def test_transform_va_else_dang_ngan():
    from app.data.mapping.spec import FieldSpec, Rule

    assert FieldSpec.model_validate(
        {"from": "x", "transform": "lower"}).transform == ["lower"]
    r = Rule.model_validate({"else": "khong_ro"})
    assert r.when is None and r.then == "khong_ro"


def test_bay_verbose_bao_loi_ro_thay_vi_boc_0_phan_tram():
    r"""ĐÃ VẤP — regex thử riêng thì khớp, cho vào hệ thống thì 0%.

    Bộ máy biên dịch regex với `re.VERBOSE` để quy tắc viết nhiều dòng cho dễ
    đọc. Nhưng VERBOSE **bỏ qua mọi dấu cách**, nên một regex viết bình thường
    không khớp dòng nào — và báo cáo chỉ nói "bóc được 0%", không nói vì sao.
    """
    from app.data.mapping.spec import PatternSpec

    # Một dòng: dấu cách có nghĩa, biên dịch KHÔNG verbose.
    p1 = PatternSpec(name="a", regex=r"^(?P<x>\S+) y=(?P<y>\w+)")
    assert p1.dung_verbose is False

    # Nhiều dòng KÈM dấu cách thật -> báo lỗi ngay, kèm hướng dẫn.
    with pytest.raises(ValueError, match="DAU CACH bi bo qua"):
        PatternSpec(name="b", regex="^(?P<x>\\S+) y=\n   (?P<y>\\w+)")

    # Nhiều dòng dùng `\s` -> hợp lệ, vẫn VERBOSE như các quy tắc sẵn có.
    p3 = PatternSpec(name="c", regex="^(?P<x>\\S+)\\s+y=\n   (?P<y>\\w+)")
    assert p3.dung_verbose is True


def test_quy_tac_san_co_van_chay():
    """Đổi cách bật VERBOSE không được làm hỏng 4 nguồn đang dùng."""
    import pathlib

    from app.data.mapping import spec

    files = sorted(pathlib.Path("mappings/sources").glob("*.yaml"))
    assert len(files) >= 4
    for f in files:
        spec.load(f)          # ném lỗi nếu quy tắc không hợp lệ


# ══════════════════════════════════════════════════════════════════════
# Ba bước
# ══════════════════════════════════════════════════════════════════════

@needs_deps
def test_buoc1_tu_do_dinh_dang_va_soan_quy_tac_nhap(client, session_headers):
    d = _upload(client, session_headers).json()
    assert d["format"] == "text"
    assert d["line_count"] == 3
    # Không cần đoán đúng hết — chỉ cần đoán được những cột chịu lực.
    goi_y = {f["name"]: f["suggested_column"] for f in d["fields"]}
    assert goi_y.get("ts") == "timestamp"
    assert goi_y.get("user") == "user_name"
    assert goi_y.get("src") == "source_ip"
    # Có quy tắc nháp để sửa, không bắt ai viết YAML từ số không.
    assert "id: vpn_test" in d["draft_yaml"]
    assert d["sample_text"]


@needs_deps
def test_buoc2_chay_thu_khong_ghi_gi(client, session_headers):
    d = _upload(client, session_headers).json()
    r = client.post("/api/ingest/dry-run", headers=session_headers["acme_lead"],
                    json={"yaml": YAML_NGAN,
                          "sample_text": d["sample_text"]}).json()
    assert r["ok"] is True
    assert r["rows_out"] == 3
    assert r["parse_rate"] == 1.0
    assert all(q["passed"] for q in r["quality"])
    # Xem trước phải là dữ liệu ĐÃ ánh xạ, không phải dòng thô.
    p = r["preview"][0]
    assert p["user_name"] == "tnguyen"
    assert p["event_outcome"] == "failure"
    assert p["auth_failure_reason"] == "bad_password"


@needs_deps
def test_buoc3_nap_that_va_nap_lai_thi_ghi_de(client, session_headers):
    r = client.post("/api/ingest/commit", headers=session_headers["acme_lead"],
                    files={"file": ("vpn.log", io.BytesIO(VPN_LOG.encode()),
                                    "text/plain")},
                    data={"yaml": YAML_NGAN})
    assert r.status_code == 200, r.text
    assert r.json()["rows_out"] == 3

    src = {s["source_key"]: s for s in
           client.get("/api/sources", headers=session_headers["acme"]).json()["items"]}
    assert "vpn_test" in src, "nguồn vừa nạp phải hiện ra ở danh sách nguồn"

    # Nạp lại phải GHI ĐÈ, không cộng dồn — nhờ xoá phân vùng trước khi ghi.
    client.post("/api/ingest/commit", headers=session_headers["acme_lead"],
                files={"file": ("vpn.log", io.BytesIO(VPN_LOG.encode()),
                                "text/plain")},
                data={"yaml": YAML_NGAN})
    src2 = {s["source_key"]: s for s in
            client.get("/api/sources", headers=session_headers["acme"]).json()["items"]}
    assert src2["vpn_test"]["event_count"] == src["vpn_test"]["event_count"]


@needs_deps
def test_nap_lai_khong_nhan_ban_o_CA_HAI_bang(client, session_headers):
    """ĐÃ VẤP: phép thử ở trên chỉ đếm `soc_unified_events` — đúng cái bảng
    vốn đã idempotent. `event_raw` thì KHÔNG nằm trong vòng xoá phân vùng, nên
    mỗi lần nạp lại nó cộng thêm một bộ đầy đủ. Năm lần nạp ra năm bản của
    cùng một `event_id`, không một lỗi nào được ném ra.

    Bài học đúng cái đã ghi trong tài liệu: phép thử nhìn vào tầng đã đúng thì
    không thấy tầng đang sai. Nay đếm CẢ HAI, và đếm bằng `uniqExact` để phân
    biệt "nhân bản" với "có nhiều dữ liệu".
    """
    from app.data.pipeline import admin_client

    for _ in range(2):
        client.post("/api/ingest/commit", headers=session_headers["acme_lead"],
                    files={"file": ("vpn.log", io.BytesIO(VPN_LOG.encode()),
                                    "text/plain")},
                    data={"yaml": YAML_NGAN})

    ch = admin_client()
    for bang in ("soc_unified_events", "event_raw"):
        tong, rieng = ch.query(
            f"SELECT count(), uniqExact(event_id) FROM soc.{bang} "
            "WHERE source_system = 'vpn_test'").result_rows[0]
        assert tong == rieng, (
            f"soc.{bang} có {tong} dòng nhưng chỉ {rieng} event_id khác nhau "
            f"— nạp lại đang nhân bản")
        assert rieng == 3


@needs_deps
def test_quy_tac_hong_bao_loi_doc_duoc(client, session_headers):
    r = client.post("/api/ingest/dry-run", headers=session_headers["acme_lead"],
                    json={"yaml": "id: x\nkhong_phai_khoa: 1",
                          "sample_text": VPN_LOG})
    assert r.status_code == 400
    assert "Quy tắc" in r.text or "không hợp lệ" in r.text


@needs_deps
def test_id_nguon_phai_sach(client, session_headers):
    """`id` thành giá trị cột `source_system` và lọt vào chuỗi phân vùng
    ClickHouse — nơi nó được ghép thành câu lệnh."""
    bad = YAML_NGAN.replace("id: vpn_test", 'id: "x\'; DROP TABLE soc.x--"')
    r = client.post("/api/ingest/dry-run", headers=session_headers["acme_lead"],
                    json={"yaml": bad, "sample_text": VPN_LOG})
    assert r.status_code == 400


@needs_deps
def test_noi_csdl_chi_nhan_cau_lenh_doc(client, session_headers):
    """Kéo dữ liệu từ CSDL của khách: chỉ cho câu lệnh đọc, và chỉ MỘT câu.

    Không phải hàng rào bảo mật của hệ thống này — chính khách hàng cung cấp
    chuỗi kết nối nên họ vốn có toàn quyền trên CSDL của mình. Chặn ở đây để
    một lỗi gõ nhầm không xoá mất dữ liệu của họ.
    """
    for q in ("DELETE FROM users", "SELECT 1; DROP TABLE x",
              "UPDATE t SET a = 1"):
        r = client.post("/api/ingest/db-preview", headers=session_headers["acme_lead"],
                        json={"kind": "postgresql",
                              "dsn": "postgresql://x:y@127.0.0.1:1/z",
                              "query": q})
        assert r.status_code == 400, q


@needs_deps
def test_loai_csdl_chua_ho_tro_bao_ro(client, session_headers):
    r = client.post("/api/ingest/db-preview", headers=session_headers["acme_lead"],
                    json={"kind": "oracle", "dsn": "x" * 20,
                          "query": "SELECT 1 FROM dual"})
    assert r.status_code == 400
    assert "chưa hỗ trợ" in r.text


# ══════════════════════════════════════════════════════════════════════
# Ánh xạ bằng bảng + thư viện mẫu
# ══════════════════════════════════════════════════════════════════════

@needs_deps
def test_danh_muc_cot_gom_nhom_va_giau_cot_he_thong(client, session_headers):
    d = client.get("/api/mapping/columns", headers=session_headers["acme"]).json()
    assert len(d["groups"]) >= 6
    ten = {c["name"] for g in d["groups"] for c in g["columns"]}
    assert {"timestamp", "user_name", "source_ip", "event_outcome"} <= ten
    # Cột hệ thống tự điền KHÔNG được xuất hiện trong hộp chọn — cho người
    # dùng ánh xạ vào `tenant_id` là mở đúng đường vượt rào khách hàng.
    assert "tenant_id" not in ten
    assert "ingested_at" not in ten


@needs_deps
def test_dung_yaml_tu_bang(client, session_headers):
    r = client.post("/api/mapping/build-yaml", headers=session_headers["acme_lead"], json={
        "source_key": "thu_bang", "format": "text",
        "regex": r"^(?P<ts>\S+) user=(?P<u>\S+) res=(?P<r>\w+)",
        "fields": [
            {"source_field": "ts", "target_column": "timestamp",
             "parse": "iso8601"},
            {"source_field": "u", "target_column": "user_name",
             "transform": ["lower"]},
            {"source_field": "r", "target_column": "event_outcome",
             "lookup": {"fail": "failure", "ok": "success"},
             "default": "unknown"}],
        "constants": [{"target_column": "event_category",
                       "value": "authentication"}]})
    assert r.status_code == 200, r.text
    y = r.json()["yaml"]
    assert "id: thu_bang" in y
    assert "transform: [lower]" in y

    # YAML sinh ra phải ĐỌC LẠI ĐƯỢC bằng chính bộ đọc thật.
    import yaml as _yaml

    from app.data.mapping import spec
    spec.MappingRule.model_validate(_yaml.safe_load(y))


@needs_deps
def test_event_id_chi_dung_cot_that_su_anh_xa(client, session_headers):
    """ĐÃ VẤP: bộ sinh YAML ghi cứng 5 cột cho `event_id.fields`, nên một quy
    tắc chỉ ánh xạ timestamp + user_name sinh ra YAML tham chiếu ba cột không
    tồn tại. Bộ tự kiểm ở cuối hàm bắt được — nhưng nếu không có nó thì lỗi
    sẽ nổ ở bước nạp, xa chỗ gây ra nó."""
    r = client.post("/api/mapping/build-yaml", headers=session_headers["acme_lead"], json={
        "source_key": "toi_gian", "format": "text",
        "regex": r"^(?P<ts>\S+) (?P<u>\S+)$",
        "fields": [
            {"source_field": "ts", "target_column": "timestamp",
             "parse": "iso8601"},
            {"source_field": "u", "target_column": "user_name"}]})
    assert r.status_code == 200, r.text
    assert "fields: [timestamp, user_name]" in r.json()["yaml"]


@needs_deps
def test_bang_tu_choi_anh_xa_hong(client, session_headers):
    def build(**kw):
        return client.post("/api/mapping/build-yaml", headers=session_headers["acme_lead"],
                           json={"source_key": "x_test", "format": "text",
                                 "regex": r"^(?P<a>\S+) (?P<b>\S+)$", **kw})

    # Thiếu timestamp -> không nạp được, phải chặn ngay.
    assert build(fields=[{"source_field": "a",
                          "target_column": "user_name"}]).status_code == 400
    # Cột không có thật.
    assert build(fields=[{"source_field": "a",
                          "target_column": "khong_co"}]).status_code == 400
    # Ánh xạ vào cột hệ thống tự điền.
    assert build(fields=[
        {"source_field": "a", "target_column": "timestamp", "parse": "iso8601"},
        {"source_field": "b", "target_column": "tenant_id"}]).status_code == 400
    # Hai trường cùng đổ vào một cột.
    assert build(fields=[
        {"source_field": "a", "target_column": "timestamp", "parse": "iso8601"},
        {"source_field": "b", "target_column": "timestamp"}]).status_code == 400


@needs_deps
def test_thu_vien_mau_co_mau_dung_san(client, session_headers):
    """Một màn hình trống kèm ô nhập YAML thì không ai biết bắt đầu từ đâu."""
    items = client.get("/api/mapping/templates", headers=session_headers["acme"]).json()["items"]
    keys = {x["key"] for x in items}
    assert "mau_trong" in keys, "thiếu mẫu trống có hướng dẫn"
    assert "sshd_auth" in keys, "thiếu mẫu từ nguồn đang chạy thật"
    assert all(x["builtin"] for x in items if x["key"] == "mau_trong")

    mt = next(x for x in items if x["key"] == "mau_trong")
    d = client.get(f"/api/mapping/templates/{mt['id']}", headers=session_headers["acme"]).json()
    assert "timestamp" in d["yaml"]
    assert "BƯỚC 1" in d["yaml"], "mẫu trống phải có hướng dẫn từng bước"


@needs_deps
def test_luu_va_dung_lai_mau_cho_nhieu_nguon(client, session_headers):
    """Câu hỏi 'quy tắc có dùng cho nhiều nguồn được không' — có."""
    y = client.post("/api/mapping/build-yaml", headers=session_headers["acme_lead"], json={
        "source_key": "mau_chung", "format": "text",
        "regex": r"^(?P<ts>\S+) (?P<u>\S+)$",
        "fields": [{"source_field": "ts", "target_column": "timestamp",
                    "parse": "iso8601"},
                   {"source_field": "u", "target_column": "user_name"}],
    }).json()["yaml"]

    r = client.post("/api/mapping/templates", headers=session_headers["acme_lead"], json={
        "template_key": "mau_thu_nghiem", "name": "Mẫu thử",
        "description": "dùng trong test", "yaml": y})
    assert r.status_code == 200
    tid = r.json()["id"]

    keys = {x["key"] for x in
            client.get("/api/mapping/templates", headers=session_headers["acme"]).json()["items"]}
    assert "mau_thu_nghiem" in keys

    # Khách hàng khác KHÔNG thấy mẫu riêng của acme.
    keys_g = {x["key"] for x in
              client.get("/api/mapping/templates",
                         headers=session_headers["globex"]
                         ).json()["items"]}
    assert "mau_thu_nghiem" not in keys_g
    assert "mau_trong" in keys_g, "mẫu dựng sẵn thì mọi khách hàng đều thấy"

    assert client.delete(f"/api/mapping/templates/{tid}",
                         headers=session_headers["acme_lead"]).status_code == 200


@needs_deps
def test_khong_xoa_duoc_mau_dung_san(client, session_headers):
    items = client.get("/api/mapping/templates", headers=session_headers["acme"]).json()["items"]
    mt = next(x for x in items if x["builtin"])
    assert client.delete(f"/api/mapping/templates/{mt['id']}",
                         headers=session_headers["acme_lead"]).status_code == 404


@needs_deps
def test_mau_hong_khong_luu_duoc(client, session_headers):
    """Một mẫu hỏng nằm trong thư viện còn tệ hơn không có mẫu nào, vì người
    sau sẽ tin nó."""
    r = client.post("/api/mapping/templates", headers=session_headers["acme_lead"], json={
        "template_key": "mau_hong", "name": "Hỏng",
        "yaml": "id: x\nkhong_phai_khoa: 1"})
    assert r.status_code == 400


@needs_deps
def test_goi_y_bang_luat_khong_can_llm(client, session_headers):
    """Đoán bằng luật chạy trước, AI chỉ lo phần khó — nên màn hình vẫn dùng
    được kể cả khi không có LLM."""
    r = client.post("/api/mapping/propose", headers=session_headers["acme_lead"], json={
        "fields": [{"name": "user_name", "samples": ["alice"]},
                   {"name": "source_ip", "samples": ["10.0.0.1"]},
                   {"name": "timestamp", "samples": ["2026-03-07T00:00:00Z"]}],
        "include_samples": False})
    assert r.status_code == 200
    d = r.json()
    assert d["used_ai"] is False, "tên thông dụng thì không cần gọi AI"
    tra = {m["source_field"]: m["target_column"] for m in d["mappings"]}
    assert tra["user_name"] == "user_name"
    assert tra["source_ip"] == "source_ip"
