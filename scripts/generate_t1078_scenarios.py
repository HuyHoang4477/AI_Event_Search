"""Generate offline synthetic authentication scenarios for T1078 evaluation.

The script writes normalized event JSONL and 300-second feature windows. It
never connects to an authentication service or sends network traffic.

Example:
    uv run python scripts/generate_t1078_scenarios.py --seed 42
    uv run --group ml python scripts/generate_t1078_scenarios.py \
        --model-bundle models/t1078_detector_bundle.joblib
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import json
import math
import random
import statistics
from collections import defaultdict
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUTPUT_DIR = ROOT / "data" / "processed" / "t1078_sensitivity"
WINDOW_SECONDS = 300
DATASET_NAME = "synthetic_t1078"
SOURCE_SYSTEM = "linux_auth_log"
FEATURE_COLUMNS = (
    "total_session_count",
    "success_login_count",
    "failed_login_count",
    "success_login_ratio",
    "session_rate",
    "unique_dst_ip_count",
    "unique_dst_port_count",
    "dst_ip_entropy",
    "dst_port_entropy",
    "duration_mean",
    "orig_bytes_mean",
    "resp_bytes_mean",
    "off_hours_ratio",
    "inter_arrival_time_std",
    "is_first_seen_ip",
    "session_count_zscore",
)

SCENARIOS = (
    {
        "scenario_id": "new_source_ip",
        "scenario_name": "Tài khoản đăng nhập từ IP mới",
        "expected_label": "T1078",
        "description": "Tài khoản quen thuộc đăng nhập thành công từ IP chưa thấy.",
    },
    {
        "scenario_id": "off_hours_login",
        "scenario_name": "Đăng nhập thành công ngoài giờ",
        "expected_label": "T1078",
        "description": "Đăng nhập thành công lúc 02:15 UTC.",
    },
    {
        "scenario_id": "one_account_many_ips",
        "scenario_name": "Một tài khoản từ nhiều IP",
        "expected_label": "T1078",
        "description": "Cùng tài khoản đăng nhập thành công từ năm IP nguồn.",
    },
    {
        "scenario_id": "activity_burst",
        "scenario_name": "Tăng đột biến hoạt động",
        "expected_label": "T1078",
        "description": "Hoạt động tăng mạnh sau nhiều cửa sổ có lưu lượng thấp.",
    },
    {
        "scenario_id": "failures_then_success",
        "scenario_name": "Đăng nhập thành công sau nhiều lần thất bại",
        "expected_label": "T1078",
        "description": "Một chuỗi đăng nhập thất bại được tiếp nối bằng thành công.",
    },
    {
        "scenario_id": "normal_login_control",
        "scenario_name": "Đối chứng đăng nhập bình thường",
        "expected_label": "none",
        "description": "Hoạt động đăng nhập ổn định trong giờ làm việc.",
    },
)
SCENARIO_BY_ID = {scenario["scenario_id"]: scenario for scenario in SCENARIOS}
BASE_TIME = dt.datetime(2026, 3, 9, tzinfo=dt.timezone.utc)


def _at(hour: int, minute: int, second: int = 0) -> dt.datetime:
    return BASE_TIME.replace(hour=hour, minute=minute, second=second)


def generate_events(seed: int = 42) -> list[dict[str, Any]]:
    """Create reproducible event records using documentation/private IP ranges."""
    rng = random.Random(seed)
    events: list[dict[str, Any]] = []
    next_id = 1

    def add_event(
        scenario_id: str,
        source_ip: str,
        account: str,
        timestamp: dt.datetime,
        outcome: str,
        *,
        target_window: bool,
    ) -> None:
        nonlocal next_id
        is_success = outcome == "success"
        events.append(
            {
                "event_id": f"t1078-{next_id:05d}",
                "event_timestamp": timestamp.isoformat(),
                "scenario_id": scenario_id,
                "scenario_name": SCENARIO_BY_ID[scenario_id]["scenario_name"],
                "target_window": target_window,
                "account": account,
                "source_ip": source_ip,
                "destination_ip": "10.10.0.5",
                "destination_port": 22,
                "auth_outcome": outcome,
                "duration": round(rng.uniform(1.0, 15.0) if is_success else rng.uniform(0.1, 1.0), 3),
                "orig_bytes": rng.randint(100, 800) if is_success else 0,
                "resp_bytes": rng.randint(100, 1200) if is_success else 0,
                "source_system": SOURCE_SYSTEM,
                "dataset_name": DATASET_NAME,
                "expected_label": (
                    SCENARIO_BY_ID[scenario_id]["expected_label"]
                    if target_window
                    else "none"
                ),
            }
        )
        next_id += 1

    def add_history(
        scenario_id: str,
        source_ip: str,
        account: str,
        target_time: dt.datetime,
        counts: tuple[int, ...] = (1, 1, 1, 1),
    ) -> None:
        for window_index, count in enumerate(counts):
            window_time = target_time - dt.timedelta(
                seconds=WINDOW_SECONDS * (len(counts) - window_index)
            )
            for event_index in range(count):
                add_event(
                    scenario_id,
                    source_ip,
                    account,
                    window_time + dt.timedelta(seconds=event_index * 20 + 5),
                    "success",
                    target_window=False,
                )

    # A known source establishes the account's normal pattern; the target IP
    # deliberately has no history and uses a documentation-only address.
    new_ip_time = _at(9, 5)
    add_history("new_source_ip", "10.0.0.10", "alice", new_ip_time)
    add_event(
        "new_source_ip", "198.51.100.10", "alice", new_ip_time, "success",
        target_window=True,
    )

    off_hours_time = _at(2, 15)
    add_history("off_hours_login", "192.0.2.20", "bob", off_hours_time)
    add_event(
        "off_hours_login", "192.0.2.20", "bob", off_hours_time, "success",
        target_window=True,
    )

    multi_ip_time = _at(10, 0)
    for suffix in range(21, 26):
        add_event(
            "one_account_many_ips", f"198.51.100.{suffix}", "carol",
            multi_ip_time + dt.timedelta(seconds=suffix - 20), "success",
            target_window=True,
        )

    burst_time = _at(11, 0)
    burst_ip = "198.51.100.30"
    add_history("activity_burst", burst_ip, "dana", burst_time, (1, 2, 1, 2, 1, 2))
    for event_index in range(12):
        add_event(
            "activity_burst", burst_ip, "dana",
            burst_time + dt.timedelta(seconds=event_index * 20 + 5), "success",
            target_window=True,
        )

    failures_time = _at(3, 15)
    failures_ip = "198.51.100.40"
    add_history("failures_then_success", failures_ip, "erin", failures_time)
    for event_index in range(8):
        add_event(
            "failures_then_success", failures_ip, "erin",
            failures_time + dt.timedelta(seconds=event_index * 15 + 5), "failed",
            target_window=True,
        )
    add_event(
        "failures_then_success", failures_ip, "erin",
        failures_time + dt.timedelta(seconds=180), "success", target_window=True,
    )

    control_time = _at(10, 15)
    control_ip = "192.0.2.60"
    add_history("normal_login_control", control_ip, "frank", control_time)
    for event_index in range(2):
        add_event(
            "normal_login_control", control_ip, "frank",
            control_time + dt.timedelta(seconds=event_index * 120 + 10), "success",
            target_window=True,
        )

    ordered = sorted(events, key=lambda row: row["event_timestamp"])
    for record_id, event in enumerate(ordered, start=1):
        event["record_id"] = record_id
    return ordered


def _entropy(values: list[Any]) -> float:
    counts: dict[Any, int] = {}
    for value in values:
        counts[value] = counts.get(value, 0) + 1
    total = len(values)
    return -sum((count / total) * math.log2(count / total) for count in counts.values())


def make_feature_windows(events: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Aggregate events using the T1078 notebook's 300-second feature schema."""
    grouped: dict[tuple[str, str, dt.datetime], list[dict[str, Any]]] = defaultdict(list)
    for event in events:
        timestamp = dt.datetime.fromisoformat(event["event_timestamp"])
        epoch = int(timestamp.timestamp())
        window_start = dt.datetime.fromtimestamp(
            epoch - epoch % WINDOW_SECONDS, tz=dt.timezone.utc
        )
        key = (event["dataset_name"], event["source_ip"], window_start)
        grouped[key].append(event)

    windows: list[dict[str, Any]] = []
    history_counts: dict[tuple[str, str], list[int]] = {}
    for (dataset_name, source_ip, window_start), rows in sorted(
        grouped.items(), key=lambda item: (item[0][0], item[0][1], item[0][2])
    ):
        outcomes = [row["auth_outcome"] for row in rows]
        successes = outcomes.count("success")
        failures = outcomes.count("failed")
        count = len(rows)
        timestamps = sorted(
            dt.datetime.fromisoformat(row["event_timestamp"]).timestamp()
            for row in rows
        )
        intervals = [
            timestamps[index] - timestamps[index - 1]
            for index in range(1, len(timestamps))
        ]
        off_hours = sum(
            (dt.datetime.fromisoformat(row["event_timestamp"]).hour < 7)
            or (dt.datetime.fromisoformat(row["event_timestamp"]).hour >= 20)
            or (dt.datetime.fromisoformat(row["event_timestamp"]).weekday() >= 5)
            for row in rows
        )
        history_key = (dataset_name, source_ip)
        past = history_counts.get(history_key)
        if past:
            mean = statistics.mean(past)
            deviation = statistics.pstdev(past) if len(past) >= 2 else 0.0
            zscore = (count - mean) / deviation if deviation > 0 else 0.0
            first_seen = 0
            past.append(count)
        else:
            zscore = 0.0
            first_seen = 1
            history_counts[history_key] = [count]

        scenario_ids = {row["scenario_id"] for row in rows}
        if len(scenario_ids) != 1:
            raise ValueError(f"Mixed scenarios in a source-IP window: {scenario_ids}")
        scenario_id = next(iter(scenario_ids))
        target_rows = [row for row in rows if row["target_window"]]
        destination_ips = [row["destination_ip"] for row in rows]
        destination_ports = [row["destination_port"] for row in rows]
        windows.append(
            {
                "scenario_id": scenario_id,
                "scenario_name": SCENARIO_BY_ID[scenario_id]["scenario_name"],
                "source_ip": source_ip,
                "window_start": window_start.isoformat(),
                "window_seconds": WINDOW_SECONDS,
                "is_target_window": bool(target_rows),
                "expected_label": (
                    target_rows[0]["expected_label"] if target_rows else "none"
                ),
                "total_session_count": count,
                "success_login_count": successes,
                "failed_login_count": failures,
                "success_login_ratio": successes / count,
                "session_rate": count / WINDOW_SECONDS,
                "unique_dst_ip_count": len(set(destination_ips)),
                "unique_dst_port_count": len(set(destination_ports)),
                "dst_ip_entropy": _entropy(destination_ips),
                "dst_port_entropy": _entropy(destination_ports),
                "duration_mean": statistics.mean(row["duration"] for row in rows),
                "orig_bytes_mean": statistics.mean(row["orig_bytes"] for row in rows),
                "resp_bytes_mean": statistics.mean(row["resp_bytes"] for row in rows),
                "off_hours_ratio": off_hours / count,
                "inter_arrival_time_std": (
                    statistics.pstdev(intervals) if len(intervals) >= 2 else 0.0
                ),
                "is_first_seen_ip": first_seen,
                "session_count_zscore": zscore,
            }
        )
    return windows


