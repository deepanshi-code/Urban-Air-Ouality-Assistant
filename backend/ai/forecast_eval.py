"""
Forecast evaluation: error metrics, reference baselines, horizon blends and the benchmark report.

Everything here works on plain prediction arrays, so the same code scores the gradient-boosting
model and every baseline on exactly the same (origin, horizon) test samples.

Baselines (all use only information available at the forecast origin):

* ``persistence``: PM2.5 stays at the current reading.
* ``seasonal_naive``: the value 24 h before the target hour (same hour yesterday).
* ``climatology``: per-city mean PM2.5 for the target's local hour of day, from training data only.
* ``persistence_climatology_blend``: ``a_k * persistence + (1 - a_k) * climatology`` with ``a_k`` chosen
  per horizon on the validation window (the same protocol as the model's own blend).
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

import numpy as np
import numpy.typing as npt

from backend.ai.forecast_data import FloatArray, IntArray, SupervisedSamples
from backend.models import BenchmarkHorizon, BenchmarkMethod, BenchmarkSummary, ErrorMetrics

BENCHMARK_HORIZONS = (1, 3, 6, 12, 18, 24)
BLEND_GRID = np.round(np.linspace(0.0, 1.0, 21), 2)  # 0.00, 0.05, ..., 1.00

# Upper PM2.5 bound (µg/m³, rounded to 0.1) of each US-EPA AQI category (2024 breakpoints); above the
# last bound is "Hazardous". Matches ``pm25_to_us_aqi`` in ml_model (checked by a test).
AQI_CATEGORY_UPPER = np.array([9.0, 35.4, 55.4, 125.4, 225.4])
AQI_CATEGORY_NAMES = (
    "Good",
    "Moderate",
    "Unhealthy for sensitive groups",
    "Unhealthy",
    "Very unhealthy",
    "Hazardous",
)

MODEL = "model"
MODEL_UNBLENDED = "model_unblended"
PERSISTENCE = "persistence"
SEASONAL_NAIVE = "seasonal_naive"
CLIMATOLOGY = "climatology"
PERSISTENCE_CLIMATOLOGY = "persistence_climatology_blend"
BASELINES = (PERSISTENCE, SEASONAL_NAIVE, CLIMATOLOGY, PERSISTENCE_CLIMATOLOGY)
METHOD_LABELS = {
    MODEL: "Model (blended with persistence, served)",
    MODEL_UNBLENDED: "Model before blending",
    PERSISTENCE: "Persistence",
    SEASONAL_NAIVE: "Seasonal naive (24 h earlier)",
    CLIMATOLOGY: "Hourly climatology",
    PERSISTENCE_CLIMATOLOGY: "Persistence → climatology blend",
}


# --------------------------------------------------------------------------- metrics


def regression_metrics(y_true: FloatArray, y_pred: FloatArray) -> ErrorMetrics:
    """MAE, RMSE and R² (R² = 1 - SSE/SST around the test-set mean)."""
    err = y_true - y_pred
    sst = float(np.sum((y_true - y_true.mean()) ** 2))
    r2 = 1.0 - float(np.sum(err**2)) / sst if sst > 0 else 0.0
    return {
        "mae_ugm3": round(float(np.mean(np.abs(err))), 2),
        "rmse_ugm3": round(float(np.sqrt(np.mean(err**2))), 2),
        "r2_score": round(r2, 4),
    }


def skill_score(mae_model: float, mae_reference: float) -> float:
    """MAE skill relative to a reference forecast: 1 is perfect, 0 is no better, < 0 is worse."""
    return round(1.0 - mae_model / mae_reference, 4) if mae_reference > 0 else 0.0


def aqi_category(pm25: FloatArray) -> IntArray:
    """US-EPA AQI category index (0 = Good ... 5 = Hazardous) of each PM2.5 concentration."""
    concentration = np.round(np.maximum(np.asarray(pm25, dtype=np.float64), 0.0), 1)
    return np.searchsorted(AQI_CATEGORY_UPPER, concentration, side="left").astype(np.int64)


def score_forecast(y_true: FloatArray, y_pred: FloatArray) -> dict[str, float]:
    """MAE, RMSE, R², bias (mean of forecast - observed) and share of forecasts in the right AQI category."""
    metrics = regression_metrics(y_true, y_pred)
    return {
        "mae_ugm3": metrics["mae_ugm3"],
        "rmse_ugm3": metrics["rmse_ugm3"],
        "r2_score": metrics["r2_score"],
        "bias_ugm3": round(float(np.mean(y_pred - y_true)), 2),
        "aqi_category_accuracy": round(float(np.mean(aqi_category(y_pred) == aqi_category(y_true))), 4),
        "samples": len(y_true),
    }


# --------------------------------------------------------------------------- blends


def fit_blend_weights(
    y_true: FloatArray,
    candidate: FloatArray,
    reference: FloatArray,
    horizon: IntArray,
    horizons: Sequence[int] = tuple(range(1, 25)),
) -> list[float]:
    """
    Per-horizon weight ``w_k`` on ``candidate`` (``1 - w_k`` on ``reference``) that minimises MAE.

    Searched over ``BLEND_GRID``; ties go to the smaller weight (the simpler reference). Returns a list
    indexed by ``k - 1`` for k = 1..max(horizons); a horizon without samples keeps ``w_k = 1``.
    """
    weights = [1.0] * max(horizons)
    for k in horizons:
        mask = horizon == k
        if not mask.any():
            continue
        y, c, r = y_true[mask], candidate[mask], reference[mask]
        maes = [float(np.mean(np.abs(y - (w * c + (1.0 - w) * r)))) for w in BLEND_GRID]
        weights[k - 1] = float(BLEND_GRID[int(np.argmin(maes))])
    return weights


def apply_blend(candidate: FloatArray, reference: FloatArray, horizon: IntArray, weights: Sequence[float]) -> FloatArray:
    """``w_k * candidate + (1 - w_k) * reference`` with ``w_k`` looked up by each sample's horizon."""
    w = np.asarray(weights, dtype=np.float64)[horizon - 1]
    return np.asarray(w * candidate + (1.0 - w) * reference, dtype=np.float64)


