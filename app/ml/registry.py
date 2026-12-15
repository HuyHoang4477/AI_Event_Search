"""Load only explicitly registered ML artifacts for shadow scoring."""

from __future__ import annotations

import json
import hashlib
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from app.config import settings

NETWORK_FEATURES = (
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
)


@dataclass(frozen=True)
class ModelBundle:
    model: object
    metadata: dict
    model_dir: Path


@lru_cache(maxsize=8)
def load_network_shadow_model() -> ModelBundle:
    """Load the shadow-only candidate; never accept a path from a request."""
    if not settings.ml_shadow_enabled:
        raise RuntimeError("ML shadow đang tắt; bật ML_SHADOW_ENABLED=true trước khi chạy")

    registry_root = Path(settings.ml_registry_dir).resolve()
    model_dir = (registry_root / "network" / "LightGBM" / "v2.1.0-shadow").resolve()
    if registry_root not in model_dir.parents:
        raise RuntimeError("Model path nằm ngoài registry đã cấu hình")

    meta_path = model_dir / "metadata.json"
    model_path = model_dir / "model.joblib"
    if not meta_path.is_file() or not model_path.is_file():
        raise FileNotFoundError("Thiếu model hoặc metadata của Network shadow candidate")
    metadata = json.loads(meta_path.read_text(encoding="utf-8"))
    if metadata.get("artifact_status") != "experimental_shadow_only":
        raise RuntimeError("Artifact không được đánh dấu chỉ dùng cho shadow")
    if metadata.get("domain") != "network" or metadata.get("model_version") != "v2.1.0-shadow":
        raise RuntimeError("Domain/version của artifact không đúng allowlist shadow")
    if metadata.get("score_semantics") != (
        "positive-class probability; interpreted as attack score, not calibrated production probability"
    ):
        raise RuntimeError("Thiếu/không đúng semantics của score trong metadata")
    if tuple(metadata.get("features", ())) != NETWORK_FEATURES:
        raise RuntimeError("Thứ tự feature trong metadata không khớp Network runtime")
    expected_sha256 = metadata.get("artifact_sha256")
    actual_sha256 = hashlib.sha256(model_path.read_bytes()).hexdigest()
    if not expected_sha256 or actual_sha256 != expected_sha256:
        raise RuntimeError("Checksum model không khớp metadata; từ chối load artifact")

    # joblib is pickle-based: this path is fixed to the repository-managed
    # registry, never user-controlled by the API or CLI arguments.
    import joblib

    model = joblib.load(model_path)
    n_features = getattr(model, "n_features_in_", len(NETWORK_FEATURES))
    if int(n_features) != len(NETWORK_FEATURES):
        raise RuntimeError("Số feature trong model artifact không khớp metadata")
    if not hasattr(model, "predict_proba"):
        raise RuntimeError("Network shadow model không hỗ trợ predict_proba")
    return ModelBundle(model=model, metadata=metadata, model_dir=model_dir)
T1110_FEATURES = (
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

_T1110_BUNDLE_REL = (
    Path("notebooks")
    / "split"
    / "BruteForce_T1110"
    / "T1110-output"
    / "models"
    / "t1110_detector_bundle.joblib"
)


@lru_cache(maxsize=4)
def load_t1110_shadow_model() -> ModelBundle:
    """Load the repository-managed T1110 Brute Force shadow detector bundle."""
    if not settings.ml_shadow_enabled:
        raise RuntimeError("ML shadow đang tắt; bật ML_SHADOW_ENABLED=true trước khi chạy")

    repo_root = Path(__file__).resolve().parents[2]
    bundle_path = (repo_root / _T1110_BUNDLE_REL).resolve()
    if repo_root not in bundle_path.parents or not bundle_path.is_file():
        raise FileNotFoundError(
            f"Không tìm thấy model bundle T1110 tại {_T1110_BUNDLE_REL}"
        )

    import joblib

    raw = joblib.load(bundle_path)
    if not isinstance(raw, dict) or "model" not in raw:
        raise RuntimeError("Định dạng t1110_detector_bundle.joblib không hợp lệ")
    if tuple(raw.get("feature_columns", ())) != T1110_FEATURES:
        raise RuntimeError("Danh sách feature trong bundle T1110 không khớp runtime")
    model = raw["model"]
    if not hasattr(model, "predict_proba"):
        raise RuntimeError("Model T1110 không hỗ trợ predict_proba")

    metadata = {
        "domain": "authentication",
        "technique": str(raw.get("technique", "T1110")),
        "model_name": f"{raw.get('model_type', 'XGBClassifier')}-T1110",
        "model_version": "v1.0.0-shadow",
        "feature_version": "t1110_v1",
        "window_seconds": int(raw.get("window_seconds", 300)),
        "decision_threshold": float(raw.get("optimal_threshold", 0.80)),
        "min_failed_attempts_rule": int(raw.get("min_failed_attempts_rule", 3)),
        "features": list(T1110_FEATURES),
    }
    return ModelBundle(model=model, metadata=metadata, model_dir=bundle_path.parent)
