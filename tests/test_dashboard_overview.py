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
        if "tong_su_kien" in sql:
            return [[10, 2, 3, 4, 1, 5, 5, 6]]
        if sql.lstrip().startswith("SELECT count(), countIf(event_outcome = 'failure'), uniqIf("):
            return [[10, 5, 1]]                     # kỳ trước
        return []

    monkeypatch.setattr(d, "_q", fake_q)
    monkeypatch.setattr(d, "fetch_all", lambda *a, **k: [])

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
    a = d.overview(24, "source_ip", "", True, U)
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
    b = d.overview(24, "source_ip", "", True, U)
    assert b["cached"] and len(calls) == n          # lần hai không đụng ClickHouse


def test_overview_loi_mot_khoi_khong_lam_hong_ca_trang(monkeypatch):
    _patch(monkeypatch, fail_on="GROUP BY ts")      # chỉ timeline hỏng
    a = d.overview(24, "source_ip", "", True, U)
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
    d.overview(24, "source_ip", "", True, U)
    other = CurrentUser(user_id=2, tenant_id="t_khac", email="y@z", role="admin")
    d.overview(24, "source_ip", "", True, other)
    assert len(d._ov_cache) == 2
    executor.invalidate_now_cache("t_overview")      # đường nạp gọi đúng hàm này
    assert [k[0] for k in d._ov_cache] == ["t_khac"]   # chỉ xoá của khách hàng vừa nạp
    assert d.overview(24, "source_ip", "", True, U)["cached"] is False


def test_loc_nguon_va_an_tai_khoan_he_thong_vao_sql(monkeypatch):
    calls = _patch(monkeypatch)
    d.overview(24, "source_ip", "winsec_logon", True, U)
    sumsql = next(s for s in calls if "tong_su_kien" in s)
    assert "source_system = 'winsec_logon'" in sumsql and "NOT (lower(user_name) IN" in sumsql
    d._ov_cache.clear()
    calls.clear()
    d.overview(24, "source_ip", "", False, U)
    assert all("NOT (lower(user_name)" not in s for s in calls if "tong_su_kien" in s)


def test_nguon_khong_hop_le_bi_tu_choi(monkeypatch):
    _patch(monkeypatch)
    import pytest
    with pytest.raises(HTTPException) as e:
        d.overview(24, "source_ip", "x'; DROP TABLE a;--", True, U)
    assert e.value.status_code == 400


def test_dai_nguon_va_chu_y_co_cau_truc(monkeypatch):
    _patch(monkeypatch)
    import datetime as dtm

    def fake_q(sql, tenant):
        if "GROUP BY source_system" in sql and "toString(max" in sql and "host_name" not in sql:
            return [["winsec_logon", 150, "2026-11-08 12:33:53.757"]]
        if "GROUP BY source_system" in sql and "uniq(host_name)" in sql:
            return [["winsec_logon", 20, 1, 4]]
        if "event_outcome = 'failure'" in sql and "GROUP BY source_system, host_name" in sql:
            return [["winsec_logon", "pc-1", 6, 1, "2026-11-08 12:33:53.757"]]
        return []

    monkeypatch.setattr(d, "_q", fake_q)
    rows = [{"collector_key": "w", "host_name": "pc-1", "status": "active",
             "last_seen_at": dtm.datetime.now(dtm.timezone.utc) - dtm.timedelta(hours=2),
             "expected_interval_sec": 60, "last_error": "", "source_key": "winsec_logon"}]

    def fake_fetch(sql, params=()):
        return rows if "FROM collectors" in sql else [
            {"source_key": "winsec_logon", "display_name": "Đăng nhập Windows"}]

    monkeypatch.setattr(d, "fetch_all", fake_fetch)
    cards = d.source_cards(24, U)
    assert cards[0]["name"] == "Đăng nhập Windows" and cards[0]["window_events"] == 20
    assert cards[0]["last_event_at"] == "2026-11-08T12:33:53.757Z"
    assert cards[0]["kind"] == "agent" and cards[0]["collectors"]["offline"] == 1
    items = d.attention(24, "", True, U)
    kinds = [i["kind"] for i in items]
    assert kinds == ["failures", "collector_offline"]
    assert items[0]["severity"] == "warn" and items[0]["count"] == 6
