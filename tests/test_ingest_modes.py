"""T3: nạp lại không được âm thầm xoá dữ liệu — thay thế vs thêm vào."""
import datetime as dt

import yaml

from app.data import pipeline
from app.data.mapping import detect, spec

CSV = ("ts,src_ip,user\n"
       "2026-03-07T03:05:12Z,10.0.0.1,bob\n"
       "2026-03-07T03:05:13Z,10.0.0.3,amy\n"
       "2026-04-01T00:00:01Z,10.0.0.4,cat\n")


class FakeResult:
    def __init__(self, rows):
        self.result_rows = rows


class FakeCH:
    """ClickHouse giả: ghi lại lệnh và chèn; trả lời truy vấn đếm/tìm id."""

    def __init__(self, existing_months=None, existing_ids=()):
        self.commands, self.inserts = [], []
        self.existing_months = existing_months or {}
        self.existing_ids = set(existing_ids)

    def command(self, sql):
        self.commands.append(sql)

    def insert(self, table, rows, column_names=None):
        self.inserts.append((table, len(rows)))

    def query(self, sql):
        if "GROUP BY m" in sql:
            return FakeResult([[m, n] for m, n in self.existing_months.items()])
        if "event_id IN" in sql:
            return FakeResult([[i] for i in self.existing_ids if f"'{i}'" in sql])
        return FakeResult([])


def _rule():
    det = detect.detect(CSV)
    y = detect.draft_yaml(det, "thu_modes").replace(
        '"TODO — mô tả nguồn log này"', "x").replace(
        'event_category: {const: "TODO"}', "event_category: {const: authentication}")
    return spec.MappingRule.model_validate(yaml.safe_load(y))


def test_month_impact_dem_theo_thang_va_so_dang_co():
    rule = _rule()
    rows, _, _ = pipeline.map_rows(rule, CSV.splitlines(), "acme", 2026)
    out = pipeline.month_impact(rows, "acme", rule.id, FakeCH({"202603": 437}))
    assert out == [{"month": "2026-03", "incoming": 2, "existing": 437},
                   {"month": "2026-04", "incoming": 1, "existing": 0}]


def test_replace_xoa_phan_vung_thang():
    ch = FakeCH()
    r = pipeline.ingest(rule=_rule(), data=CSV.splitlines(), tenant="acme",
                        client=ch, log_registry=False)
    assert r.ok and r.rows_out == 3
    dropped = [c for c in ch.commands if "DROP PARTITION" in c]
    assert any("202603" in c for c in dropped) and any("202604" in c for c in dropped)


def test_append_khong_xoa_gi_va_bo_qua_su_kien_da_co():
    rule = _rule()
    rows, _, _ = pipeline.map_rows(rule, CSV.splitlines(), "acme", 2026)
    have = {rows[0]["event_id"], rows[1]["event_id"]}      # 2 trong 3 đã có
    ch = FakeCH(existing_ids=have)
    r = pipeline.ingest(rule=rule, data=CSV.splitlines(), tenant="acme", client=ch,
                        log_registry=False, replace_partitions=False,
                        skip_existing=True)
    assert r.ok
    assert not [c for c in ch.commands if "DROP PARTITION" in c]   # không xoá gì
    assert r.rows_skipped_duplicate == 2 and r.rows_out == 1
    assert ("soc.soc_unified_events", 1) in ch.inserts


def test_append_nap_lai_cung_file_khong_ghi_them():
    rule = _rule()
    rows, _, _ = pipeline.map_rows(rule, CSV.splitlines(), "acme", 2026)
    ch = FakeCH(existing_ids={r["event_id"] for r in rows})
    r = pipeline.ingest(rule=rule, data=CSV.splitlines(), tenant="acme", client=ch,
                        log_registry=False, replace_partitions=False,
                        skip_existing=True)
    assert r.rows_skipped_duplicate == 3 and r.rows_out == 0 and not ch.inserts


def test_escape_ten_nguon_trong_truy_van():
    assert pipeline._esc("a'b\\c") == "a\\'b\\\\c"
