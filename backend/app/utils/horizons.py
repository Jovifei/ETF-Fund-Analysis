from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

DEFAULT_RESEARCH_HORIZONS: tuple[int, ...] = (1, 3, 7, 20, 60)
"""Formal forecast horizons in trading days: 明日 / 3日 / 7日 / 一个月(20) / 3个月(60)."""

FORECAST_HORIZON_LABELS: dict[int, str] = {
    1: "明日",
    3: "3日",
    7: "7日",
    20: "一个月",
    60: "3个月",
}


def normalize_horizons(
    values: Sequence[object] | None,
    *,
    default: tuple[int, ...] = DEFAULT_RESEARCH_HORIZONS,
) -> tuple[int, ...]:
    """Normalize a configured prediction-horizon list without silently reordering it."""
    source = values if values is not None else default
    result: list[int] = []
    for raw in source:
        value = int(raw)
        if value <= 0:
            raise ValueError("prediction horizons must be positive")
        if value not in result:
            result.append(value)
    if not result:
        raise ValueError("at least one prediction horizon is required")
    return tuple(result)


def section_horizons(
    strategy: Mapping[str, Any],
    section: str,
    *,
    default: tuple[int, ...] = DEFAULT_RESEARCH_HORIZONS,
) -> tuple[int, ...]:
    config = strategy.get(section, {})
    values = config.get("horizons") if isinstance(config, Mapping) else None
    return normalize_horizons(values, default=default)


def aligned_research_horizons(strategy: Mapping[str, Any]) -> tuple[int, ...]:
    """Return the shared forecast/factor horizon contract or fail on configuration drift."""
    forecast = section_horizons(strategy, "forecast")
    factors = section_horizons(strategy, "factor_analysis")
    if forecast != factors:
        raise ValueError(
            "forecast.horizons and factor_analysis.horizons must match; "
            f"got forecast={forecast}, factor_analysis={factors}"
        )
    return forecast


FORECAST_SHORTAGES = frozenset({
    "history_too_short", "feature_shortage", "feature_or_sample_shortage",
    "not_enough_neighbors", "insufficient_independent_windows",
})


def forecast_shortage(diagnostics) -> str | None:
    reason = diagnostics.get("reason") if isinstance(diagnostics, dict) else None
    return reason if isinstance(reason, str) and reason in FORECAST_SHORTAGES else None


def forecast_evidence(row, *, available: bool) -> dict:
    """Expose only consistent historical counts. Never guess missing thresholds."""
    if row is None:
        return {"unavailable_reason": "forecast_snapshot_missing"}
    diagnostics = getattr(row, "diagnostics_json", None)
    if not isinstance(diagnostics, dict):
        diagnostics = {}
    reason = forecast_shortage(diagnostics)
    result = {} if available else {"unavailable_reason": reason or "forecast_value_missing"}
    count = diagnostics.get("effective_non_overlapping_neighbor_count")
    if type(count) is not int or type(row.sample_count) is not int or not 0 <= count <= row.sample_count:
        return result
    if not available:
        minimum = diagnostics.get("minimum_effective_windows")
        if reason != "insufficient_independent_windows" or type(minimum) is not int or not count < minimum <= row.sample_count:
            return result
        result["minimum_effective_windows"] = minimum
    result["effective_non_overlapping_neighbor_count"] = count
    return result
