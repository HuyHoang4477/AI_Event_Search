"""HTTP client tối giản bằng thư viện chuẩn (urllib) — agent không cần `pip install` gì.

Giao diện giống phần httpx mà agent từng dùng: `client.post(path, json=...)` trả về
đối tượng có `status_code`, `raise_for_status()`, `json()`.
"""
from __future__ import annotations

import json as _json
import ssl
import urllib.error
import urllib.request


class HTTPStatusError(Exception):
    def __init__(self, status: int, body: str):
        super().__init__(f"HTTP {status}: {body[:300]}")
        self.status = status


class Response:
    def __init__(self, status: int, body: bytes):
        self.status_code = status
        self.content = body

    def json(self):
        return _json.loads(self.content.decode("utf-8") or "null")

    def raise_for_status(self) -> None:
        if self.status_code >= 400:
            raise HTTPStatusError(self.status_code, self.content.decode("utf-8", "replace"))


class Client:
    def __init__(self, base_url: str, timeout: float = 30.0, headers: dict | None = None,
                 verify: bool = True):
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.headers = dict(headers or {})
        self._ctx = None if verify else ssl._create_unverified_context()  # noqa: S323 — người dùng tự tắt

    def post(self, path: str, json=None) -> Response:
        data = _json.dumps(json).encode("utf-8")
        req = urllib.request.Request(
            self.base_url + path, data=data, method="POST",
            headers={**self.headers, "Content-Type": "application/json",
                     "User-Agent": "aes-collector"})
        try:
            with urllib.request.urlopen(req, timeout=self.timeout, context=self._ctx) as r:
                return Response(r.status, r.read())
        except urllib.error.HTTPError as e:      # 4xx/5xx vẫn là một phản hồi
            return Response(e.code, e.read() or b"")

    def close(self) -> None:
        pass