# --------------------------------------------------------------------------- baselines


def climatology_forecast(samples: SupervisedSamples, climatology: FloatArray) -> FloatArray:
    """Look up the per-city, per-local-hour climatology at each sample's target hour."""
    return np.asarray(climatology[samples.city, samples.local_hour], dtype=np.float64)


def seasonal_naive_forecast(samples: SupervisedSamples) -> FloatArray:
    """PM2.5 at the same hour yesterday; persistence where that hour is missing."""
    return np.where(np.isfinite(samples.lag24), samples.lag24, samples.pm25_t)


def baseline_forecasts(
    samples: SupervisedSamples, climatology: FloatArray, climatology_weights: Sequence[float]
) -> dict[str, FloatArray]:
    """All reference forecasts for ``samples``; ``climatology_weights`` are the weights on persistence."""
    clim = climatology_forecast(samples, climatology)
    return {
        PERSISTENCE: samples.pm25_t,
        SEASONAL_NAIVE: seasonal_naive_forecast(samples),
        CLIMATOLOGY: clim,
        PERSISTENCE_CLIMATOLOGY: apply_blend(samples.pm25_t, clim, samples.horizon, climatology_weights),
    }


# --------------------------------------------------------------------------- report


def benchmark_report(
    samples: SupervisedSamples,
    forecasts: Mapping[str, FloatArray],
    city_names: Sequence[str],
    horizons: Sequence[int] = BENCHMARK_HORIZONS,
) -> dict[str, Any]:
    """Score every forecast overall, per horizon and per city on the same samples."""

    def score_all(mask: npt.NDArray[np.bool_]) -> dict[str, dict[str, float]]:
        return {name: score_forecast(samples.y[mask], pred[mask]) for name, pred in forecasts.items()}

    everything = np.ones(len(samples), dtype=bool)
    by_horizon = [{"horizon_h": k, "methods": score_all(samples.horizon == k)} for k in horizons if (samples.horizon == k).any()]
    by_city = [
        {"city": name, "methods": score_all(samples.city == idx)}
        for idx, name in enumerate(city_names)
        if (samples.city == idx).any()
    ]
    return {"overall": score_all(everything), "by_horizon": by_horizon, "by_city": by_city}


