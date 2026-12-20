"""Unit tests for the benchmark building blocks: splits, baselines, blends and metrics."""

from __future__ import annotations

from datetime import datetime, timedelta

import numpy as np
import pytest

from backend.ai.forecast_data import (
    SplitPlan,
    build_supervised_samples,
    hourly_climatology,
    series_from_rows,
)
from backend.ai.forecast_eval import (
    AQI_CATEGORY_NAMES,
    MODEL,
    PERSISTENCE,
    PERSISTENCE_CLIMATOLOGY,
    SEASONAL_NAIVE,
    apply_blend,
    aqi_category,
    baseline_forecasts,
    benchmark_report,
    best_baseline,
    blend_effect,
    blend_note,
    fit_blend_weights,
    score_forecast,
    summarise,
)
from backend.ai.ml_model import pm25_to_us_aqi


def _rows(city: str, values: list[float], start: datetime = datetime(2026, 1, 1)) -> list[dict[str, str]]:
    return [
        {
            "city": city,
            "time_utc": (start + timedelta(hours=i)).strftime("%Y-%m-%dT%H:%M"),
            "pm25": str(v),
            "temp_c": "10",
            "rh_pct": "60",
            "wind_kmh": "5",
        }
        for i, v in enumerate(values)
    ]


def _aqi_band(aqi: int) -> int:
    for idx, upper in enumerate((50, 100, 150, 200, 300)):
        if aqi <= upper:
            return idx
    return 5


def test_aqi_category_matches_the_aqi_conversion() -> None:
    concentrations = np.round(np.arange(0.0, 600.0, 0.05), 2)
    expected = [_aqi_band(pm25_to_us_aqi(c)) for c in concentrations]
    np.testing.assert_array_equal(aqi_category(concentrations), expected)
    assert aqi_category(np.array([-3.0]))[0] == 0
    assert len(AQI_CATEGORY_NAMES) == 6


def test_score_forecast_reports_bias_and_category_accuracy() -> None:
    y = np.array([5.0, 20.0, 50.0, 100.0])
    pred = np.array([7.0, 20.0, 60.0, 90.0])  # categories: Good/Good, Mod/Mod, USG/Unhealthy, Unhealthy/Unhealthy
    scores = score_forecast(y, pred)
    assert scores["bias_ugm3"] == pytest.approx(0.5)
    assert scores["aqi_category_accuracy"] == pytest.approx(0.75)
    assert scores["mae_ugm3"] == pytest.approx(5.5)
    assert scores["samples"] == 4


def test_fit_blend_weights_recovers_the_best_mixture() -> None:
    rng = np.random.default_rng(0)
    truth = rng.uniform(10, 100, size=400)
    candidate = truth + 10.0  # biased up
    reference = truth - 10.0  # biased down: the 50/50 mixture is exact
    horizon = np.repeat(np.array([1, 2], dtype=np.int64), 200)
    candidate[horizon == 2] = truth[horizon == 2]  # at 2 h the candidate is perfect
    weights = fit_blend_weights(truth, candidate, reference, horizon, horizons=(1, 2, 3))
    assert weights[:2] == [0.5, 1.0]
    assert weights[2] == 1.0  # no samples at 3 h: keep the model
    blended = apply_blend(candidate, reference, horizon, weights)
    np.testing.assert_allclose(blended, truth)


def test_fit_blend_weights_prefers_reference_on_ties() -> None:
    y = np.array([1.0, 2.0])
    same = np.array([1.0, 2.0])
    assert fit_blend_weights(y, same, same, np.array([1, 1], dtype=np.int64), horizons=(1,)) == [0.0]


