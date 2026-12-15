"""Unit & integration tests for scripts/zeek_t1046/generate_conn_log.py.

Verifies:
  1. Quantitative properties of all 5 MITRE ATT&CK T1046 behavioral indicators
     plus benign office/server baseline traffic on Zeek conn.log.
  2. Baseline sanity check (`evaluate_rule_baseline`) achieves Precision=1.0,
     Recall=1.0, F1=1.0, FP=0 across default and scaled runs (`--scale`, `--seed`).
  3. CLI `--out-dir` & `--verify-mappings` produce clean UTF-8 LF files
     (`zeek_conn.log`, `zeek_conn.jsonl`, `t1046_ground_truth.jsonl`,
     `t1046_features_60s.csv`) that parse 100% (`unparsed=0`, `blocking_errors=0`)
     through `collector/zeek.py`, `mappings/sources/zeek_conn.yaml`, and
     `mappings/templates/zeek_json.yaml`.
  4. Dynamic `#fields` alignment in `--append-to` for real Zeek 9.x `conn.log`
     (extra `ip_proto` column) with unique UIDs across repeated runs.
  5. Exact 15-feature parity between `extract_ml_features` and
     `app/ml/features/t1046.py:extract_t1046_from_events_df`.
"""

from __future__ import annotations

import csv
import datetime as dt
import json
import pathlib

import pandas as pd
import pytest
import yaml

from app.data import pipeline
from app.data.mapping import spec, templates
from app.ml.features.t1046 import extract_t1046_from_events_df
from app.ml.registry import T1046_FEATURES
from collector import zeek as collector_zeek
from collector.common import Backfill, Config
from scripts.zeek_t1046 import generate_conn_log as gen_mod

ROOT = pathlib.Path(__file__).resolve().parents[1]
ZEEK_CONN_YAML = ROOT / "mappings" / "sources" / "zeek_conn.yaml"
ZEEK_JSON_YAML = ROOT / "mappings" / "templates" / "zeek_json.yaml"
UTC = dt.timezone.utc


def test_all_five_t1046_indicators_and_rule_sanity_check():
    base = dt.datetime(2026, 3, 7, 8, 0, 0, tzinfo=UTC)
    events = gen_mod.generate_events(base_time=base, seed=42, scale=1.0)
    assert len(events) > 1000

    by_scen: dict[str, list[gen_mod.ConnEvent]] = {}
    for e in events:
        by_scen.setdefault(e.scenario, []).append(e)

    assert set(gen_mod.ALL_ATTACK_SCENARIOS).issubset(by_scen)
    assert "benign" in by_scen

    # 1. Một IP kết nối đến nhiều port khác nhau
    vert = by_scen["many_ports_single_ip"]
    assert {e.source_ip for e in vert} == {gen_mod.IP_VERTICAL_SCANNER}
    assert len({e.destination_ip for e in vert}) == 1
    assert len({e.destination_port for e in vert}) >= 60
    assert (max(e.ts for e in vert) - min(e.ts for e in vert)) <= 60.0
    assert sum(1 for e in vert if e.conn_state in gen_mod.FAILED_CONN_STATES) / len(vert) >= 0.90

    # 2. Một IP kết nối đến nhiều host trong thời gian ngắn
    horiz = by_scen["many_hosts_short_time"]
    assert {e.source_ip for e in horiz} == {gen_mod.IP_HORIZONTAL_SCANNER}
    assert len({e.destination_ip for e in horiz}) >= 25
    assert (max(e.ts for e in horiz) - min(e.ts for e in horiz)) <= 60.0

    # 3. Nhiều kết nối có trạng thái thất bại
    failed = by_scen["failed_connections_burst"]
    assert {e.source_ip for e in failed} == {gen_mod.IP_FAILED_BURST}
    assert len(failed) >= 90
    failed_only = [e for e in failed if e.conn_state in gen_mod.FAILED_CONN_STATES]
    assert len(failed_only) / len(failed) >= 0.95
    assert {"S0", "REJ", "RSTO", "RSTOS0"}.issubset({e.conn_state for e in failed_only})
    assert all(e.resp_bytes == 0 for e in failed_only)

    # 4. Số lượng kết nối tăng đột biến so với baseline của chính IP đó
    spike_base = [e for e in by_scen["benign"] if e.source_ip == gen_mod.IP_VOLUME_SPIKE]
    spike_atk = by_scen["connection_volume_spike"]
    assert len(spike_base) >= 80
    assert len(spike_atk) >= 180

    # 5. Hành vi truy cập dịch vụ khác biệt đáng kể so với baseline
    dev_base = [e for e in by_scen["benign"] if e.source_ip == gen_mod.IP_BASELINE_DEV]
    dev_atk = by_scen["baseline_service_deviation"]
    dev_base_ports = {e.destination_port for e in dev_base}
    dev_atk_ports = {e.destination_port for e in dev_atk}
    assert dev_base_ports == {53, 80, 443}
    assert len(dev_atk_ports) >= 24
    assert dev_base_ports.isdisjoint(dev_atk_ports)
    dev_base_svcs = {e.service for e in dev_base if e.service}
    dev_atk_svcs = {e.service for e in dev_atk if e.service}
    assert dev_atk_svcs and dev_base_svcs.isdisjoint(dev_atk_svcs)

    # Rule baseline sanity check: Precision=1.0, Recall=1.0, F1=1.0, FP=0
    feats = gen_mod.extract_ml_features(events)
    stats = gen_mod.evaluate_rule_baseline(feats)
    assert stats["tp"] == 5 and stats["fp"] == 0 and stats["fn"] == 0
    assert stats["precision"] == 1.0 and stats["recall"] == 1.0 and stats["f1"] == 1.0


