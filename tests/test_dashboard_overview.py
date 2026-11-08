"""Endpoint gộp /api/dashboard/overview: đủ khối, lỗi cô lập, có đệm."""
import datetime as dt

from fastapi import HTTPException

from app.api import routes_dashboard as d
from app.api.deps import CurrentUser
from app.query import executor

U = CurrentUser(user_id=1, tenant_id="t_overview", email="x@y", role="admin")


def _patch(monkeypatch, fail_on: str | None = None):
    calls = []
    monkeypatch.setattr(d, "_now", lambda t: dt.datetime(2026, 3, 7, tzinfo=dt.timezone.utc))

    def fake_q(sql, tenant):
        calls.append(sql)
        if fail_on and fail_on in sql:
            raise HTTPException(400, "boom")
        if "count()" in sql and "uniq(" in sql:
            return [[10, 2, 3, 4, 1, 5, 5, 6]]
        return []

    monkeypatch.setattr(d, "_q", fake_q)

    from app.detect import probes
    from app.query.results import AggregateResult
    res = AggregateResult(columns=["source_ip", "so_lan_hong", "tai_khoan"],
                          rows=[["203.0.113.45", 87, ["a", "b", "c", "d", "e", "f", "g"]]],
                          row_count=1, provenance="signal_probe",
                          aggregate_only_verified=True)
    monkeypatch.setattr(probes, "run_all", lambda tenant, t0, t1, **kw: [
        probes.ProbeResult("T1110", "Brute Force", "credential-access", True, res),
        probes.ProbeResult("T1046", "Scan", "discovery", False, None)])
    d._ov_cache.clear()
    return calls


def test_overview_tra_du_khoi_va_dem(monkeypatch):
    calls = _patch(monkeypatch)
    a = d.overview(24, "source_ip", U)
    assert {"summary", "timeline", "by_category", "by_outcome", "top", "recent",
            "previous", "signals", "generated_at"} <= a.keys()
    assert a["previous"]["total_events"] == 10
    sig = {x["technique_id"]: x for x in a["signals"]}
    assert sig["T1110"]["triggered"] and sig["T1110"]["count"] == 1
    assert "203.0.113.45" in sig["T1110"]["rows"][0]["question"]
    assert len(sig["T1110"]["rows"][0]["values"]["tai_khoan"]) == 5   # cắt mảng dài
    assert not sig["T1046"]["triggered"] and sig["T1046"]["rows"] == []
    assert a["summary"]["total_events"] == 10 and a["errors"] == {} and not a["cached"]
    n = len(calls)
    b = d.overview(24, "source_ip", U)
    assert b["cached"] and len(calls) == n          # lần hai không đụng ClickHouse


def test_overview_loi_mot_khoi_khong_lam_hong_ca_trang(monkeypatch):
    _patch(monkeypatch, fail_on="GROUP BY ts")      # chỉ timeline hỏng
    a = d.overview(24, "source_ip", U)
    assert a["timeline"] is None and "timeline" in a["errors"]
    assert a["summary"]["total_events"] == 10
    assert not d._ov_cache                           # có lỗi thì không đệm


def test_now_cache_va_invalidate(monkeypatch):
    n = {"c": 0}

    def fake_run(sql, u, p, h, port):
        n["c"] += 1

        class R:
            result_rows = [[dt.datetime(2026, 3, 7, 1, 0)]]
        return R(), 1

    monkeypatch.setattr(executor, "_run", fake_run)
    executor.invalidate_now_cache()
    executor.data_max_timestamp("acme")
    executor.data_max_timestamp("acme")
    assert n["c"] == 1
    executor.invalidate_now_cache("acme")
    executor.data_max_timestamp("acme")
    assert n["c"] == 2


def test_nap_du_lieu_xoa_cache_tong_quan_cua_dung_khach_hang(monkeypatch):
    _patch(monkeypatch)
    d.overview(24, "source_ip", U)
    other = CurrentUser(user_id=2, tenant_id="t_khac", email="y@z", role="admin")
    d.overview(24, "source_ip", other)
    assert len(d._ov_cache) == 2
    executor.invalidate_now_cache("t_overview")      # đường nạp gọi đúng hàm này
    assert [k[0] for k in d._ov_cache] == ["t_khac"]   # chỉ xoá của khách hàng vừa nạp
    assert d.overview(24, "source_ip", U)["cached"] is False