def test_baselines_use_only_information_available_at_the_origin() -> None:
    values = [float(i % 24) + 100.0 * (i // 24) for i in range(24 * 4)]  # each day 100 higher than the last
    dataset = series_from_rows(_rows("A", values), {"A": 0.0})
    samples = build_supervised_samples(dataset, horizons=(1, 24))
    origin = samples.origin_hour - dataset.first_hour
    target = samples.target_hour - dataset.first_hour
    has_lag = target >= 24
    np.testing.assert_allclose(samples.lag24[has_lag], np.asarray(values)[target[has_lag] - 24])
    assert np.isnan(samples.lag24[~has_lag]).all()
    assert (target[has_lag] - 24 <= origin[has_lag]).all()  # yesterday's value is known at the origin
    np.testing.assert_array_equal(samples.local_hour, target % 24)
    assert (samples.city == 0).all()

    clim = hourly_climatology(dataset, before_hour=dataset.first_hour + 48)  # first two days only
    np.testing.assert_allclose(clim[0], np.arange(24) + 50.0)
    forecasts = baseline_forecasts(samples, clim, [1.0] * 24)
    np.testing.assert_allclose(forecasts[PERSISTENCE], samples.pm25_t)
    np.testing.assert_allclose(forecasts[PERSISTENCE_CLIMATOLOGY], samples.pm25_t)  # weight 1 on persistence
    seasonal = forecasts[SEASONAL_NAIVE]
    np.testing.assert_allclose(seasonal[~has_lag], samples.pm25_t[~has_lag])  # falls back to persistence


def test_climatology_fills_empty_hours_and_rejects_no_history() -> None:
    dataset = series_from_rows(_rows("A", [10.0, 20.0, 30.0]), {"A": 0.0})
    clim = hourly_climatology(dataset, before_hour=dataset.first_hour + 2)
    assert clim[0, 0] == 10.0 and clim[0, 1] == 20.0
    assert clim[0, 5] == pytest.approx(15.0)  # empty hour bin: city mean
    with pytest.raises(ValueError, match=r"no PM2\.5 history"):
        hourly_climatology(dataset, before_hour=dataset.first_hour)


def test_split_plan_keeps_train_validation_and_test_disjoint() -> None:
    dataset = series_from_rows(_rows("A", [float(i % 50 + 5) for i in range(24 * 40)]), {"A": 0.0})
    plan = SplitPlan.for_dataset(dataset, test_days=5, validation_days=5)
    assert plan.test_start - plan.validation_start == 5 * 24
    samples = build_supervised_samples(dataset)
    train, val = plan.train_for_validation(samples), plan.validation(samples)
    final_train, test = plan.train_for_test(samples), plan.test(samples)
    assert train.any() and val.any() and test.any()
    assert not (train & val).any() and not (val & test).any() and not (final_train & test).any()
    assert (samples.target_hour[train] < plan.validation_start).all()
    assert (samples.target_hour[val] < plan.test_start).all()
    assert (samples.origin_hour[val] >= plan.validation_start).all()
    assert (samples.target_hour[final_train] < plan.test_start).all()


def test_horizons_outside_one_to_24_are_rejected() -> None:
    dataset = series_from_rows(_rows("A", [10.0] * 30), {"A": 0.0})
    with pytest.raises(ValueError, match="between 1 and 24"):
        build_supervised_samples(dataset, horizons=(25,))


def test_report_summary_and_blend_effect() -> None:
    values = [float(20 + (i % 24) + 5 * (i // 24)) for i in range(24 * 6)]  # no baseline is exact
    dataset = series_from_rows(_rows("A", values) + _rows("B", values), {"A": 0.0, "B": 0.0})
    samples = build_supervised_samples(dataset, horizons=(1, 3, 6))
    clim = hourly_climatology(dataset, before_hour=dataset.last_hour)
    forecasts = {MODEL: samples.y.copy(), "model_unblended": samples.y + 1.0, **baseline_forecasts(samples, clim, [0.5] * 24)}
    report = benchmark_report(samples, forecasts, dataset.cities, horizons=(1, 3, 6, 12))
    assert [row["horizon_h"] for row in report["by_horizon"]] == [1, 3, 6]  # 12 h has no samples
    assert [row["city"] for row in report["by_city"]] == ["A", "B"]
    assert report["overall"][MODEL]["mae_ugm3"] == 0.0

    weights = [0.25] * 24
    summary = summarise(report, weights, "protocol text")
    assert summary["protocol"] == "protocol text"
    assert {m["key"] for m in summary["methods"]} == set(forecasts)
    assert all(h["skill_vs_best_baseline"] == 1.0 for h in summary["horizons"])  # a perfect model
    assert summary["best_baseline"] and "0.25" in summary["blend_note"]
    assert best_baseline(report["overall"]) in {"persistence", "seasonal_naive", "climatology", PERSISTENCE_CLIMATOLOGY}

    effect = blend_effect(samples, samples.y + 2.0, samples.y, weights)
    assert [row["horizon_h"] for row in effect] == [1, 3, 6]
    assert all(row["unblended_mae_ugm3"] == 2.0 and row["blended_mae_ugm3"] == 0.0 for row in effect)


def test_blend_note_lists_weights() -> None:
    note = blend_note([0.1 * (k % 10) for k in range(1, 25)], horizons=(1, 24))  # weights[k - 1] is horizon k
    assert "1 h 0.10" in note and "24 h 0.40" in note
    assert "validation" in note
