"""Mã cài đặt: một lệnh cho nhiều máy, agent tự báo tên máy, cài lại không sinh trùng."""
import contextlib
import datetime as dt
import hashlib
import pathlib

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api import deps
from app.api import routes_collectors as rc
from collector import agent
from collector.common import Config

YAML = (pathlib.Path(__file__).resolve().parents[1] / "mappings/sources/winsec_logon.yaml"
        ).read_text(encoding="utf-8")


class Cur:
    def __init__(self, row):
        self.row = row

    def fetchone(self):
        return self.row


@pytest.fixture
def env(monkeypatch):
    state = {"sql": [], "results": [], "role": "admin", "source": {"id": 7, "yaml_content": YAML}}

    class Conn:
        def execute(self, sql, params=None):
            state["sql"].append((sql, params))
            return Cur(state["results"].pop(0) if state["results"] else None)

    @contextlib.contextmanager
    def connection():
        yield Conn()

    monkeypatch.setattr(rc, "connection", connection)
    monkeypatch.setattr(rc, "fetch_one", lambda *a, **k: state["source"])
    app = FastAPI()
    app.include_router(rc.router)
    app.dependency_overrides[deps.current_user] = lambda: deps.CurrentUser(
        user_id=1, tenant_id="acme", email="a@x", role=state["role"])
    return TestClient(app), state


BODY = {"code": "aes_abcdefghijkl", "machine_id": "0123456789abcdef0123", "host_name": "DESKTOP-1",
        "os_name": "Windows-10", "source_key": "winsec_logon", "agent_version": "0.3.0"}


def test_tao_ma_cho_phep_lead_va_admin_va_chi_luu_ban_bam(env):
    client, state = env
    state["role"] = "analyst"
    assert client.post("/api/collectors/enroll-codes").status_code == 403
    for role in ("senior_analyst", "admin"):
        state["role"] = role
        state["results"] = [{"id": 3, "expires_at": dt.datetime(2026, 11, 20, tzinfo=dt.timezone.utc)}]
        r = client.post("/api/collectors/enroll-codes")
        code = r.json()["code"]
        assert r.status_code == 200 and code.startswith("aes_")
        params = state["sql"][-1][1]
        assert r.json()["id"] == 3
        assert code not in params and hashlib.sha256(code.encode()).hexdigest() in params


def test_ma_sai_hoac_het_han_bi_tu_choi(env):
    client, state = env
    state["results"] = [None]                  # UPDATE ... RETURNING không trúng dòng nào
    r = client.post("/api/collectors/enroll", json=BODY)
    assert r.status_code == 401 and "hết hạn" in r.json()["detail"]


def test_dang_ky_tao_collector_theo_ma_may_va_tra_token(env):
    client, state = env
    state["results"] = [{"id": 3, "tenant_id": "acme"}, {"id": 42, "host_name": "Máy kế toán"}]
    r = client.post("/api/collectors/enroll", json=BODY)
    assert r.status_code == 200
    data = r.json()
    assert data["collector_id"] == 42 and data["host_name"] == "Máy kế toán" and data["token"]
    sql, params = state["sql"][-1]
    assert "ON CONFLICT (tenant_id, source_id, collector_key)" in sql
    assert "host_name=EXCLUDED" not in sql.replace(" ", "")     # cài lại không ghi đè tên đã đổi
    assert params[2] == "m-0123456789abcdef0123" and data["token"] not in params
    assert params[-1] == 3 and "enroll_code_id=EXCLUDED" in sql.replace(" ", "")   # gắn máy với mã đã dùng


def test_nguon_chua_co_mapping_bao_ro(env):
    client, state = env
    state["results"] = [{"id": 3, "tenant_id": "acme"}]
    state["source"] = None
    r = client.post("/api/collectors/enroll", json=BODY)
    assert r.status_code == 409


def test_doi_ten(env):
    client, state = env
    state["source"] = {"id": 5, "status": "active"}            # _admin_collector dùng fetch_one
    r = client.patch("/api/collectors/5", json={"host_name": "  Máy kế toán "})
    assert r.status_code == 200 and r.json()["host_name"] == "Máy kế toán"
    assert client.patch("/api/collectors/5", json={"host_name": "   "}).status_code == 422


# ── agent ────────────────────────────────────────────────────────────
class Resp:
    def __init__(self, status, data):
        self.status_code, self._d = status, data

    def json(self):
        return self._d


class FakeClient:
    def __init__(self, status, data):
        self.status, self.data, self.sent = status, data, None

    def post(self, path, json=None):
        self.sent = (path, json)
        return Resp(self.status, self.data)


def test_agent_dang_ky_ghi_token_vao_file_cau_hinh(tmp_path):
    f = tmp_path / "collector.env"
    f.write_text("AES_URL=http://x\n# AES_COLLECTOR_TOKEN do bước đăng ký máy ghi vào\nAES_SOURCE=winsec_logon\n")
    cfg = Config(url="http://x", token="", source="winsec_logon", state_dir=tmp_path)
    c = FakeClient(200, {"token": "TOK", "collector_id": 9, "host_name": "PC"})
    assert agent.enroll(cfg, " aes_code ", f, c) == 0
    path, body = c.sent
    assert path == "/api/collectors/enroll" and body["code"] == "aes_code"
    assert len(body["machine_id"]) == 32 and body["host_name"] and body["source_key"] == "winsec_logon"
    assert agent.read_env_file(f) == {"AES_URL": "http://x", "AES_COLLECTOR_TOKEN": "TOK",
                                      "AES_SOURCE": "winsec_logon"}
    # đăng ký lại: thay token cũ, không thêm dòng trùng
    agent.enroll(cfg, "aes_code", f, FakeClient(200, {"token": "TOK2"}))
    assert f.read_text().count("AES_COLLECTOR_TOKEN=") == 1 and "TOK2" in f.read_text()


