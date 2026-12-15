"""Convert and register the trained MITRE models from notebooks/split into models/registry.

Why this script exists:
  1. The two XGBoost bundles (T1046 XGBoost, T1110 XGBoost) were pickled on Colab
     Linux/CUDA via joblib.dump(). Unpickling them directly on Windows/Linux CPU
     raises `XGBoostError: input stream corrupted` due to platform-specific Booster
     Config headers. This script safely extracts the pure UBJSON `Model` payload
     inside each bundle (without invoking Booster.__setstate__) and saves it as
     cross-platform, non-pickle `model.ubj`.
  2. The two RandomForest bundles (T1046 RF, T1078 RF) are re-saved cleanly as pure
     estimator `model.joblib` files alongside standardized `metadata.json` manifests
     with SHA-256 checksums, feature order, thresholds, and deterministic guardrails.

Run:
  uv run --group ml python scripts/import_split_models.py
"""

from __future__ import annotations

import datetime as dt
import hashlib
import io
import json
import sys
import zlib
from pathlib import Path
from typing import Any

import joblib
import joblib.numpy_pickle as jnp
import numpy as np
import pandas as pd
import sklearn
import xgboost as xgb

ROOT = Path(__file__).resolve().parents[1]
SPLIT_DIR = ROOT / "notebooks" / "split"
REGISTRY_DIR = ROOT / "models" / "registry"


class _Stub:
    def __init__(self, *args, **kwargs):
        pass

    def __setstate__(self, state):
        self._state = state


class _SafeXGBUnpickler(jnp.NumpyUnpickler):
    """Unpickle dict metadata + raw XGBoost Booster handle without executing C++ setstate."""

    def find_class(self, module: str, name: str):
        if module.startswith("xgboost"):
            return type(f"{module}.{name}", (_Stub,), {})
        return super().find_class(module, name)


def _decompress_if_needed(raw: bytes) -> bytes:
    if raw[:2] in (b"x\x9c", b"x^", b"x\xda"):
        return zlib.decompress(raw)
    return raw


