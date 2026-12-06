"""Train/evaluate the Network LightGBM on a source-IP-disjoint holdout.

This is a research evaluation of the checked-in UWF sample, not a production
approval. Split source IPs before windowing so an IP cannot leak across splits.
The input parquet is class-balanced by upstream sampling; projected precision
is therefore also reported at lower assumed attack prevalences.

Run with: uv run --group ml python scripts/evaluate_unified_network_holdout.py
"""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

import lightgbm as lgb
import numpy as np
import polars as pl
import sklearn
from sklearn.impute import SimpleImputer
from sklearn.metrics import (
    average_precision_score,
    confusion_matrix,
    f1_score,
    precision_score,
    recall_score,
    roc_auc_score,
)
from sklearn.model_selection import train_test_split
from sklearn.pipeline import Pipeline

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "notebooks/Unified_SOC_ML/02_unified_events_parquet/unified_network.parquet"
OUT = ROOT / "notebooks/Unified_SOC_ML/05_reports/network_group_holdout_eval.json"
FEATURES = [
    "connection_count",
    "unique_dst_ports",
    "connections_per_second",
    "failed_connection_ratio",
    "total_source_bytes",
    "total_destination_bytes",
    "avg_source_bytes",
    "std_source_bytes",
    "mean_duration",
    "std_duration",
    "dst_port_diversity",
    "dominant_dst_port",
]


def split_source_ips(events: pl.DataFrame) -> dict[str, set[str]]:
    """Make deterministic 60/20/20 host-disjoint splits, stratified by attack."""
    labels = (
        events.group_by("source_ip")
        .agg(pl.col("_gt_binary").max().alias("host_attack"))
        .sort("source_ip")
        .to_pandas()
    )
    train, remainder = train_test_split(
        labels, test_size=0.4, random_state=2026, stratify=labels["host_attack"]
    )
    validation, test = train_test_split(
        remainder,
        test_size=0.5,
        random_state=2027,
        stratify=remainder["host_attack"],
    )
    splits = {
        "train": set(train["source_ip"]),
        "validation": set(validation["source_ip"]),
        "test": set(test["source_ip"]),
    }
    if any(splits[a] & splits[b] for a, b in (("train", "validation"), ("train", "test"), ("validation", "test"))):
        raise RuntimeError("source_ip leaked across evaluation splits")
    return splits


