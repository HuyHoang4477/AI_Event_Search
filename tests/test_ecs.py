"""Lớp tên ECS (app/data/ecs.py, view soc.ecs_events) — B8."""

from __future__ import annotations

import pathlib

from app.data import ecs
from app.data.schema import COLUMNS, Role

REPO = pathlib.Path(__file__).resolve().parents[1]


def test_bang_tra_hop_le():
    ecs.validate()


def test_file_sql_dong_bo_voi_ecs_py():
    # 07_ecs_view.sql SINH từ ecs.py — sửa một bên mà quên bên kia là lệch.
    on_disk = (REPO / "database/clickhouse/07_ecs_view.sql").read_text(encoding="utf-8")
    assert on_disk == ecs.view_sql()


def test_moi_cot_nghiep_vu_deu_co_ten_ecs():
    """Cột nào AI / analyst dùng được thì phải truy vấn được bằng tên ECS."""
    covered = {c for f in ecs.FIELDS for c in f.columns}
    thieu = [c.name for c in COLUMNS if c.role is not Role.META and c.name not in covered
             and c.name not in {"flow_features"}]
    assert not thieu, f"chưa có tên ECS: {thieu}"


def test_ten_ecs_chuan_cho_truong_quan_trong():
    for name, col in [("source.ip", "source_address"), ("user.name", "user_name"),
                      ("event.category", "event_category"), ("host.name", "host_name"),
                      ("process.command_line", "process_command_line"),
                      ("@timestamp", "timestamp")]:
        assert col in ecs.BY_ECS[name].columns


def test_view_invoker_khong_definer_va_khong_cap_cho_ai():
    sql = ecs.view_sql()
    assert "DEFINER" not in sql.split("CREATE OR REPLACE VIEW")[1]
    assert "tenant_ai_role" not in sql.split("GRANT")[-1]
    assert "GRANT SELECT ON soc.ecs_events TO tenant_explorer_role" in sql


# ══════════════════════════════════════════════════════════════════════
# B9 — đo độ đúng ECS (app/data/coverage.py)
# ══════════════════════════════════════════════════════════════════════
import datetime as dt  # noqa: E402

from app.data import coverage  # noqa: E402
from app.data.mapping import spec  # noqa: E402

UTC = dt.timezone.utc


def test_so_sanh_chuan_hoa():
    eq = coverage._equal
    assert eq("source.ip", "10.0.0.5", "::ffff:10.0.0.5")
    assert eq("event.category", "network", ["network", "intrusion_detection"])
    assert eq("user.name", "admin", "Admin")
    assert eq("process.name", "cmd.exe", "C:\\Windows\\System32\\cmd.exe")
    assert eq("@timestamp", dt.datetime(2026, 1, 1, 0, 0, 0, 400000, tzinfo=UTC),
              "2026-01-01T00:00:00.000Z")
    # Log không ghi múi giờ: cùng giờ đồng hồ, khác giả định múi -> đúng.
    assert eq("@timestamp", dt.datetime(2026, 1, 1, 9, 0, tzinfo=UTC),
              "2026-01-01T09:00:00.000-05:00")
    assert not eq("source.port", 22, 2222)


def test_event_kind_flow_doi_thanh_event_o_lop_ecs():
    assert coverage.ours_to_ecs({"event_kind": "flow"})["event.kind"] == "event"


def test_do_mot_cap_log_va_dap_an():
    rule = spec.MappingRule.model_validate({
        "id": "t", "parse": {"format": "jsonl"},
        "map": {"timestamp": {"from": "ts", "parse": "iso8601"},
                "source_ip": {"from": "ip"}, "user_name": {"from": "u"}},
        "event_id": {"fields": ["timestamp"]}})
    recs = ['{"ts": "2026-01-01T00:00:00Z", "ip": "10.0.0.5", "u": "bob"}',
            '{"ts": "2026-01-01T00:00:01Z", "ip": "10.0.0.6"}']
    exp = [{"@timestamp": "2026-01-01T00:00:00.000Z", "source": {"ip": "10.0.0.5"},
            "user": {"name": "alice"}},
           {"@timestamp": "2026-01-01T00:00:01.000Z", "source": {"ip": "10.0.0.6"},
            "user": {"name": "carol"}}]
    rep = coverage.Report("t")
    coverage.compare_pair(rule, recs, exp, rep)
    u = rep.fields["user.name"]
    assert (u.expected, u.filled, u.correct) == (2, 1, 0)     # phủ 50%, đúng 0%
    assert rep.fields["source.ip"].correct == 2
    assert rep.m1 == 1.0
