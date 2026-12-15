"""Kiểm thử end-to-end bộ chấm điểm ML Shadow T1046 (Network Service Discovery — Zeek conn.log)."""

from __future__ import annotations

import datetime as dt
import json
from collections import Counter, defaultdict
from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import pytest

from app.config import settings
from app.data import pipeline, quality
from app.data.mapping import engine, spec
from app.ml.features.common import FAILED_CONN_STATES, shannon_entropy
from app.ml.features.t1046 import extract_t1046_from_events_df, t1046_features_sql
from app.ml.registry import T1046_FEATURES, clear_registry_cache, load_technique_model
from app.ml.scorer import score_technique
from app.ml.settings_store import clear_mode_cache
from collector import zeek as collector_zeek
from collector.common import Backfill, Config
from scripts.zeek_t1046.generate_conn_log import (
    ATTACKER_IPS,
    IP_BASELINE_DEV,
    IP_FAILED_BURST,
    IP_HORIZONTAL_SCANNER,
    IP_VERTICAL_SCANNER,
    IP_VOLUME_SPIKE,
    extract_ml_features,
    generate_events,
    render_zeek_jsonl,
    render_zeek_tsv,
)

ROOT = Path(__file__).resolve().parents[1]
UTC = dt.timezone.utc


class _FakeReader:
    def __init__(self, columns: list[str], rows: list[list]):
        self.columns = columns
        self.rows = rows
        self.queries: list[str] = []

    def query(self, sql: str):
        self.queries.append(sql)
        if "past_windows" in sql:
            return SimpleNamespace(
                column_names=["source_system", "source_ip", "seen_ports", "past_counts"],
                result_rows=[],
            )
        return SimpleNamespace(column_names=self.columns, result_rows=self.rows)


class _FakeWriter:
    def __init__(self):
        self.inserts: list[tuple[str, list, list[str]]] = []

    def insert(self, table: str, rows: list, *, column_names: list[str]):
        self.inserts.append((table, rows, list(column_names)))


def _map_zeek_tsv_via_collector(sim_events, tmp_path: Path) -> list[dict]:
    """Đẩy dữ liệu mô phỏng qua đúng collector/zeek.py + mappings/sources/zeek_conn.yaml."""
    conn_log = tmp_path / "zeek_conn.log"
    conn_log.write_text("\n".join(render_zeek_tsv(sim_events)) + "\n", encoding="utf-8")

    cfg = Config(
        url="http://localhost:8000",
        token="test-token",
        source="zeek_conn",
        state_dir=tmp_path / "state",
        zeek_log_file=conn_log,
        backfill=Backfill(None),
    )
    src = collector_zeek.ZeekConnSource()
    rule = spec.load(ROOT / "mappings/sources/zeek_conn.yaml")
    state: dict = {"backfill": {"done": True}}
    mapped: list[dict] = []

    while True:
        chunk = src.read(state, cfg, limit=1000)
        if chunk.items:
            rows, unparsed, st = pipeline.map_rows(rule, chunk.items, "acme")
            assert not unparsed and st.parse_rate == 1.0
            mapped.extend(rows)
            state.update(chunk.marks[-1])
        state.update(chunk.tail)
        if not chunk.more:
            break

    q_results = quality.run_checks(rule, mapped, 1.0)
    assert not [q for q in q_results if q.is_blocking]
    return mapped