def make_native_logs(
    events: list[dict[str, Any]],
) -> tuple[list[str], list[dict[str, Any]]]:
    """Render events as OpenSSH auth.log lines and Windows Security JSON records."""
    linux_lines: list[str] = []
    windows_events: list[dict[str, Any]] = []
    backslash = chr(92)
    for sequence, event in enumerate(events, start=1):
        record_id = event.get("record_id", sequence)
        timestamp = dt.datetime.fromisoformat(event["event_timestamp"])
        outcome = event["auth_outcome"]
        success = outcome == "success"
        result = "Accepted" if success else "Failed"
        linux_timestamp = (
            f"{timestamp.strftime('%b')} {timestamp.day:2d} "
            f"{timestamp.strftime('%H:%M:%S')}"
        )
        source_port = 40000 + record_id
        linux_lines.append(
            f"{linux_timestamp} linux-lab sshd[{5000 + record_id}]: "
            f"{result} password for {event['account']} from "
            f"{event['source_ip']} port {source_port} ssh2"
        )
        windows_event: dict[str, Any] = {
            "EventCode": "4624" if success else "4625",
            "TimeCreated": timestamp.isoformat().replace("+00:00", "Z"),
            "Computer": "WIN-LAB01",
            "TargetUserName": f"LAB{backslash}{event['account']}",
            "TargetDomainName": "LAB",
            "LogonType": "3",
            "IpAddress": event["source_ip"],
            "IpPort": str(source_port),
            "AuthenticationPackageName": "Negotiate",
            "WorkstationName": "LINUX-LAB",
            "ProcessName": (
                f"C:{backslash}Windows{backslash}System32{backslash}"
                f"{'lsass.exe' if success else 'svchost.exe'}"
            ),
            "RecordId": record_id,
        }
        if not success:
            windows_event.update(
                {"Status": "0xC000006D", "SubStatus": "0xC000006A"}
            )
        windows_events.append(windows_event)
    return linux_lines, windows_events