def test_scale_and_seed_reproducibility():
    base = dt.datetime(2026, 3, 7, 8, 0, 0, tzinfo=UTC)
    ev_a = gen_mod.generate_events(base_time=base, seed=123, scale=2.0)
    ev_b = gen_mod.generate_events(base_time=base, seed=123, scale=2.0)
    assert gen_mod.render_zeek_tsv(ev_a) == gen_mod.render_zeek_tsv(ev_b)

    ev_1x = gen_mod.generate_events(base_time=base, seed=123, scale=1.0)
    atk_1x = sum(1 for e in ev_1x if e.is_attack == 1)
    atk_2x = sum(1 for e in ev_a if e.is_attack == 1)
    assert atk_2x > atk_1x * 1.7

    stats = gen_mod.evaluate_rule_baseline(gen_mod.extract_ml_features(ev_a))
    assert stats["fp"] == 0 and stats["fn"] == 0 and stats["f1"] == 1.0


def test_cli_verify_mappings_and_outputs(tmp_path):
    rc = gen_mod.main([
        "--out-dir", str(tmp_path),
        "--seed", "42",
        "--scale", "1.0",
        "--verify-mappings",
    ])
    assert rc == 0

    tsv_path = tmp_path / "zeek_conn.log"
    jsonl_path = tmp_path / "zeek_conn.jsonl"
    gt_path = tmp_path / "t1046_ground_truth.jsonl"
    csv_path = tmp_path / "t1046_features_60s.csv"
    for p in (tsv_path, jsonl_path, gt_path, csv_path):
        assert p.is_file() and p.stat().st_size > 0
        raw = p.read_bytes()
        assert not raw.startswith(b"\xef\xbb\xbf")
        assert b"\r\n" not in raw

    # JSONL tự khớp mẫu zeek_json.yaml
    jsonl_text = jsonl_path.read_text(encoding="utf-8")
    matched = templates.match(jsonl_text)
    assert matched and matched[0]["key"] == "zeek_json"

    # CSV có đủ 15 cột feature chuẩn T1046 + label + scenario
    with csv_path.open("r", encoding="utf-8", newline="") as fh:
        reader = csv.DictReader(fh)
        assert reader.fieldnames is not None
        for col in T1046_FEATURES:
            assert col in reader.fieldnames
        rows = list(reader)
    assert len(rows) > 100
    assert sum(int(r["label"]) for r in rows) == 5