def _extract_xgb_bundle(bundle_path: Path) -> tuple[dict[str, Any], bytes, xgb.Booster]:
    raw = _decompress_if_needed(bundle_path.read_bytes())
    bundle = _SafeXGBUnpickler(
        str(bundle_path), io.BytesIO(raw), ensure_native_byte_order="auto"
    ).load()
    if not isinstance(bundle, dict) or "model" not in bundle:
        raise ValueError(f"Bundle không hợp lệ: {bundle_path}")

    model_stub = bundle["model"]
    state = getattr(model_stub, "_state", None)
    if not isinstance(state, dict) or "_Booster" not in state:
        raise ValueError(f"Không tìm thấy _Booster trong {bundle_path}")

    booster_state = getattr(state["_Booster"], "_state", None)
    if not isinstance(booster_state, dict) or "handle" not in booster_state:
        raise ValueError(f"Không tìm thấy Booster handle trong {bundle_path}")

    handle_bytes = bytes(booster_state["handle"])
    marker = b"L\x00\x00\x00\x00\x00\x00\x00\x05Model{"
    idx = handle_bytes.find(marker)
    if idx == -1:
        raise ValueError(f"Không tìm thấy khối UBJSON Model trong {bundle_path}")

    # Strip outer {"Config": ..., "Model": {...}} wrapper -> pure UBJSON Model object.
    model_ubj = handle_bytes[idx + len(marker) - 1 : -1]
    booster = xgb.Booster()
    booster.load_model(bytearray(model_ubj))
    return bundle, model_ubj, booster


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _write_artifact_dir(
    out_dir: Path,
    artifact_file: str,
    artifact_bytes: bytes,
    metadata: dict[str, Any],
) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    art_path = out_dir / artifact_file
    art_path.write_bytes(artifact_bytes)
    metadata["artifact_file"] = artifact_file
    metadata["artifact_sha256"] = _sha256_bytes(artifact_bytes)
    metadata["registered_at_utc"] = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
    meta_path = out_dir / "metadata.json"
    meta_path.write_text(json.dumps(metadata, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return out_dir


def _load_json_if_exists(path: Path) -> dict[str, Any]:
    if path.is_file():
        return json.loads(path.read_text(encoding="utf-8"))
    return {}


def import_t1046_xgb() -> Path:
    src = SPLIT_DIR / "Network_T1046" / "T1046-output" / "models" / "t1046_xgb_detector_bundle.joblib"
    exp_meta = _load_json_if_exists(
        SPLIT_DIR / "Network_T1046" / "T1046-output" / "t1046_experiment_metadata.json"
    )
    bundle, model_ubj, booster = _extract_xgb_bundle(src)
    features = list(bundle["feature_cols"])
    if len(features) != 15:
        raise ValueError(f"T1046 XGB feature count mismatch: {len(features)}")

    # Smoke predict on zero vector (model was trained on numpy float32 array -> feature_names=None)
    dm = xgb.DMatrix(np.zeros((1, len(features)), dtype=np.float32))
    prob = float(booster.predict(dm)[0])
    if not np.isfinite(prob):
        raise RuntimeError("T1046 XGB smoke prediction non-finite")

    xgb_bench = next(
        (r for r in exp_meta.get("benchmark_summary", []) if "XGBoost" in str(r.get("Model", ""))),
        {},
    )
    metadata = {
        "technique_id": "T1046",
        "technique_name": "Network Service Discovery",
        "domain": "network",
        "model_class": "XGBoost",
        "model_version": "v1.0.0",
        "artifact_format": "xgboost_ubj",
        "input_format": "numpy",
        "artifact_status": "split_ready",
        "source_bundle": str(src.relative_to(ROOT)).replace("\\", "/"),
        "feature_version": "t1046_win60_v1.0",
        "schema_version": "v1.0.0",
        "window_seconds": int(bundle.get("window_size_sec", 60)),
        "entity_type": "source_ip",
        "features": features,
        "decision_threshold": float(bundle.get("optimal_threshold", 0.15)),
        "severity_thresholds": {"high": 0.70, "medium": 0.15},
        "guardrails": {"min_events": 5},
        "score_semantics": "positive-class probability; interpreted as attack score",
        "evaluation": {
            "source": "notebooks/split/Network_T1046/T1046-output/t1046_experiment_metadata.json",
            "total_windows_evaluated": exp_meta.get("total_windows_evaluated", 672319),
            "f1_score": xgb_bench.get("F1-Score"),
            "pr_auc": xgb_bench.get("PR-AUC"),
            "roc_auc": xgb_bench.get("ROC-AUC"),
            "precision": xgb_bench.get("Precision"),
            "recall": xgb_bench.get("Recall"),
            "fpr": xgb_bench.get("FPR"),
            "latency_ms_per_1k": xgb_bench.get("Latency_ms_per_1k"),
            "boosted_rounds": int(booster.num_boosted_rounds()),
        },
        "library_versions": {
            "xgboost": xgb.__version__,
            "scikit_learn": sklearn.__version__,
            "joblib": joblib.__version__,
        },
    }
    out = _write_artifact_dir(
        REGISTRY_DIR / "T1046" / "XGBoost" / "v1.0.0",
        "model.ubj",
        model_ubj,
        metadata,
    )
    print(f"[OK] T1046/XGBoost/v1.0.0 -> {out.relative_to(ROOT)} (rounds={booster.num_boosted_rounds()}, zero_prob={prob:.6f})")
    return out


def import_t1046_rf() -> Path:
    src = SPLIT_DIR / "Network_T1046" / "T1046-output" / "models" / "t1046_rf_detector_bundle.joblib"
    eval_meta = _load_json_if_exists(
        SPLIT_DIR / "Network_T1046" / "T1046-output" / "t1046_eval_metrics.json"
    )
    bundle = joblib.load(src)
    model = bundle["model"]
    features = list(bundle["feature_cols"])
    if int(getattr(model, "n_features_in_", 0)) != 15:
        raise ValueError("T1046 RF feature count mismatch")

    prob = float(model.predict_proba(pd.DataFrame([[0.0] * len(features)], columns=features))[0, 1])
    buf = io.BytesIO()
    joblib.dump(model, buf, compress=3)
    metadata = {
        "technique_id": "T1046",
        "technique_name": "Network Service Discovery",
        "domain": "network",
        "model_class": "RandomForest",
        "model_version": "v1.0.0",
        "artifact_format": "joblib",
        "input_format": "dataframe",
        "artifact_status": "split_ready",
        "source_bundle": str(src.relative_to(ROOT)).replace("\\", "/"),
        "feature_version": "t1046_win60_v1.0",
        "schema_version": "v1.0.0",
        "window_seconds": int(bundle.get("window_size_sec", 60)),
        "entity_type": "source_ip",
        "features": features,
        "decision_threshold": float(bundle.get("optimal_threshold", 0.65)),
        "severity_thresholds": {"high": 0.85, "medium": 0.65},
        "guardrails": {"min_events": 5},
        "score_semantics": "positive-class probability; interpreted as attack score",
        "evaluation": {
            "source": "notebooks/split/Network_T1046/T1046-output/t1046_eval_metrics.json",
            "f1_score": eval_meta.get("f1_score"),
            "pr_auc": eval_meta.get("oof_pr_auc"),
            "roc_auc": eval_meta.get("oof_roc_auc"),
            "precision": eval_meta.get("precision"),
            "recall": eval_meta.get("recall"),
            "fpr": eval_meta.get("fpr"),
        },
        "library_versions": {
            "scikit_learn": sklearn.__version__,
            "joblib": joblib.__version__,
        },
    }
    out = _write_artifact_dir(
        REGISTRY_DIR / "T1046" / "RandomForest" / "v1.0.0",
        "model.joblib",
        buf.getvalue(),
        metadata,
    )
    print(f"[OK] T1046/RandomForest/v1.0.0 -> {out.relative_to(ROOT)} (zero_prob={prob:.6f})")
    return out


def import_t1110_xgb() -> Path:
    src = SPLIT_DIR / "BruteForce_T1110" / "T1110-output" / "models" / "t1110_detector_bundle.joblib"
    bundle, model_ubj, booster = _extract_xgb_bundle(src)
    features = list(bundle["feature_columns"])
    if len(features) != 12:
        raise ValueError(f"T1110 feature count mismatch: {len(features)}")

    dm = xgb.DMatrix(pd.DataFrame([[0.0] * len(features)], columns=features))
    prob = float(booster.predict(dm)[0])
    if not np.isfinite(prob):
        raise RuntimeError("T1110 XGB smoke prediction non-finite")

    metadata = {
        "technique_id": "T1110",
        "technique_name": "Brute Force",
        "domain": "authentication",
        "model_class": "XGBoost",
        "model_version": "v1.0.0",
        "artifact_format": "xgboost_ubj",
        "input_format": "dataframe",
        "artifact_status": "split_ready",
        "source_bundle": str(src.relative_to(ROOT)).replace("\\", "/"),
        "feature_version": "t1110_win300_v1.0",
        "schema_version": "v1.0.0",
        "window_seconds": int(bundle.get("window_seconds", 300)),
        "entity_type": "source_ip",
        "features": features,
        "decision_threshold": float(bundle.get("optimal_threshold", 0.80)),
        "severity_thresholds": {"high": 0.90, "medium": 0.80},
        "guardrails": {
            "min_failed_attempts": int(bundle.get("min_failed_attempts_rule", 3)),
        },
        "score_semantics": "positive-class probability; interpreted as attack score",
        "evaluation": {
            "source": "notebooks/split/BruteForce_T1110/T1110-output/models/t1110_detector_bundle.joblib",
            "f1_score": bundle.get("f1_score"),
            "pr_auc": bundle.get("oof_pr_auc"),
            "roc_auc": bundle.get("oof_roc_auc"),
            "precision": bundle.get("precision"),
            "recall": bundle.get("recall"),
            "fpr": bundle.get("fpr"),
            "confusion_matrix": bundle.get("confusion_matrix"),
            "boosted_rounds": int(booster.num_boosted_rounds()),
            "note": "OOF FPR is 31.48% before guardrail; min_failed_attempts >= 3 is mandatory at runtime.",
        },
        "library_versions": {
            "xgboost": xgb.__version__,
            "scikit_learn": sklearn.__version__,
            "joblib": joblib.__version__,
        },
    }
    out = _write_artifact_dir(
        REGISTRY_DIR / "T1110" / "XGBoost" / "v1.0.0",
        "model.ubj",
        model_ubj,
        metadata,
    )
    print(f"[OK] T1110/XGBoost/v1.0.0 -> {out.relative_to(ROOT)} (rounds={booster.num_boosted_rounds()}, zero_prob={prob:.6f})")
    return out


def import_t1078_rf() -> Path:
    src = SPLIT_DIR / "ValidAccount_T1078" / "T1078-output" / "models" / "t1078_detector_bundle.joblib"
    bundle = joblib.load(src)
    model = bundle["model"]
    features = list(bundle["feature_columns"])
    if int(getattr(model, "n_features_in_", 0)) != 16:
        raise ValueError("T1078 RF feature count mismatch")

    prob = float(model.predict_proba(pd.DataFrame([[0.0] * len(features)], columns=features))[0, 1])
    buf = io.BytesIO()
    joblib.dump(model, buf, compress=3)
    metadata = {
        "technique_id": "T1078",
        "technique_name": "Valid Accounts",
        "domain": "authentication",
        "model_class": "RandomForest",
        "model_version": "v1.0.0",
        "artifact_format": "joblib",
        "input_format": "dataframe",
        "artifact_status": "split_ready_caution",
        "source_bundle": str(src.relative_to(ROOT)).replace("\\", "/"),
        "feature_version": "t1078_win300_v1.0",
        "schema_version": "v1.0.0",
        "window_seconds": int(bundle.get("window_seconds", 300)),
        "entity_type": "source_ip",
        "features": features,
        "decision_threshold": float(bundle.get("optimal_threshold", 0.65)),
        "severity_thresholds": {"high": 0.85, "medium": 0.65},
        "guardrails": {
            "min_success_logins": 1,
        },
        "score_semantics": "positive-class probability; interpreted as attack score",
        "evaluation": {
            "source": "notebooks/split/ValidAccount_T1078/T1078-output/reports/t1078/t1078_eval_metrics.json",
            "f1_score": bundle.get("f1_score"),
            "pr_auc": bundle.get("oof_pr_auc"),
            "roc_auc": bundle.get("oof_roc_auc"),
            "precision": bundle.get("precision"),
            "recall": bundle.get("recall"),
            "fpr": bundle.get("fpr"),
            "confusion_matrix": bundle.get("confusion_matrix"),
            "note": (
                "Trained primarily on UWF-Zeek (only 91 benign windows); host auth logs lack "
                "duration/bytes. Mandatory guardrail success_login_count >= 1 enforced at runtime."
            ),
        },
        "library_versions": {
            "scikit_learn": sklearn.__version__,
            "joblib": joblib.__version__,
        },
    }
    out = _write_artifact_dir(
        REGISTRY_DIR / "T1078" / "RandomForest" / "v1.0.0",
        "model.joblib",
        buf.getvalue(),
        metadata,
    )
    print(f"[OK] T1078/RandomForest/v1.0.0 -> {out.relative_to(ROOT)} (zero_prob={prob:.6f} -> guardrail min_success_logins=1 required)")
    return out


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    print("Importing MITRE ML models from notebooks/split/ -> models/registry/ ...")
    import_t1046_xgb()
    import_t1046_rf()
    import_t1110_xgb()
    import_t1078_rf()
    print("\nAll 4 split models registered with SHA-256 manifests.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
