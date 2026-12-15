"""Allowlisted ML model registry for MITRE ATT&CK detectors (T1046, T1110, T1078).

Loads only repository-managed artifacts imported from `notebooks/split/` under
`models/registry/<technique>/<model_class>/<version>/`, verifying SHA-256 checksums,
feature schema order, window length, and allowed artifact formats (`xgboost_ubj`
non-pickle UBJSON and `joblib` for scikit-learn estimators). Never accepts arbitrary
paths from API requests or CLI arguments.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

from app.config import settings

SUPPORTED_TECHNIQUES: tuple[str, ...] = ("T1046", "T1110", "T1078")

T1046_FEATURES: tuple[str, ...] = (
    "conn_count",
    "unique_dst_ip_count",
    "unique_dst_port_count",
    "unique_service_count",
    "failed_conn_count",
    "failed_conn_ratio",
    "conn_rate",
    "avg_conn_duration",
    "total_orig_bytes",
    "total_resp_bytes",
    "unique_dst_ip_port_count",
    "dst_port_entropy",
    "dst_ip_entropy",
    "new_dst_port_ratio",
    "conn_count_zscore",
)

T1110_FEATURES: tuple[str, ...] = (
    "auth_attempt_count",
    "failed_auth_count",
    "success_auth_count",
    "failed_auth_ratio",
    "attempt_rate",
    "unique_dst_ip_count",
    "unique_dst_port_count",
    "dst_ip_entropy",
    "dst_port_entropy",
    "inter_arrival_time_std",
    "failed_then_success_flag",
    "attempt_count_zscore",
)

T1078_FEATURES: tuple[str, ...] = (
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

TECHNIQUE_FEATURES: dict[str, tuple[str, ...]] = {
    "T1046": T1046_FEATURES,
    "T1110": T1110_FEATURES,
    "T1078": T1078_FEATURES,
}

TECHNIQUE_WINDOW_SECONDS: dict[str, int] = {
    "T1046": 60,
    "T1110": 300,
    "T1078": 300,
}

# Fixed allowlist: (technique_id, variant) -> (relative path parts, artifact_format).
TECHNIQUE_ALLOWLIST: dict[tuple[str, str], tuple[str, str, str]] = {
    ("T1046", "XGBoost"): ("T1046", "XGBoost", "v1.0.0"),
    ("T1046", "RandomForest"): ("T1046", "RandomForest", "v1.0.0"),
    ("T1110", "XGBoost"): ("T1110", "XGBoost", "v1.0.0"),
    ("T1078", "RandomForest"): ("T1078", "RandomForest", "v1.0.0"),
}

DEFAULT_VARIANTS: dict[str, str] = {
    "T1046": "XGBoost",
    "T1110": "XGBoost",
    "T1078": "RandomForest",
}

_ALLOWED_STATUSES = frozenset({"split_ready", "split_ready_caution"})
_ALLOWED_FORMATS = frozenset({"xgboost_ubj", "joblib"})


@dataclass(frozen=True)
class ModelBundle:
    technique_id: str
    variant: str
    model: Any
    artifact_format: str
    input_format: str
    features: tuple[str, ...]
    window_seconds: int
    decision_threshold: float
    severity_thresholds: dict[str, float]
    guardrails: dict[str, Any]
    metadata: dict[str, Any]
    model_dir: Path

    @property
    def model_name(self) -> str:
        return str(self.metadata.get("model_class") or self.variant)

    @property
    def model_version(self) -> str:
        return str(self.metadata.get("model_version") or "v1.0.0")

    @property
    def feature_version(self) -> str:
        return str(self.metadata.get("feature_version") or "")

    def predict_positive_proba(self, df) -> list[float]:
        """Return positive-class attack probabilities for a DataFrame with exact feature order."""
        import numpy as np

        ordered = df[list(self.features)].fillna(0.0)
        if self.artifact_format == "xgboost_ubj":
            import xgboost as xgb

            if self.input_format == "numpy":
                dm = xgb.DMatrix(ordered.to_numpy(dtype=np.float32))
            else:
                dm = xgb.DMatrix(ordered, feature_names=list(self.features))
            probs = self.model.predict(dm)
            return [float(p) for p in probs]

        # scikit-learn estimator
        classes = list(getattr(self.model, "classes_", [0, 1]))
        pos_idx = classes.index(1) if 1 in classes else 1
        probs = self.model.predict_proba(ordered)[:, pos_idx]
        return [float(p) for p in probs]


def default_variant_for(technique_id: str) -> str:
    if technique_id == "T1046":
        return settings.ml_t1046_variant
    return DEFAULT_VARIANTS[technique_id]


def _resolve_model_dir(technique_id: str, variant: str, registry_dir: str) -> Path:
    key = (technique_id, variant)
    if key not in TECHNIQUE_ALLOWLIST:
        raise ValueError(f"Model không nằm trong allowlist: {technique_id}/{variant}")
    registry_root = Path(registry_dir).resolve()
    parts = TECHNIQUE_ALLOWLIST[key]
    model_dir = (registry_root.joinpath(*parts)).resolve()
    if registry_root not in model_dir.parents:
        raise RuntimeError("Đường dẫn model nằm ngoài thư mục registry đã cấu hình")
    return model_dir


def _read_and_validate_metadata(
    technique_id: str, variant: str, model_dir: Path
) -> tuple[dict[str, Any], Path]:
    meta_path = model_dir / "metadata.json"
    if not meta_path.is_file():
        raise FileNotFoundError(f"Thiếu metadata.json cho {technique_id}/{variant}")

    metadata = json.loads(meta_path.read_text(encoding="utf-8"))
    if metadata.get("technique_id") != technique_id:
        raise RuntimeError(f"technique_id trong metadata không khớp {technique_id}")
    if metadata.get("artifact_status") not in _ALLOWED_STATUSES:
        raise RuntimeError(f"artifact_status không hợp lệ cho {technique_id}: {metadata.get('artifact_status')}")

    artifact_format = str(metadata.get("artifact_format") or "")
    if artifact_format not in _ALLOWED_FORMATS:
        raise RuntimeError(f"Định dạng artifact không được phép: {artifact_format}")

    artifact_file = str(metadata.get("artifact_file") or "")
    if "/" in artifact_file or "\\" in artifact_file or not artifact_file:
        raise RuntimeError("Tên file artifact trong metadata không hợp lệ")

    artifact_path = (model_dir / artifact_file).resolve()
    if artifact_path.parent != model_dir or not artifact_path.is_file():
        raise FileNotFoundError(f"Thiếu file artifact {artifact_file} cho {technique_id}/{variant}")

    expected_features = TECHNIQUE_FEATURES[technique_id]
    if tuple(metadata.get("features", ())) != expected_features:
        raise RuntimeError(f"Thứ tự hoặc danh sách feature trong metadata không khớp runtime {technique_id}")

    expected_window = TECHNIQUE_WINDOW_SECONDS[technique_id]
    if int(metadata.get("window_seconds", 0)) != expected_window:
        raise RuntimeError(f"window_seconds trong metadata ({metadata.get('window_seconds')}) != {expected_window}")

    expected_sha256 = str(metadata.get("artifact_sha256") or "")
    actual_sha256 = hashlib.sha256(artifact_path.read_bytes()).hexdigest()
    if not expected_sha256 or actual_sha256 != expected_sha256:
        raise RuntimeError(f"Checksum SHA-256 của {technique_id}/{variant} không khớp metadata; từ chối nạp")

    return metadata, artifact_path


@lru_cache(maxsize=16)
def _load_cached(technique_id: str, variant: str, registry_dir: str) -> ModelBundle:
    model_dir = _resolve_model_dir(technique_id, variant, registry_dir)
    metadata, artifact_path = _read_and_validate_metadata(technique_id, variant, model_dir)
    artifact_format = str(metadata["artifact_format"])
    features = TECHNIQUE_FEATURES[technique_id]

    if artifact_format == "xgboost_ubj":
        import xgboost as xgb

        booster = xgb.Booster()
        booster.load_model(str(artifact_path))
        if int(booster.num_features()) != len(features):
            raise RuntimeError(
                f"Số feature trong XGBoost model ({booster.num_features()}) != {len(features)}"
            )
        model: Any = booster
    else:
        # joblib is pickle-based: strictly gated by static allowlist + SHA-256 above.
        import joblib

        model = joblib.load(artifact_path)
        n_features = int(getattr(model, "n_features_in_", len(features)))
        if n_features != len(features):
            raise RuntimeError(f"Số feature trong model ({n_features}) != {len(features)}")
        if not hasattr(model, "predict_proba"):
            raise RuntimeError(f"Model {technique_id}/{variant} không hỗ trợ predict_proba")

    sev = metadata.get("severity_thresholds") or {}
    return ModelBundle(
        technique_id=technique_id,
        variant=variant,
        model=model,
        artifact_format=artifact_format,
        input_format=str(metadata.get("input_format") or "dataframe"),
        features=features,
        window_seconds=int(metadata["window_seconds"]),
        decision_threshold=float(metadata["decision_threshold"]),
        severity_thresholds={
            "high": float(sev.get("high", 0.85)),
            "medium": float(sev.get("medium", float(metadata["decision_threshold"]))),
        },
        guardrails=dict(metadata.get("guardrails") or {}),
        metadata=metadata,
        model_dir=model_dir,
    )


def load_technique_model(
    technique_id: str,
    *,
    variant: str | None = None,
    require_enabled: bool = True,
) -> ModelBundle:
    """Load an allowlisted MITRE detector bundle from the repository-managed registry."""
    if require_enabled and not settings.ml_shadow_enabled:
        raise RuntimeError("ML đang tắt; đặt ML_SHADOW_ENABLED=true trước khi chấm điểm")
    tid = technique_id.strip().upper()
    if tid not in TECHNIQUE_FEATURES:
        raise ValueError(f"Kỹ thuật ML không được hỗ trợ: {technique_id}")
    chosen = variant or default_variant_for(tid)
    return _load_cached(tid, chosen, settings.ml_registry_dir)


def clear_registry_cache() -> None:
    _load_cached.cache_clear()


def inspect_registered_models() -> list[dict[str, Any]]:
    """Return safe metadata summaries for the 3 active techniques (no host filesystem paths)."""
    items: list[dict[str, Any]] = []
    for tid in SUPPORTED_TECHNIQUES:
        variant = default_variant_for(tid)
        entry: dict[str, Any] = {
            "technique_id": tid,
            "variant": variant,
            "window_seconds": TECHNIQUE_WINDOW_SECONDS[tid],
            "feature_count": len(TECHNIQUE_FEATURES[tid]),
            "ready": False,
            "sha256_verified": False,
        }
        try:
            model_dir = _resolve_model_dir(tid, variant, settings.ml_registry_dir)
            meta, _ = _read_and_validate_metadata(tid, variant, model_dir)
            entry.update({
                "ready": True,
                "sha256_verified": True,
                "technique_name": meta.get("technique_name", tid),
                "domain": meta.get("domain", ""),
                "model_class": meta.get("model_class", variant),
                "model_version": meta.get("model_version", "v1.0.0"),
                "artifact_format": meta.get("artifact_format", ""),
                "artifact_status": meta.get("artifact_status", ""),
                "decision_threshold": float(meta.get("decision_threshold", 0.5)),
                "guardrails": dict(meta.get("guardrails") or {}),
                "evaluation": dict(meta.get("evaluation") or {}),
            })
        except Exception as exc:  # noqa: BLE001
            entry["error"] = str(exc)[:200]
        items.append(entry)
    return items