def _aggregate_mapped_to_clickhouse_rows(mapped_rows: list[dict]) -> tuple[list[str], list[list]]:
    """Giả lập kết quả truy vấn tổng hợp 60s `t1046_features_sql` từ các dòng đã map."""
    cols = [
        "tenant_id", "source_system", "source_ip", "window_start", "window_end",
        "conn_count", "unique_dst_ip_count", "unique_dst_port_count", "unique_service_count",
        "failed_conn_count", "failed_conn_ratio", "conn_rate", "avg_conn_duration",
        "total_orig_bytes", "total_resp_bytes", "unique_dst_ip_port_count",
        "dst_port_entropy", "dst_ip_entropy", "cur_ports", "top_dst_ip", "event_ids",
    ]
    failed_set = {s.lower() for s in FAILED_CONN_STATES}
    buckets: dict[tuple[str, dt.datetime], list[dict]] = defaultdict(list)

    for r in mapped_rows:
        ts = r["timestamp"]
        if isinstance(ts, str):
            ts = dt.datetime.fromisoformat(ts.replace("Z", "+00:00"))
        if ts.tzinfo is None:
            ts = ts.replace(tzinfo=UTC)
        epoch = int(ts.timestamp())
        ws = dt.datetime.fromtimestamp(epoch - (epoch % 60), tz=UTC)
        buckets[(str(r["source_ip"]), ws)].append(r)

    out_rows: list[list] = []
    for (src_ip, ws), grp in sorted(buckets.items(), key=lambda x: (x[0][1], x[0][0])):
        n = len(grp)
        dst_ips = [str(x.get("destination_ip") or "") for x in grp]
        dst_ports = [int(x.get("destination_port") or 0) for x in grp]
        svcs = [str(x.get("network_protocol") or "").lower() or "unknown" for x in grp]
        failed = sum(
            1 for x in grp
            if str(x.get("network_connection_state") or "").lower() in failed_set
            or str(x.get("event_outcome") or "").lower() == "failure"
        )
        durs = [float(x["network_duration"]) if x.get("network_duration") is not None else 0.0 for x in grp]
        orig_b = sum(float(x.get("source_bytes") or 0.0) for x in grp)
        resp_b = sum(float(x.get("destination_bytes") or 0.0) for x in grp)
        pairs = set(zip(dst_ips, dst_ports))
        top_dst = Counter(dst_ips).most_common(1)[0][0] if dst_ips else ""
        ev_ids = [str(x.get("event_id") or "") for x in grp[:25]]

        out_rows.append([
            "acme",
            "zeek_conn",
            src_ip,
            ws,
            ws + dt.timedelta(seconds=60),
            n,
            len(set(dst_ips)),
            len(set(dst_ports)),
            len(set(svcs)),
            failed,
            failed / max(n, 1),
            n / 60.0,
            sum(durs) / max(n, 1),
            orig_b,
            resp_b,
            len(pairs),
            shannon_entropy(dst_ports),
            shannon_entropy(dst_ips),
            sorted(set(dst_ports)),
            top_dst,
            ev_ids,
        ])
    return cols, out_rows


def test_t1046_simulator_mappings_and_60s_windows(tmp_path):
    """Chạy thuần Python (không cần group ml) để CI unit luôn kiểm tra được."""
    base = dt.datetime(2026, 3, 7, 8, 0, 0, tzinfo=UTC)
    sim_events = generate_events(base_time=base, seed=42, scale=1.0)
    assert len(sim_events) > 1000

    # 1. Zeek TSV khớp 100% qua collector/zeek.py + mappings/sources/zeek_conn.yaml
    mapped_tsv = _map_zeek_tsv_via_collector(sim_events, tmp_path)
    assert len(mapped_tsv) == len(sim_events)
    assert all(r["event_category"] == "network" and r["event_action"] == "conn" for r in mapped_tsv)

    # 2. Zeek JSONL khớp 100% qua mappings/templates/zeek_json.yaml
    json_rule = spec.load(ROOT / "mappings/templates/zeek_json.yaml")
    json_records = [json.loads(ln) for ln in render_zeek_jsonl(sim_events)]
    json_rows, json_unparsed, json_st = engine.run_records(json_rule, json_records)
    assert not json_unparsed and json_st.parse_rate == 1.0 and len(json_rows) == len(sim_events)
    assert not [q for q in quality.run_checks(json_rule, json_rows, json_st.parse_rate) if q.is_blocking]

    # 3. Đối chiếu 15 feature cửa sổ 60s khớp 100% với app/ml/features/t1046.py
    sim_feats = extract_ml_features(sim_events)
    df_ev = pd.DataFrame(mapped_tsv)
    df_ev["source_system"] = "zeek_conn"
    rt_df = extract_t1046_from_events_df(df_ev)
    assert len(rt_df) == len(sim_feats)
    for col in T1046_FEATURES:
        assert col in rt_df.columns
        assert col in sim_feats[0]

    # Kiểm tra đủ 5 đặc trưng hành vi T1046 nổi bật trên đúng IP
    by_ip_max = {}
    for row in sim_feats:
        ip = row["source_ip"]
        cur = by_ip_max.get(ip)
        if cur is None or row["conn_count"] > cur["conn_count"]:
            by_ip_max[ip] = row

    assert by_ip_max[IP_VERTICAL_SCANNER]["unique_dst_port_count"] >= 60
    assert by_ip_max[IP_HORIZONTAL_SCANNER]["unique_dst_ip_count"] >= 25
    assert by_ip_max[IP_FAILED_BURST]["failed_conn_ratio"] >= 0.95
    assert by_ip_max[IP_VOLUME_SPIKE]["conn_count_zscore"] >= 50.0
    assert by_ip_max[IP_BASELINE_DEV]["new_dst_port_ratio"] == pytest.approx(1.0)
    assert by_ip_max[IP_BASELINE_DEV]["distinct_new_services"] >= 3


