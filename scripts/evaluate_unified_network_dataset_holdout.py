"""Leave-one-UWF-dataset-out evaluation for the Network LightGBM candidate.

Each fold holds out an entire dataset for testing. The remaining datasets are
split by source IP into training and threshold-validation sets. Source IPs
shared with the held-out dataset are removed from both sets.

Run with: uv run --group ml python scripts/evaluate_unified_network_dataset_holdout.py
"""

from __future__ import annotations

import argparse
import json
import sys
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
sys.path.insert(0, str(ROOT))

from scripts.evaluate_unified_network_holdout import (
    DATA,
    FEATURES,
    make_windows,
    projected_precision,
    tune_threshold,
)

OUT_DIR = ROOT / "notebooks/Unified_SOC_ML/05_reports"
MAX_VALIDATION_FPR = 0.01


def metric_row(y_true: np.ndarray, scores: np.ndarray, threshold: float) -> dict:
    predictions = scores >= threshold
    tn, fp, fn, tp = confusion_matrix(y_true, predictions, labels=[0, 1]).ravel()
    tpr = tp / max(1, tp + fn)
    fpr = fp / max(1, fp + tn)
    return {
        "windows": int(len(y_true)),
        "attack_windows": int(y_true.sum()),
        "attack_prevalence": float(y_true.mean()),
        "threshold": float(threshold),
        "precision": float(precision_score(y_true, predictions, zero_division=0)),
        "recall": float(recall_score(y_true, predictions, zero_division=0)),
        "f1": float(f1_score(y_true, predictions, zero_division=0)),
        "fpr": float(fpr),
        "pr_auc_average_precision": float(average_precision_score(y_true, scores)),
        "roc_auc": float(roc_auc_score(y_true, scores)),
        "alerts": int(predictions.sum()),
        "alerts_per_1000_windows": float(predictions.mean() * 1000),
        "confusion_matrix": {"tn": int(tn), "fp": int(fp), "fn": int(fn), "tp": int(tp)},
        "projected_precision_at_assumed_prevalence": {
            str(prevalence): projected_precision(tpr, fpr, prevalence)
            for prevalence in (0.01, 0.001, 0.0001)
        },
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--window-seconds", type=int, choices=(10, 30), default=30)
    args = parser.parse_args()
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
    dates = (
        events.group_by("_dataset_name")
        .agg(pl.col("timestamp").min().alias("first_timestamp"))
        .sort("first_timestamp")
    )
    dataset_names = dates["_dataset_name"].to_list()
    if len(dataset_names) < 4:
        raise SystemExit("Need at least four independent datasets for this evaluation")

    windows = (
        make_windows(events, args.window_seconds)
        .sort(["_dataset_name", "source_ip"])
        .to_pandas()
    )
    folds: list[dict] = []
    pooled_truth: list[np.ndarray] = []
    pooled_predictions: list[np.ndarray] = []
    fit_seconds = 0.0
    inference_seconds = 0.0

    for test_index, test_dataset in enumerate(dataset_names):
        test_frame = windows[windows["_dataset_name"] == test_dataset]
        test_ips = set(test_frame["source_ip"])
        development = windows[
            (windows["_dataset_name"] != test_dataset)
            & ~windows["source_ip"].isin(test_ips)
        ]
        host_labels = (
            development.groupby("source_ip", sort=True)["label"]
            .max()
            .rename("host_attack")
            .reset_index()
        )
        training_hosts, validation_hosts = train_test_split(
            host_labels,
            test_size=0.2,
            random_state=2030 + test_index,
            stratify=host_labels["host_attack"],
        )
        training_ips = set(training_hosts["source_ip"])
        validation_ips = set(validation_hosts["source_ip"])
        training_frame = development[development["source_ip"].isin(training_ips)]
        validation_frame = development[
            development["source_ip"].isin(validation_ips)
        ]
        if any(frame.empty for frame in (training_frame, validation_frame, test_frame)):
            raise RuntimeError(
                f"Empty split in fold test={test_dataset}"
            )
        if any(frame["label"].nunique() < 2 for frame in (training_frame, validation_frame, test_frame)):
            raise RuntimeError(
                f"Split lacks both classes in fold test={test_dataset}"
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
                        n_jobs=1,
                        deterministic=True,
                        force_col_wise=True,
                        verbose=-1,
                    ),
                ),
            ]
        )
        started = time.perf_counter()
        model.fit(training_frame[FEATURES], training_frame["label"].to_numpy())
        fit_seconds += time.perf_counter() - started

        validation_scores = model.predict_proba(validation_frame[FEATURES])[:, 1]
        validation_truth = validation_frame["label"].to_numpy()
        threshold, threshold_met = tune_threshold(
            validation_truth, validation_scores, MAX_VALIDATION_FPR
        )
        validation_metrics = metric_row(
            validation_truth, validation_scores, threshold
        )
        test_truth = test_frame["label"].to_numpy()
        inference_started = time.perf_counter()
        test_scores = model.predict_proba(test_frame[FEATURES])[:, 1]
        inference_seconds += time.perf_counter() - inference_started
        test_metrics = metric_row(test_truth, test_scores, threshold)
        predicted = test_scores >= threshold
        pooled_truth.append(test_truth)
        pooled_predictions.append(predicted)

        folds.append(
            {
                "test_dataset": test_dataset,
                "training_datasets": [name for name in dataset_names if name != test_dataset],
                "source_ip_counts": {
                    "train": int(training_frame["source_ip"].nunique()),
                    "validation": int(validation_frame["source_ip"].nunique()),
                    "test": int(test_frame["source_ip"].nunique()),
                },
                "threshold_met_validation_fpr_budget": threshold_met,
                "validation": validation_metrics,
                "test": test_metrics,
            }
        )

    y_true = np.concatenate(pooled_truth)
    y_pred = np.concatenate(pooled_predictions)
    tn, fp, fn, tp = confusion_matrix(y_true, y_pred, labels=[0, 1]).ravel()
    tpr = tp / max(1, tp + fn)
    fpr = fp / max(1, fp + tn)
    aggregate = {
        "windows": int(len(y_true)),
        "attack_windows": int(y_true.sum()),
        "attack_prevalence": float(y_true.mean()),
        "precision": float(precision_score(y_true, y_pred, zero_division=0)),
        "recall": float(recall_score(y_true, y_pred, zero_division=0)),
        "f1": float(f1_score(y_true, y_pred, zero_division=0)),
        "fpr": float(fpr),
        "alerts": int(y_pred.sum()),
        "alerts_per_1000_windows": float(y_pred.mean() * 1000),
        "confusion_matrix": {"tn": int(tn), "fp": int(fp), "fn": int(fn), "tp": int(tp)},
        "projected_precision_at_assumed_prevalence": {
            str(prevalence): projected_precision(tpr, fpr, prevalence)
            for prevalence in (0.01, 0.001, 0.0001)
        },
    }
    report = {
        "evaluation": "leave_one_dataset_out_test_with_source_ip_disjoint_train_validation",
        "status": "research_only_not_production_approval",
        "input": str(DATA.relative_to(ROOT)),
        "window_seconds": args.window_seconds,
        "feature_names": FEATURES,
        "validation_fpr_budget": MAX_VALIDATION_FPR,
        "datasets_by_first_timestamp": dataset_names,
        "aggregate_test_metrics": aggregate,
        "folds": folds,
        "fit_seconds_total": fit_seconds,
        "test_inference_seconds_total": inference_seconds,
        "library_versions": {"scikit_learn": sklearn.__version__, "lightgbm": lgb.__version__},
        "limitations": [
            "Each test fold is a held-out UWF dataset; source IPs are excluded from the development split if they occur in that held-out dataset.",
            "Each UWF source dataset was sampled to 120k benign and 80k attack events; production prevalence is unknown.",
            "This evaluates a newly trained candidate, not the checked-in registry artifact.",
            "UWF datasets are related public datasets, not independent AES tenant telemetry.",
            "Evaluation does not validate ECS feature parity or cross-domain correlation.",
        ],
    }
    out = OUT_DIR / f"network_dataset_holdout_{args.window_seconds}s.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))
    print(f"Saved report: {out}")


if __name__ == "__main__":
    main()