def test_feature_parity_between_simulator_and_runtime_extractor(tmp_path):
    base = dt.datetime(2026, 3, 7, 8, 0, 0, tzinfo=UTC)
    events = gen_mod.generate_events(base_time=base, seed=7, scale=1.0)
    sim_feats = gen_mod.extract_ml_features(events)

    tsv_path = tmp_path / "conn.log"
    tsv_path.write_text("\n".join(gen_mod.render_zeek_tsv(events)) + "\n", encoding="utf-8")
    cfg = Config(
        url="http://localhost:8000",
        token="tok",
        source="zeek_conn",
        state_dir=tmp_path / "state",
        zeek_log_file=tsv_path,
        backfill=Backfill(None),
    )
    src = collector_zeek.ZeekConnSource()
    rule = spec.MappingRule.model_validate(yaml.safe_load(ZEEK_CONN_YAML.read_text(encoding="utf-8")))
    state: dict = {"backfill": {"done": True}}
    mapped = []
    while True:
        chunk = src.read(state, cfg, limit=1000)
        if chunk.items:
            rows, unparsed, _ = pipeline.map_rows(rule, chunk.items, "acme")
            assert not unparsed
            mapped.extend(rows)
            state.update(chunk.marks[-1])
        state.update(chunk.tail)
        if not chunk.more:
            break

    df_ev = pd.DataFrame(mapped)
    df_ev["source_system"] = "zeek_conn"
    rt_df = extract_t1046_from_events_df(df_ev)
    assert len(rt_df) == len(sim_feats)

    rt_by_key = {
        (r["source_ip"], r["window_start"].strftime("%Y-%m-%dT%H:%M:00Z")): r
        for r in rt_df.to_dict(orient="records")
    }
    for sim_row in sim_feats:
        rt_row = rt_by_key[(sim_row["source_ip"], sim_row["window_start"])]
        for col in T1046_FEATURES:
            assert sim_row[col] == pytest.approx(rt_row[col], rel=1e-4, abs=1e-4), (
                f"Mismatch on {col} for {sim_row['source_ip']} @ {sim_row['window_start']}: "
                f"sim={sim_row[col]} vs runtime={rt_row[col]}"
            )


def test_append_to_aligns_zeek9_fields_and_keeps_unique_uids(tmp_path):
    """--append-to trên file Zeek 9.x có cột ip_proto căn chỉnh 22/22 cột và parse 100%."""
    target = tmp_path / "conn.log"
    zeek9_header = (
        "#separator \\x09\n"
        "#set_separator\t,\n"
        "#empty_field\t(empty)\n"
        "#unset_field\t-\n"
        "#path\tconn\n"
        "#open\t2026-12-15-00-00-00\n"
        "#fields\tts\tuid\tid.orig_h\tid.orig_p\tid.resp_h\tid.resp_p\tproto\tservice\tduration\t"
        "orig_bytes\tresp_bytes\tconn_state\tlocal_orig\tlocal_resp\tmissed_bytes\thistory\t"
        "orig_pkts\torig_ip_bytes\tresp_pkts\tresp_ip_bytes\ttunnel_parents\tip_proto\n"
        "#types\ttime\tstring\taddr\tport\taddr\tport\tenum\tstring\tinterval\tcount\tcount\t"
        "string\tbool\tbool\tcount\tstring\tcount\tcount\tcount\tcount\tset[string]\tcount\n"
    )
    existing_row = (
        "1797000000.000000\tCExisting0000000001\t10.0.0.5\t40100\t192.0.2.40\t443\ttcp\tssl\t"
        "0.250000\t200\t800\tSF\tT\tF\t0\tShADadFf\t5\t460\t5\t1060\t(empty)\t6\n"
    )
    target.write_text(zeek9_header + existing_row, encoding="utf-8")

    base = dt.datetime(2026, 3, 7, 8, 0, 0, tzinfo=UTC)
    sample_events = gen_mod.generate_events(base_time=base, seed=42, scale=1.0)[:40]

    n1, cols1 = gen_mod.append_to_zeek_log(target, sample_events, shift_to_now=True)
    n2, cols2 = gen_mod.append_to_zeek_log(target, sample_events, shift_to_now=True)
    assert n1 == 40 and n2 == 40
    assert len(cols1) == 22 and cols1 == cols2 and cols1[-1] == "ip_proto"

    lines = target.read_text(encoding="utf-8").splitlines()
    assert len([ln for ln in lines if ln.startswith("#fields")]) == 1
    data_lines = [ln for ln in lines if not ln.startswith("#")]
    assert len(data_lines) == 81
    assert all(len(ln.split("\t")) == 22 for ln in data_lines)
    assert all(ln.split("\t")[-1] in {"6", "17"} for ln in data_lines)
    # Toàn bộ UID phải duy nhất kể cả khi nối 2 lần cùng tập sự kiện
    assert len({ln.split("\t")[1] for ln in data_lines}) == 81

    cfg = Config(
        url="http://localhost:8000",
        token="tok",
        source="zeek_conn",
        state_dir=tmp_path / "state",
        zeek_log_file=target,
        backfill=Backfill(None),
    )
    chunk = collector_zeek.ZeekConnSource().read({"backfill": {"done": True}}, cfg, limit=500)
    rule = spec.MappingRule.model_validate(yaml.safe_load(ZEEK_CONN_YAML.read_text(encoding="utf-8")))
    rows, unparsed, st = pipeline.map_rows(rule, chunk.items, "acme")
    assert not unparsed and st.parse_rate == 1.0 and len(rows) == 81
    assert rows[-1]["extra_fields"]["zeek.ip_proto"] in {"6", "17"}
