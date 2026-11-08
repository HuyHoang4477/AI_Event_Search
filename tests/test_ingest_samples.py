"""T5: file mẫu tải về dùng được thật + gợi ý câu hỏi sau khi nạp."""
import pytest
import yaml
from fastapi.testclient import TestClient

from app.api.deps import CurrentUser, current_user
from app.api.routes_ingest import SAMPLES, _RAW
from app.data.mapping import spec
from app.data.suggest import suggest_questions
from app.main import app


@pytest.fixture
def client():
    app.dependency_overrides[current_user] = lambda: CurrentUser(
        user_id=1, tenant_id="acme", email="t@t", role="admin")
    yield TestClient(app)
    app.dependency_overrides.pop(current_user, None)


def _fill(y: str) -> str:
    return y.replace('"TODO — mô tả nguồn log này"', "x").replace(
        'event_category: {const: "TODO"}', "event_category: {const: network}")


def test_danh_sach_mau_chi_gom_file_co_that(client):
    items = client.get("/api/ingest/samples").json()["items"]
    assert {i["key"] for i in items} == set(SAMPLES)
    assert all(i["size"] > 0 for i in items)


def test_tai_file_mau_va_chan_duong_dan_la(client):
    r = client.get("/api/ingest/samples/cef")
    assert r.status_code == 200 and b"CEF:0|" in r.content
    for bad in ("../../.env", "..%2F..%2F.env", "khong_co"):
        assert client.get(f"/api/ingest/samples/{bad}").status_code in (404, 422)


@pytest.mark.parametrize("key", sorted(SAMPLES))
def test_moi_file_mau_phan_tich_va_chay_thu_dat(client, key):
    """Chính file người dùng tải về phải đi hết luồng Phân tích -> Chạy thử."""
    meta = SAMPLES[key]
    data = (_RAW / meta["path"]).read_bytes()
    a = client.post("/api/ingest/analyze", files={"file": (meta["path"], data)},
                    data={"source_key": meta["source_key"]})
    assert a.status_code == 200, a.text
    a = a.json()
    d = client.post("/api/ingest/dry-run", json={
        "yaml": _fill(a["draft_yaml"]), "sample_text": a["sample_text"],
        "year_hint": 2026})
    assert d.status_code == 200, d.text
    d = d.json()
    assert d["ok"] and d["rows_out"] > 0 and d["parse_rate"] >= 0.95, (key, d["blocking"])


def _rule(cat, cols):
    m = {c: {"from": c} for c in cols}
    m["timestamp"] = {"from": "ts", "parse": "iso8601", "type": "datetime"}
    if cat:
        m["event_category"] = {"const": cat}
    return spec.MappingRule.model_validate({
        "id": "nguon_x", "version": 1, "parse": {"format": "jsonl"}, "map": m,
        "event_id": {"strategy": "hash", "fields": ["timestamp"]}})


def test_goi_y_theo_loai_nguon():
    auth = suggest_questions(_rule("authentication", ["source_ip", "event_outcome", "user_name"]))
    assert any("đăng nhập" in q for q in auth)
    web = suggest_questions(_rule("web", ["source_ip", "url_path"]), limit=6)
    assert any("đường dẫn" in q for q in web)
    net = suggest_questions(_rule("network", ["source_ip", "destination_port"]))
    assert any("cổng" in q for q in net)


def test_goi_y_luon_co_cau_cho_nguon_la_va_khong_trung():
    qs = suggest_questions(_rule("", []))
    assert qs == ["Nguồn nguon_x có bao nhiêu sự kiện theo từng giờ?"]
    allq = suggest_questions(_rule("authentication", ["source_ip", "event_outcome"]), limit=99)
    assert len(allq) == len(set(allq))


def test_hai_su_kien_giong_het_trong_mot_file_van_co_ma_duy_nhat_va_tat_dinh():
    from app.data import pipeline
    from app.data.mapping import detect
    text = ('ts,src_ip,msg\n'
            '2026-03-07T03:05:12Z,10.0.0.1,GET /a\n'
            '2026-03-07T03:05:12Z,10.0.0.1,GET /a\n'
            '2026-03-07T03:05:13Z,10.0.0.1,GET /b\n')
    y = detect.draft_yaml(detect.detect(text), "x").replace(
        '"TODO — mô tả nguồn log này"', "x").replace(
        'event_category: {const: "TODO"}', "event_category: {const: web}")
    rule = spec.MappingRule.model_validate(yaml.safe_load(y))
    ids1 = [r["event_id"] for r in pipeline.map_rows(rule, text.splitlines(), "acme", 2026)[0]]
    ids2 = [r["event_id"] for r in pipeline.map_rows(rule, text.splitlines(), "acme", 2026)[0]]
    assert len(set(ids1)) == 3 and ids1 == ids2


def test_kieu_trong_nhap_theo_cot_dich_khong_theo_gia_tri_mau():
    """sig_id=100 / EventID=4625 trông như số nhưng cột event_code là CHUỖI."""
    from app.data.mapping import detect
    y = detect.draft_yaml(detect.detect(
        "Mar  7 03:05:12 fw CEF:0|S|T|1|100|n|5|src=1.1.1.1 spt=44\n"
        "Mar  7 03:05:13 fw CEF:0|S|T|1|101|n|5|src=1.1.1.2 spt=45\n"), "x")
    assert "event_code: {from: sig_id, type: str}" in y
    assert "source_port: {from: spt, type: uint16}" in y


def test_moi_cot_trong_nhap_ep_duoc_vao_dung_kieu_clickhouse():
    """Với mọi file mẫu, giá trị đã ép phải đúng kiểu Python mà ClickHouse nhận."""
    from app.data import pipeline
    from app.data.schema import BY_NAME
    for key, meta in SAMPLES.items():
        data = (_RAW / meta["path"]).read_bytes().decode()
        from app.data.mapping import detect
        y = _fill(detect.draft_yaml(detect.detect(data), "x"))
        rule = spec.MappingRule.model_validate(yaml.safe_load(y))
        rows, _, _ = pipeline.map_rows(rule, data.splitlines(), "acme", 2026)
        for r in rows[:20]:
            for name, v in r.items():
                t = BY_NAME[name].ch_type if name in BY_NAME else ""
                if v is None or not t:
                    continue
                if "String" in t and not t.startswith("Map"):
                    assert isinstance(v, str), (key, name, type(v))
