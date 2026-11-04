"""Bộ đệm DNS chỉ áp cho host đã đăng ký (LLM), không đụng clickhouse/postgres."""
from app.llm import netcache


def test_chi_dem_host_da_dang_ky(monkeypatch):
    calls = []

    def fake(host, port, *a, **k):
        calls.append(host)
        return [("ok", host)]

    monkeypatch.setattr(netcache, "_orig", fake)
    netcache._cache.clear()
    netcache._allowed.clear()
    netcache.allow("api.llm.example")

    netcache._cached("api.llm.example", 443)
    netcache._cached("api.llm.example", 443)
    assert calls.count("api.llm.example") == 1          # lần hai trúng đệm

    netcache._cached("clickhouse", 8123)
    netcache._cached("clickhouse", 8123)
    assert calls.count("clickhouse") == 2               # không bao giờ đệm