def test_agent_dang_ky_that_bai_tra_ma_2(tmp_path):
    f = tmp_path / "c.env"
    f.write_text("AES_URL=http://x\n")
    cfg = Config(url="http://x", token="", source="sshd_auth", state_dir=tmp_path)
    assert agent.enroll(cfg, "aes_x", f, FakeClient(401, {"detail": "Mã hết hạn"})) == 2
    assert "AES_COLLECTOR_TOKEN" not in f.read_text()


def test_ma_may_on_dinh():
    assert agent.machine_id() == agent.machine_id() and len(agent.machine_id()) == 32


def test_enroll_khong_can_token_nhung_can_config(tmp_path, monkeypatch):
    for k in ("AES_URL", "AES_COLLECTOR_TOKEN", "AES_CONFIG"):
        monkeypatch.delenv(k, raising=False)
    f = tmp_path / "c.env"
    f.write_text("AES_URL=http://x\nAES_SOURCE=sshd_auth\n")
    _, a = agent.load_config(["--config", str(f), "--enroll", "aes_x"])
    assert a.enroll == "aes_x" and a.config_path == str(f)
    with pytest.raises(SystemExit):
        agent.load_config(["--enroll", "aes_x"])


# ── màn hình chờ: mã lỗi + báo đọc log thành công ───────────────────
def test_phan_loai_loi_thanh_ma_on_dinh():
    import urllib.error
    from collector.transport import HTTPStatusError
    c = agent.classify
    assert c(PermissionError("x")) == "NO_PERMISSION"
    assert c(RuntimeError("PowerShell lỗi: Access is denied")) == "NO_PERMISSION"
    assert c(RuntimeError("journalctl lỗi (1): No journal files")) == "NO_JOURNAL_ACCESS"
    assert c(FileNotFoundError("/var/log/auth.log")) == "LOG_NOT_FOUND"
    assert c(urllib.error.URLError("refused")) == "CANNOT_REACH_SERVER"
    assert c(HTTPStatusError(403, "")) == "PAUSED" and c(HTTPStatusError(502, "")) == "SERVER_ERROR"
    assert c(ValueError("lạ")) == "UNKNOWN"


def test_heartbeat_read_ok_ghi_moc_va_xoa_loi(env):
    client, state = env
    monkey_row = {"id": 1, "tenant_id": "acme", "source_id": 1, "status": "active",
                  "collector_key": "k", "source_key": "winsec_logon", "yaml_content": YAML}
    state["source"] = monkey_row                       # _collector() dùng fetch_one
    r = client.post("/api/collectors/heartbeat", headers={"Authorization": "Bearer t"},
                    json={"read_ok": True})
    assert r.status_code == 200
    sql, params = state["sql"][-1]
    assert "last_read_ok_at=CASE WHEN %s THEN now()" in sql and True in params


def _run_once(monkeypatch, tmp_path, fail):
    """Chạy main --once với nguồn + client giả; trả về các heartbeat đã gửi."""
    sent = []

    class Src:
        key = "sshd_auth"

        def supported(self):
            return True

        def read(self, state, cfg, limit):
            if fail:
                raise PermissionError("Permission denied: /var/log/auth.log")
            from collector.common import Chunk
            return Chunk()

    class C:
        def __init__(self, **kw):
            pass

        def post(self, path, json=None):
            sent.append((path, json))
            return Resp(200, {})

        def close(self):
            pass

    Resp.raise_for_status = lambda self: None
    monkeypatch.setitem(agent.SOURCES, "sshd_auth", Src())
    monkeypatch.setattr("collector.transport.Client", C)
    for k in ("AES_URL", "AES_COLLECTOR_TOKEN", "AES_CONFIG", "AES_LOG_FILE"):
        monkeypatch.delenv(k, raising=False)
    f = tmp_path / "c.env"
    f.write_text(f"AES_URL=http://x\nAES_COLLECTOR_TOKEN=t\nAES_SOURCE=sshd_auth\nAES_STATE_DIR={tmp_path}\n")
    code = agent.main(["--config", str(f), "--once"])
    return code, [b for p, b in sent if p.endswith("/heartbeat")]


def test_chay_thu_thanh_cong_bao_read_ok_ngay(monkeypatch, tmp_path):
    code, beats = _run_once(monkeypatch, tmp_path, fail=False)
    assert code == 0 and beats[-1]["read_ok"] is True and beats[-1]["error"] == ""


def test_chay_thu_loi_van_dua_ma_loi_len_web(monkeypatch, tmp_path):
    code, beats = _run_once(monkeypatch, tmp_path, fail=True)
    assert code == 1 and beats[-1]["error"].startswith("NO_PERMISSION: ") and not beats[-1]["read_ok"]
