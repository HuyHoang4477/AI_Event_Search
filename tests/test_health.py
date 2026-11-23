"""B14 — sức khoẻ nguồn log (app/data/health.py). CSDL được giả lập."""

from __future__ import annotations

import datetime as dt

import pytest

from app.data import health
from app.data.mapping import spec

UTC = dt.timezone.utc
NOW = dt.datetime(2026, 11, 22, 12, 0, tzinfo=UTC)


def _job(i, rate=0.99, rows=100, fill=None, at=None):
    return {"id": i, "rows": rows, "parse_rate": rate,
            "at": at or NOW - dt.timedelta(hours=i), "fill": fill or {"source_ip": 0.95}}


BASE = [_job(i) for i in range(10, 16)]


def test_ti_le_boc_tut_canh_bao_va_nghiem_trong():
    assert health.compare(0.97, {}, 200, BASE) == []                 # dao động thường
    w = health.compare(0.85, {}, 200, BASE)
    assert [i.kind for i in w] == ["parse_drop"] and w[0].severity == "warn"
    c = health.compare(0.40, {}, 200, BASE)
    assert c[0].severity == "critical" and c[0].baseline == 0.99
    assert "99%" in c[0].detail and "40%" in c[0].detail


def test_cot_rong_dan_khi_regex_van_khop():
    out = health.compare(0.99, {"source_ip": 0.0}, 200, BASE)
    assert [(i.kind, i.column) for i in out] == [("field_drop", "source_ip")]
    # cột vốn thưa (thường < 50%) thì không theo dõi — tránh báo nhiễu
    thua = [_job(i, fill={"user_name": 0.2}) for i in range(10, 16)]
    assert health.compare(0.99, {"user_name": 0.0}, 200, thua) == []


def test_chua_du_lich_su_hoac_lo_qua_nho_thi_khong_ket_luan():
    assert health.compare(0.1, {"source_ip": 0.0}, 200, BASE[:2]) == []
    assert health.compare(0.1, {"source_ip": 0.0}, 5, BASE) == []


def test_mot_lan_nap_loi_khong_keo_lech_moc():
    # trung vị, không phải trung bình: một lần 0% trong lịch sử không hạ mốc
    hist = BASE + [_job(99, rate=0.0)]
    assert health.compare(0.97, {}, 200, hist) == []


def test_fill_metrics_bo_cot_hang_va_cot_luon_co():
    rule = spec.MappingRule.model_validate({
        "id": "t", "parse": {"format": "jsonl"},
        "map": {"timestamp": {"from": "ts", "parse": "iso8601"},
                "source_ip": {"from": "ip"}, "event_category": {"const": "network"},
                "user_name": {"from": "u"}},
        "event_id": {"fields": ["timestamp"]}})
    rows = [{"source_ip": "1.1.1.1", "user_name": ""}, {"source_ip": None, "user_name": "a"}]
    assert health.fill_metrics(rule, rows) == {"source_ip": 0.5, "user_name": 0.5}


def _fake_db(monkeypatch, collectors, batches, sources=(), jobs=(), fills=()):
    def fetch_all(sql, params=()):
        if "FROM collectors" in sql:
            return list(collectors)
        if "collector_id = ANY" in sql:
            return list(batches)
        if "FROM data_sources" in sql and "ingest_jobs" not in sql:
            return list(sources)
        if "FROM ingest_jobs j JOIN data_sources" in sql:
            return list(jobs)
        if "FROM dq_results" in sql:
            return list(fills)
        raise AssertionError(sql)
    import app.db.engine as eng
    monkeypatch.setattr(eng, "fetch_all", fetch_all)


def _col(last_seen, last_event, cid=7):
    return {"id": cid, "source_id": 1, "collector_key": "web-01:auditd", "host_name": "web-01",
            "last_seen_at": last_seen, "last_event_at": last_event, "expected_interval_sec": 60}


# lô có sự kiện cách nhau 5 phút suốt 2 giờ -> nhịp bình thường 5 phút
NHIP = [{"collector_id": 7, "finished_at": NOW - dt.timedelta(hours=3) + dt.timedelta(minutes=5 * k)}
        for k in range(24)]


@pytest.fixture
def online(monkeypatch):
    import app.api.routes_collectors as rc
    monkeypatch.setattr(rc, "_is_online", lambda seen, exp: seen is not None and NOW - seen < dt.timedelta(minutes=5))


def test_agent_song_ma_het_su_kien_la_canh_bao_t1562(monkeypatch, online):
    _fake_db(monkeypatch, [_col(NOW - dt.timedelta(seconds=30), NOW - dt.timedelta(hours=1))], NHIP)
    out = health._collector_issues("acme", NOW)[1]
    assert out[0].kind == "events_stopped" and out[0].severity == "critical"
    assert "T1562" in out[0].detail and "60 phút" in out[0].detail


def test_im_lang_trong_nhip_binh_thuong_thi_khong_bao(monkeypatch, online):
    _fake_db(monkeypatch, [_col(NOW - dt.timedelta(seconds=30), NOW - dt.timedelta(minutes=20))], NHIP)
    assert health._collector_issues("acme", NOW) == {}       # ngưỡng = max(30', 6×5')


def test_agent_mat_ket_noi_khong_bao_trung(monkeypatch, online):
    # mất heartbeat là việc của cảnh báo collector_offline đã có — không báo lần hai
    _fake_db(monkeypatch, [_col(NOW - dt.timedelta(hours=2), NOW - dt.timedelta(hours=3))], NHIP)
    assert health._collector_issues("acme", NOW) == {}


def test_tong_hop_theo_nguon(monkeypatch, online):
    jobs = ([{"id": 100 + k, "rows_in": 30, "parse_rate": 0.55, "finished_at": NOW - dt.timedelta(minutes=k)}
             for k in range(2)]
            + [{"id": 200 + k, "rows_in": 30, "parse_rate": 0.99, "finished_at": NOW - dt.timedelta(hours=k + 1)}
               for k in range(6)])
    _fake_db(monkeypatch, [], [], sources=[{"id": 1, "source_key": "fgt", "display_name": "FortiGate"}],
             jobs=jobs)
    [h] = health.source_health("acme", NOW)
    assert h["status"] == "critical" and h["recent_parse_rate"] == 0.55
    assert h["baseline_parse_rate"] == 0.99 and h["issues"][0]["kind"] == "parse_drop"


def test_csdl_hong_khong_lam_hong_gi(monkeypatch):
    import app.db.engine as eng
    monkeypatch.setattr(eng, "fetch_all", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("db down")))
    assert health.source_health("acme", NOW) == []
    assert health.check_ingest("acme", type("R", (), {"id": "x", "map": {}})(), [], 0.5, 100) == []