def make_windows(events: pl.DataFrame, window_seconds: int) -> pl.DataFrame:
    """Reproduce the notebook's 12 Network window features and max event label."""
    valid = events.filter(
        pl.col("timestamp").is_not_null() & (pl.col("timestamp") > 0)
    )
    windows = (
        valid.with_columns(
            [
                (pl.col("timestamp") // window_seconds)
                .cast(pl.Int64)
                .alias("time_bucket"),
                (pl.col("outcome_state") != "ESTABLISHED_SUCCESS")
                .cast(pl.Int8)
                .alias("_failed"),
                pl.col("network_duration").fill_null(0.0).fill_nan(0.0),
                pl.col("source_bytes").fill_null(0.0).fill_nan(0.0),
                pl.col("destination_bytes").fill_null(0.0).fill_nan(0.0),
                pl.col("destination_port").fill_null(0.0).fill_nan(0.0),
            ]
        )
        .group_by(
            [
                "_dataset_name",
                "tenant_id",
                "source_system",
                "source_ip",
                "destination_ip",
                "time_bucket",
            ]
        )
        .agg(
            [
                pl.len().alias("connection_count"),
                pl.col("destination_port").n_unique().alias("unique_dst_ports"),
                (pl.len() / float(window_seconds)).alias("connections_per_second"),
                pl.col("_failed").mean().alias("failed_connection_ratio"),
                pl.col("source_bytes").sum().alias("total_source_bytes"),
                pl.col("destination_bytes").sum().alias("total_destination_bytes"),
                pl.col("source_bytes").mean().alias("avg_source_bytes"),
                pl.col("source_bytes").std().fill_null(0.0).alias("std_source_bytes"),
                pl.col("network_duration").mean().alias("mean_duration"),
                pl.col("network_duration").std().fill_null(0.0).alias("std_duration"),
                pl.col("destination_port")
                .mode()
                .first()
                .fill_null(0.0)
                .alias("dominant_dst_port"),
                pl.col("_gt_binary").max().alias("label"),
            ]
        )
        .with_columns(
            (
                pl.col("unique_dst_ports")
                / (pl.col("connection_count") + 1e-6)
            ).alias("dst_port_diversity")
        )
        .select(["_dataset_name", "source_ip", "label", *FEATURES])
    )
    return windows


def tune_threshold(
    y_true: np.ndarray, scores: np.ndarray, max_fpr: float = 0.01
) -> tuple[float, bool]:
    best_threshold, best_f1 = 0.5, -1.0
    fallback_threshold, fallback_f1 = 0.5, -1.0
    for threshold in np.linspace(0.1, 0.95, 35):
        predictions = scores >= threshold
        tn, fp, _, _ = confusion_matrix(y_true, predictions, labels=[0, 1]).ravel()
        fpr = fp / max(1, fp + tn)
        score = f1_score(y_true, predictions, zero_division=0)
        if score > fallback_f1:
            fallback_threshold, fallback_f1 = float(threshold), float(score)
        if fpr <= max_fpr and score > best_f1:
            best_threshold, best_f1 = float(threshold), float(score)
    if best_f1 >= 0:
        return best_threshold, True
    return fallback_threshold, False


def projected_precision(tpr: float, fpr: float, prevalence: float) -> float:
    true_positive_rate = tpr * prevalence
    false_positive_rate = fpr * (1.0 - prevalence)
    denominator = true_positive_rate + false_positive_rate
    return true_positive_rate / denominator if denominator else 0.0


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--window-seconds", type=int, default=30, choices=(10, 30))
    args = parser.parse_args()
    if not DATA.exists():
        raise SystemExit(f"Missing input parquet: {DATA}")

    source_columns = [
        "timestamp",
        "tenant_id",
        "source_system",
        "source_ip",
        "destination_ip",
        "destination_port",
        "network_duration",
        "source_bytes",
        "destination_bytes",
        "outcome_state",
        "_gt_binary",
        "_dataset_name",
    ]
    events = pl.read_parquet(DATA, columns=source_columns).filter(
        pl.col("source_ip").is_not_null() & (pl.col("source_ip") != "")
    )
    splits = split_source_ips(events)
    windows = make_windows(events, args.window_seconds).to_pandas()
    split_frames = {
        name: windows[windows["source_ip"].isin(hosts)]
        for name, hosts in splits.items()
    }
    train, validation, test = (
        split_frames["train"],
        split_frames["validation"],
        split_frames["test"],
    )

    model = Pipeline(
        [
            ("imputer", SimpleImputer(strategy="constant", fill_value=0.0)),
            (
                "classifier",
                lgb.LGBMClassifier(
                    n_estimators=200,
                    class_weight="balanced",
                    random_state=42,
                    n_jobs=-1,
                    verbose=-1,
                ),
            ),
        ]
    )
    started = time.perf_counter()
    model.fit(train[FEATURES], train["label"].to_numpy())
    fit_seconds = time.perf_counter() - started

    validation_scores = model.predict_proba(validation[FEATURES])[:, 1]
    validation_labels = validation["label"].to_numpy()
    threshold, validation_fpr_target_met = tune_threshold(
        validation_labels, validation_scores
    )
    validation_predictions = validation_scores >= threshold
    val_tn, val_fp, _, _ = confusion_matrix(
        validation_labels, validation_predictions, labels=[0, 1]
    ).ravel()
    validation_fpr = val_fp / max(1, val_fp + val_tn)
    inference_started = time.perf_counter()
    test_scores = model.predict_proba(test[FEATURES])[:, 1]
    inference_seconds = time.perf_counter() - inference_started
    y_true = test["label"].to_numpy()
    y_pred = test_scores >= threshold
    tn, fp, fn, tp = confusion_matrix(y_true, y_pred, labels=[0, 1]).ravel()
    tpr = tp / max(1, tp + fn)
    fpr = fp / max(1, fp + tn)
    prevalence = float(y_true.mean())

    result = {
        "evaluation": "source_ip_disjoint_holdout",
        "status": "research_only_not_production_approval",
        "input": str(DATA.relative_to(ROOT)),
        "input_sampling_note": "Each UWF source dataset was sampled to 120k benign and 80k attack events; prevalence is not production-representative.",
        "window_seconds": args.window_seconds,
        "feature_names": FEATURES,
        "split_seed": {"train_validation": 2026, "validation_test": 2027},
        "source_ip_counts": {name: len(hosts) for name, hosts in splits.items()},
        "attack_source_ip_counts": {
            name: int(events.filter(pl.col("source_ip").is_in(list(hosts))).group_by("source_ip").agg(pl.col("_gt_binary").max()).select(pl.col("_gt_binary").sum()).item())
            for name, hosts in splits.items()
        },
        "window_counts": {
            name: {"total": len(frame), "attack": int(frame["label"].sum())}
            for name, frame in split_frames.items()
        },
        "threshold": threshold,
        "validation_threshold_constraint_fpr": 0.01,
        "validation_fpr_target_met": validation_fpr_target_met,
        "validation_fpr_at_selected_threshold": float(validation_fpr),
        "validation_f1_at_selected_threshold": float(
            f1_score(validation_labels, validation_predictions, zero_division=0)
        ),
        "test_metrics": {
            "prevalence": prevalence,
            "precision": float(precision_score(y_true, y_pred, zero_division=0)),
            "recall": float(recall_score(y_true, y_pred, zero_division=0)),
            "f1": float(f1_score(y_true, y_pred, zero_division=0)),
            "fpr": float(fpr),
            "pr_auc_average_precision": float(average_precision_score(y_true, test_scores)),
            "roc_auc": float(roc_auc_score(y_true, test_scores)),
            "confusion_matrix": {"tn": int(tn), "fp": int(fp), "fn": int(fn), "tp": int(tp)},
            "alerts": int(y_pred.sum()),
            "alerts_per_1000_windows": float(y_pred.mean() * 1000),
            "projected_precision_at_assumed_prevalence": {
                str(p): projected_precision(tpr, fpr, p)
                for p in (0.01, 0.001, 0.0001)
            },
        },
        "fit_seconds": fit_seconds,
        "test_inference_seconds": inference_seconds,
        "library_versions": {"scikit_learn": sklearn.__version__, "lightgbm": lgb.__version__},
        "limitations": [
            "Split is disjoint by source_ip but shares datasets and time periods across splits.",
            "Input event prevalence is artificially sampled; projected precision assumes the test TPR/FPR transfer to target prevalence.",
            "Evaluation does not validate ECS feature parity or cross-domain correlation.",
            "Use a later-period or external dataset as a final lockbox before production consideration.",
        ],
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps(result, indent=2))
    print(f"Saved report: {OUT}")


if __name__ == "__main__":
    main()