def blend_effect(
    samples: SupervisedSamples, unblended: FloatArray, blended: FloatArray, weights: Sequence[float]
) -> list[dict[str, float]]:
    """Test MAE before and after the persistence blend at every horizon (to show where it does not help)."""
    rows: list[dict[str, float]] = []
    for k in sorted(set(samples.horizon.tolist())):
        mask = samples.horizon == k
        y = samples.y[mask]
        rows.append(
            {
                "horizon_h": k,
                "blend_weight": weights[k - 1],
                "unblended_mae_ugm3": round(float(np.mean(np.abs(y - unblended[mask]))), 2),
                "blended_mae_ugm3": round(float(np.mean(np.abs(y - blended[mask]))), 2),
                "persistence_mae_ugm3": round(float(np.mean(np.abs(y - samples.pm25_t[mask]))), 2),
            }
        )
    return rows


def best_baseline(methods: Mapping[str, Mapping[str, float]]) -> str:
    """Key of the baseline with the lowest MAE (first in ``BASELINES`` order on ties)."""
    return min((b for b in BASELINES if b in methods), key=lambda b: methods[b]["mae_ugm3"])


def blend_note(weights: Sequence[float], horizons: Sequence[int] = BENCHMARK_HORIZONS) -> str:
    """Plain-language description of the model/persistence blend and its weights."""
    listed = ", ".join(f"{k} h {weights[k - 1]:.2f}" for k in horizons)
    return (
        "Served forecast = w_k × gradient boosting + (1 − w_k) × persistence. Each w_k was chosen by least MAE "
        "on a 14-day validation window before the test period (grid 0 to 1 in steps of 0.05), never on test data. "
        f"Weights on the model: {listed}."
    )


def summarise(report: Mapping[str, Any], weights: Sequence[float], protocol: str) -> BenchmarkSummary:
    """Compact benchmark for the Model Lab: overall method table and per-horizon skill."""
    overall = report["overall"]
    methods: list[BenchmarkMethod] = [
        {
            "key": key,
            "label": METHOD_LABELS[key],
            "mae_ugm3": scores["mae_ugm3"],
            "rmse_ugm3": scores["rmse_ugm3"],
            "r2_score": scores["r2_score"],
            "bias_ugm3": scores["bias_ugm3"],
            "aqi_category_accuracy": scores["aqi_category_accuracy"],
        }
        for key, scores in overall.items()
    ]
    horizons: list[BenchmarkHorizon] = []
    for row in report["by_horizon"]:
        scores = row["methods"]
        best = best_baseline(scores)
        model_mae = scores[MODEL]["mae_ugm3"]
        horizons.append(
            {
                "horizon_h": row["horizon_h"],
                "blend_weight": weights[row["horizon_h"] - 1],
                "model_mae_ugm3": model_mae,
                "persistence_mae_ugm3": scores[PERSISTENCE]["mae_ugm3"],
                "best_baseline": METHOD_LABELS[best],
                "best_baseline_mae_ugm3": scores[best]["mae_ugm3"],
                "skill_vs_persistence": skill_score(model_mae, scores[PERSISTENCE]["mae_ugm3"]),
                "skill_vs_best_baseline": skill_score(model_mae, scores[best]["mae_ugm3"]),
            }
        )
    best_overall = best_baseline(overall)
    return {
        "methods": methods,
        "horizons": horizons,
        "best_baseline": METHOD_LABELS[best_overall],
        "skill_vs_best_baseline": skill_score(overall[MODEL]["mae_ugm3"], overall[best_overall]["mae_ugm3"]),
        "blend_note": blend_note(weights),
        "protocol": protocol,
    }
