"""MITRE ATT&CK feature extractors for T1046, T1110, and T1078."""

from __future__ import annotations

from app.ml.features.t1046 import (
    check_t1046_guardrail,
    extract_t1046_from_clickhouse,
    extract_t1046_from_events_df,
    t1046_features_sql,
    t1046_lookback_sql,
)
from app.ml.features.t1078 import (
    check_t1078_guardrail,
    extract_t1078_from_clickhouse,
    extract_t1078_from_events_df,
    t1078_features_sql,
    t1078_lookback_sql,
)
from app.ml.features.t1110 import (
    check_t1110_guardrail,
    extract_t1110_from_clickhouse,
    extract_t1110_from_events_df,
    t1110_features_sql,
    t1110_lookback_sql,
)

EXTRACTORS = {
    "T1046": extract_t1046_from_clickhouse,
    "T1110": extract_t1110_from_clickhouse,
    "T1078": extract_t1078_from_clickhouse,
}

GUARDRAILS = {
    "T1046": check_t1046_guardrail,
    "T1110": check_t1110_guardrail,
    "T1078": check_t1078_guardrail,
}

__all__ = [
    "EXTRACTORS",
    "GUARDRAILS",
    "check_t1046_guardrail",
    "check_t1078_guardrail",
    "check_t1110_guardrail",
    "extract_t1046_from_clickhouse",
    "extract_t1046_from_events_df",
    "extract_t1078_from_clickhouse",
    "extract_t1078_from_events_df",
    "extract_t1110_from_clickhouse",
    "extract_t1110_from_events_df",
    "t1046_features_sql",
    "t1046_lookback_sql",
    "t1078_features_sql",
    "t1078_lookback_sql",
    "t1110_features_sql",
    "t1110_lookback_sql",
]
