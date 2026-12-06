"""Build an explicitly experimental Network model for AES shadow scoring.

The model is trained on the checked-in, label-balanced UWF parquet. It must
only be used for shadow scoring; the leave-one-dataset-out evaluation did not
meet the current false-positive target.

Run with: uv run --group ml python scripts/train_network_shadow_candidate.py
"""

from __future__ import annotations

import json
import hashlib
import sys
import time
from pathlib import Path

import joblib
import lightgbm as lgb
import polars as pl
import sklearn
from sklearn.impute import SimpleImputer
from sklearn.pipeline import Pipeline

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts.evaluate_unified_network_holdout import DATA, FEATURES, make_windows

OUTPUT = ROOT / "models/registry/network/LightGBM/v2.1.0-shadow"
MODEL_VERSION = "v2.1.0-shadow"
WINDOW_SECONDS = 30
SHADOW_THRESHOLD = 0.95


def main() -> None:
    columns = [
        "timestamp", "tenant_id", "source_system", "source_ip", "destination_ip",
        "destination_port", "network_duration", "source_bytes", "destination_bytes",
        "outcome_state", "_gt_binary", "_dataset_name",
    ]
    events = pl.read_parquet(DATA, columns=columns)
    windows = (
        make_windows(events, WINDOW_SECONDS)
        .sort(["_dataset_name", "source_ip"])
        .to_pandas()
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
    model.fit(windows[FEATURES], windows["label"].to_numpy())
    fit_seconds = time.perf_counter() - started

    OUTPUT.mkdir(parents=True, exist_ok=True)
    model_path = OUTPUT / "model.joblib"
    joblib.dump(model, model_path, compress=3)
    model_sha256 = hashlib.sha256(model_path.read_bytes()).hexdigest()
    metadata = {
        "domain": "network",
        "model_class": "LightGBM",
        "model_version": MODEL_VERSION,
        "artifact_status": "experimental_shadow_only",
        "artifact_sha256": model_sha256,
        "features": FEATURES,
        "decision_threshold": SHADOW_THRESHOLD,
        "score_semantics": "positive-class probability; interpreted as attack score, not calibrated production probability",
        "schema_version": "v1.0.0",
        "feature_version": "net_win_v2.0",
        "extra_config": {"window_size_seconds": WINDOW_SECONDS},
        "training_data": {
            "path": str(DATA.relative_to(ROOT)),
            "events": int(events.height),
            "windows": int(len(windows)),
            "attack_event_prevalence": float(events["_gt_binary"].mean()),
            "datasets": sorted(events["_dataset_name"].unique().to_list()),
            "warning": "Source datasets were sampled to 40% attack events; not production prevalence.",
        },
        "evaluation": {
            "protocol": "leave-one-dataset-out with source-IP-disjoint train/validation",
            "status": "failed_false_positive_gate",
            "note": "Candidate is for shadow scoring only; it must not drive alerts or Security Agent decisions.",
            "threshold_source": "0.95 from validation folds with target FPR <= 1%",
            "observed_aggregate_test_fpr": 0.040866998701008024,
            "observed_fold_test_fpr_range": [0.00010549079592805528, 0.1318],
        },
        "library_versions": {
            "scikit_learn": sklearn.__version__,
            "lightgbm": lgb.__version__,
            "joblib": joblib.__version__,
        },
        "fit_seconds": fit_seconds,
    }
    (OUTPUT / "metadata.json").write_text(
        json.dumps(metadata, indent=2), encoding="utf-8"
    )
    print(json.dumps(metadata, indent=2))
    print(f"Saved shadow-only model to {OUTPUT}")


if __name__ == "__main__":
    main()