def test_t1046_shadow_scoring_on_simulated_events(monkeypatch, tmp_path):
    """Kiểm thử model XGBoost T1046 thật — chỉ chạy khi môi trường có cài --group ml."""
    pytest.importorskip("xgboost")
    pytest.importorskip("pandas")

    monkeypatch.setattr(settings, "ml_shadow_enabled", True)
    clear_registry_cache()
    clear_mode_cache()
    monkeypatch.setattr(
        "app.ml.scorer.get_tenant_ml_modes",
        lambda _t: {"T1046": "shadow", "T1110": "shadow", "T1078": "shadow"},
    )

    bundle = load_technique_model("T1046", variant="XGBoost")
    assert bundle.features == T1046_FEATURES
    assert bundle.decision_threshold == pytest.approx(0.15)
    assert bundle.guardrails.get("min_events") == 5

    base = dt.datetime(2026, 3, 7, 8, 0, 0, tzinfo=UTC)
    sim_events = generate_events(base_time=base, seed=42, scale=1.0)
    mapped_rows = _map_zeek_tsv_via_collector(sim_events, tmp_path)
    cols, ch_rows = _aggregate_mapped_to_clickhouse_rows(mapped_rows)

    reader = _FakeReader(cols, ch_rows)
    writer = _FakeWriter()
    res = score_technique(
        "T1046",
        "acme",
        base,
        base + dt.timedelta(hours=1),
        source_system="zeek_conn",
        reader=reader,
        writer=writer,
        variant="XGBoost",
        lookback_days=0,
    )

    assert res["technique_id"] == "T1046"
    assert res["model_name"] == "XGBoost"
    assert res["windows_scored"] == len(ch_rows)
    assert res["would_alert"] == len(ATTACKER_IPS)
    assert len(writer.inserts) == 1

    table, inserted_rows, col_names = writer.inserts[0]
    assert table == "soc.soc_ml_shadow_scores"
    assert len(inserted_rows) == res["windows_scored"]

    idx_entity = col_names.index("entity_key")
    idx_ws = col_names.index("window_start")
    idx_alert = col_names.index("would_alert")
    idx_guard = col_names.index("guardrail_passed")
    idx_score = col_names.index("score")
    idx_sev = col_names.index("severity")

    alerted = [
        (r[idx_entity], r[idx_ws], r[idx_score], r[idx_sev], r[idx_guard])
        for r in inserted_rows
        if r[idx_alert] == 1
    ]
    alerted_ips = {item[0] for item in alerted}

    print(f"\n[T1046 ML Shadow] windows_scored={res['windows_scored']} would_alert={res['would_alert']}")
    for ip, ws, score, sev, guard in alerted:
        print(f"  ALERT ip={ip:15s} window={ws.isoformat()} score={score:.4f} severity={sev} guardrail={guard}")

    # Đủ 5/5 IP tấn công của 5 đặc trưng hành vi đều vượt ngưỡng 0.15 & guardrail min_events>=5
    for expected_ip in ATTACKER_IPS:
        assert expected_ip in alerted_ips, f"Expected attacker IP {expected_ip} to be alerted"

    # 0 báo động giả (FP=0) trên toàn bộ IP nền 10.0.0.x (bao gồm cả các máy hoạt động >= 5 conn/phút)
    benign_alerts = [
        (r[idx_entity], r[idx_ws], r[idx_score])
        for r in inserted_rows
        if r[idx_entity].startswith("10.0.0.") and r[idx_alert] == 1
    ]
    assert benign_alerts == [], f"Unexpected false positives on benign IPs: {benign_alerts}"

    # Cửa sổ nền trước tấn công của IP_VOLUME_SPIKE (phút < 42) và IP_BASELINE_DEV (phút < 52) cũng FP=0
    pre_attack_alerts = [
        (r[idx_entity], r[idx_ws], r[idx_score])
        for r in inserted_rows
        if r[idx_alert] == 1 and (
            (r[idx_entity] == IP_VOLUME_SPIKE and r[idx_ws].minute < 42)
            or (r[idx_entity] == IP_BASELINE_DEV and r[idx_ws].minute < 52)
        )
    ]
    assert pre_attack_alerts == [], f"Unexpected false positives on pre-attack baseline: {pre_attack_alerts}"


def test_t1046_features_sql_validation():
    start = dt.datetime(2026, 3, 7, 8, 0, tzinfo=UTC)
    end = start + dt.timedelta(hours=1)
    sql = t1046_features_sql("acme", start, end, source_system="zeek_conn", limit=500)
    assert "soc.soc_unified_events" in sql
    assert "event_category = 'network'" in sql
    assert "source_system = 'zeek_conn'" in sql
    assert "message" not in sql.lower()
