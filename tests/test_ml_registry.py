"""Tests for allowlisted MITRE ML model registry (T1046, T1110, T1078)."""

from __future__ import annotations

import json
import math
import shutil
from pathlib import Path

import pandas as pd
import pytest

from app.config import settings
from app.ml.registry import (
    SUPPORTED_TECHNIQUES,
    TECHNIQUE_ALLOWLIST,
    TECHNIQUE_FEATURES,
    TECHNIQUE_WINDOW_SECONDS,
    clear_registry_cache,
    inspect_registered_models,
    load_technique_model,
)


def _enable_ml(monkeypatch, registry_dir: str | None = None) -> None:
    monkeypatch.setattr(settings, "ml_shadow_enabled", True)
    if registry_dir is not None:
        monkeypatch.setattr(settings, "ml_registry_dir", registry_dir)
    clear_registry_cache()


def test_legacy_unified_soc_ml_artifact_removed():
    legacy_dir = Path("models/registry/network")
    assert not legacy_dir.exists(), "Legacy Unified_SOC_ML directory must be removed"
    for tid, variant in TECHNIQUE_ALLOWLIST:
        assert tid in SUPPORTED_TECHNIQUES
        assert variant != "LightGBM"


@pytest.mark.parametrize(
    ("technique_id", "variant", "expected_format"),
    [
        ("T1046", "XGBoost", "xgboost_ubj"),
        ("T1046", "RandomForest", "joblib"),
        ("T1110", "XGBoost", "xgboost_ubj"),
        ("T1078", "RandomForest", "joblib"),
    ],
)
def test_load_all_four_split_models(monkeypatch, technique_id, variant, expected_format):
    if expected_format == "xgboost_ubj":
        pytest.importorskip("xgboost")
    else:
        pytest.importorskip("joblib")
        pytest.importorskip("sklearn")
    _enable_ml(monkeypatch)
    bundle = load_technique_model(technique_id, variant=variant)
    assert bundle.technique_id == technique_id
    assert bundle.artifact_format == expected_format
    assert bundle.features == TECHNIQUE_FEATURES[technique_id]
    assert bundle.window_seconds == TECHNIQUE_WINDOW_SECONDS[technique_id]

    zero_df = pd.DataFrame([{f: 0.0 for f in bundle.features}])
    probs = bundle.predict_positive_proba(zero_df)
    assert len(probs) == 1
    assert 0.0 <= probs[0] <= 1.0 and math.isfinite(probs[0])


def test_inspect_registered_models_reports_all_three_ready_without_host_paths(monkeypatch):
    _enable_ml(monkeypatch)
    items = inspect_registered_models()
    assert [i["technique_id"] for i in items] == ["T1046", "T1110", "T1078"]
    for item in items:
        assert item["ready"] is True
        assert item["sha256_verified"] is True
        raw_json = json.dumps(item)
        assert "C:\\" not in raw_json and "models/registry" not in raw_json


def test_disabled_flag_blocks_loading(monkeypatch):
    monkeypatch.setattr(settings, "ml_shadow_enabled", False)
    clear_registry_cache()
    with pytest.raises(RuntimeError, match="ML_SHADOW_ENABLED"):
        load_technique_model("T1046")


def test_rejects_unknown_technique_and_non_allowlisted_variant(monkeypatch):
    _enable_ml(monkeypatch)
    with pytest.raises(ValueError):
        load_technique_model("T9999")
    with pytest.raises(ValueError):
        load_technique_model("T1110", variant="../T1046")
    with pytest.raises(ValueError):
        load_technique_model("T1046", variant="LightGBM")


def test_rejects_tampered_sha256(monkeypatch, tmp_path):
    dst = tmp_path / "registry"
    shutil.copytree(Path("models/registry/T1110"), dst / "T1110")
    artifact = dst / "T1110" / "XGBoost" / "v1.0.0" / "model.ubj"
    data = bytearray(artifact.read_bytes())
    data[-1] ^= 0xFF
    artifact.write_bytes(bytes(data))

    _enable_ml(monkeypatch, registry_dir=str(dst))
    with pytest.raises(RuntimeError, match="SHA-256"):
        load_technique_model("T1110")


def test_rejects_mismatched_feature_order(monkeypatch, tmp_path):
    dst = tmp_path / "registry"
    shutil.copytree(Path("models/registry/T1046"), dst / "T1046")
    meta_path = dst / "T1046" / "XGBoost" / "v1.0.0" / "metadata.json"
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    meta["features"] = list(reversed(meta["features"]))
    meta_path.write_text(json.dumps(meta), encoding="utf-8")

    _enable_ml(monkeypatch, registry_dir=str(dst))
    with pytest.raises(RuntimeError, match="feature"):
        load_technique_model("T1046")
