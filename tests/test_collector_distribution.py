"""Phát agent một lệnh: server trả script cài + gói agent; agent không cần thư viện ngoài."""
import io
import json
import threading
import zipfile
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api import routes_collectors as rc
from collector import agent, transport


@pytest.fixture
def api():
    app = FastAPI()
    app.include_router(rc.router)
    return TestClient(app)


def test_tai_script_cai_khong_can_dang_nhap_va_khong_co_bom(api):
    ps = api.get("/api/collectors/install.ps1")
    assert ps.status_code == 200 and "charset=utf-8" in ps.headers["content-type"]
    assert not ps.text.startswith("﻿") and "Register-ScheduledTask" in ps.text
    sh = api.get("/api/collectors/install.sh")
    assert sh.status_code == 200 and "\r\n" not in sh.text and sh.text.rstrip().endswith('main "$@" </dev/null')


def test_goi_agent_chua_du_ma_khong_chua_bi_mat(api):
    r = api.get("/api/collectors/agent.zip")
    assert r.status_code == 200 and r.headers["content-type"] == "application/zip"
    names = zipfile.ZipFile(io.BytesIO(r.content)).namelist()
    assert {"collector/agent.py", "collector/transport.py", "collector/windows.py",
            "collector/sshd.py", "collector/common.py", "collector/__init__.py"} <= set(names)
    assert all(n.startswith("collector/") and n.endswith(".py") for n in names)


def test_agent_khong_import_thu_vien_ngoai():
    src = "".join((rc.COLLECTOR_DIR / f).read_text(encoding="utf-8")
                  for f in ("agent.py", "transport.py", "common.py", "sshd.py", "windows.py"))
    assert "import httpx" not in src and "import requests" not in src


# ── transport (urllib) ───────────────────────────────────────────────
class _Handler(BaseHTTPRequestHandler):
    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        code = {"/ok": 200, "/denied": 401, "/boom": 500}[self.path]
        payload = json.dumps({"got": body, "auth": self.headers.get("Authorization")}).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def log_message(self, *a):
        pass


@pytest.fixture
def server():
    srv = HTTPServer(("127.0.0.1", 0), _Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_port}"
    srv.shutdown()


def test_transport_gui_json_va_header(server):
    c = transport.Client(server + "/", headers={"Authorization": "Bearer t"})
    r = c.post("/ok", json={"a": 1})
    assert r.status_code == 200 and r.json() == {"got": {"a": 1}, "auth": "Bearer t"}


def test_transport_401_thanh_fatal_500_thanh_loi_thu_lai(server):
    c = transport.Client(server)
    with pytest.raises(agent.FatalError):
        agent.post(c, "/denied", {})
    with pytest.raises(transport.HTTPStatusError):
        agent.post(c, "/boom", {})