def _write_jsonl(path: Path, rows: list[dict[str, Any]]) -> None:
    with path.open("w", encoding="utf-8", newline="\n") as output:
        for row in rows:
            output.write(json.dumps(row, ensure_ascii=False) + "\n")


def _write_csv(path: Path, rows: list[dict[str, Any]]) -> None:
    if not rows:
        raise ValueError(f"Refusing to write an empty CSV: {path}")
    with path.open("w", encoding="utf-8", newline="") as output:
        writer = csv.DictWriter(output, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def _score_with_bundle(
    windows: list[dict[str, Any]], bundle_path: Path
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    try:
        import joblib
        import pandas as pd
    except ImportError as exc:
        raise RuntimeError(
            "Scoring needs the optional ML dependencies; run with `uv run --group ml`."
        ) from exc

    bundle = joblib.load(bundle_path)
    if not isinstance(bundle, dict) or not {"model", "feature_columns", "optimal_threshold"} <= bundle.keys():
        raise ValueError("Model bundle must contain model, feature_columns, and optimal_threshold.")
    feature_columns = bundle["feature_columns"]
    missing = set(feature_columns) - set(FEATURE_COLUMNS)
    if missing:
        raise ValueError(f"Model requests unsupported T1078 features: {sorted(missing)}")
    frame = pd.DataFrame(
        [{column: window[column] for column in feature_columns} for window in windows],
        columns=feature_columns,
    )
    probabilities = bundle["model"].predict_proba(frame)[:, 1]
    threshold = float(bundle["optimal_threshold"])
    scored = [
        {
            **window,
            "probability": float(probability),
            "detected": bool(probability >= threshold),
        }
        for window, probability in zip(windows, probabilities)
    ]

    scenario_results = []
    target_windows = [row for row in scored if row["is_target_window"]]
    for scenario in SCENARIOS:
        case_windows = [
            row for row in target_windows if row["scenario_id"] == scenario["scenario_id"]
        ]
        detected = any(row["detected"] for row in case_windows)
        scenario_results.append(
            {
                "scenario_id": scenario["scenario_id"],
                "expected_label": scenario["expected_label"],
                "detected": detected,
                "target_windows": len(case_windows),
                "max_probability": max(
                    (row["probability"] for row in case_windows), default=None
                ),
            }
        )

    attacks = [row for row in scenario_results if row["expected_label"] == "T1078"]
    benign = [row for row in scenario_results if row["expected_label"] == "none"]
    summary = {
        "threshold": threshold,
        "attack_scenarios": len(attacks),
        "detected_attack_scenarios": sum(row["detected"] for row in attacks),
        "scenario_sensitivity": (
            sum(row["detected"] for row in attacks) / len(attacks) if attacks else None
        ),
        "benign_scenarios": len(benign),
        "false_alert_scenarios": sum(row["detected"] for row in benign),
        "benign_false_alert_rate": (
            sum(row["detected"] for row in benign) / len(benign) if benign else None
        ),
        "scenario_results": scenario_results,
    }
    return scored, summary


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=42, help="Seed for reproducible event values.")
    parser.add_argument(
        "--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR,
        help=f"Output directory (default: {DEFAULT_OUTPUT_DIR})",
    )
    parser.add_argument(
        "--model-bundle", type=Path,
        help="Optional T1078 joblib bundle to score generated windows.",
    )
    args = parser.parse_args()
    if args.model_bundle is not None and not args.model_bundle.is_file():
        parser.error(f"Model bundle does not exist: {args.model_bundle}")

    events = generate_events(args.seed)
    windows = make_feature_windows(events)
    linux_lines, windows_events = make_native_logs(events)
    args.output_dir.mkdir(parents=True, exist_ok=True)
    _write_jsonl(args.output_dir / "events.jsonl", events)
    _write_jsonl(args.output_dir / "scenarios.jsonl", list(SCENARIOS))
    _write_csv(args.output_dir / "windows.csv", windows)
    (args.output_dir / "linux-auth.log").write_text(
        "\n".join(linux_lines) + "\n", encoding="utf-8"
    )
    _write_jsonl(args.output_dir / "windows-security.jsonl", windows_events)
    print(
        f"Generated {len(events)} offline events, {len(windows)} feature windows, "
        f"and Linux/Windows source-format logs in {args.output_dir}"
    )

    if args.model_bundle is not None:
        scored, summary = _score_with_bundle(windows, args.model_bundle)
        _write_csv(args.output_dir / "scores.csv", scored)
        summary_path = args.output_dir / "summary.json"
        summary_path.write_text(
            json.dumps(summary, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        print(
            f"Scenario sensitivity: {summary['detected_attack_scenarios']}/"
            f"{summary['attack_scenarios']} | benign false alerts: "
            f"{summary['false_alert_scenarios']}/{summary['benign_scenarios']}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
