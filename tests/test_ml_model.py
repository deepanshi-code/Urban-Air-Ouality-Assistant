"""Tests for the AQI conversion, ML forecaster, and indoor mass-balance simulator."""

from __future__ import annotations

import json
import math
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np
import pytest

from backend.ai.ml_model import (
    FEATURE_NAMES,
    MANIFEST_PATH,
    TRAINING_DATA_PATH,
    HourlyDataset,
    SupervisedSamples,
    WinterSmogMLModel,
    build_supervised_samples,
    generate_synthetic_samples,
    load_hourly_dataset,
    ml_engine,
    pm25_to_us_aqi,
    regression_metrics,
    series_from_rows,
    skill_score,
    time_split,
    time_split_cutoff,
)


@pytest.mark.parametrize(
    ("pm25", "expected"),
    [
        (0.0, 0),
        (9.0, 50),  # top of "Good" under the 2024 EPA breakpoints
        (35.4, 100),
        (55.4, 150),
        (125.4, 200),
        (225.4, 300),
        (400.0, 443),
        (900.0, 500),  # capped beyond the scale
        (-5.0, 0),  # negative sensor noise clamps to zero
    ],
)
def test_pm25_to_aqi_breakpoints(pm25: float, expected: int) -> None:
    assert pm25_to_us_aqi(pm25) == expected


def test_aqi_is_monotonic() -> None:
    values = [pm25_to_us_aqi(x / 2) for x in range(0, 1200)]
    assert values == sorted(values)


def test_model_quality_metrics() -> None:
    # The old threshold (R² > 0.85) measured fit to the synthetic formula. On real, held-out data the honest
    # bar is: the model beats the persistence baseline on the same test samples, and R² is a valid score.
    summary = ml_engine.get_explainability_summary()
    assert summary["data_source"] == "open-meteo-historical"
    assert 0.0 < summary["r2_score"] <= 1.0
    assert summary["r2_score"] > summary["baseline"]["r2_score"]
    assert 0 < summary["mae_ugm3"] < summary["baseline"]["mae_ugm3"]
    assert summary["skill_vs_persistence"] > 0
    assert len(summary["feature_importances"]) == len(FEATURE_NAMES)
    assert sum(f["importance_pct"] for f in summary["feature_importances"]) == pytest.approx(100, abs=1)


def _forecast(**kwargs):
    defaults = {"current_pm25": 145.0, "temperature_c": 9.0, "wind_speed_kmh": 5.0, "humidity_pct": 78.0}
    return ml_engine.predict_24h_trajectory(**{**defaults, **kwargs})


def test_forecast_has_24_hours_and_one_3h_safe_window() -> None:
    forecast = _forecast()
    trajectory = forecast["trajectory"]
    assert len(trajectory) == 24
    safe = [i for i, p in enumerate(trajectory) if p["is_ventilation_safe"]]
    assert len(safe) == 3
    assert safe == list(range(safe[0], safe[0] + 3))  # consecutive hours


def test_forecast_uses_supplied_local_time() -> None:
    forecast = _forecast(now=datetime(2026, 12, 1, 7, 30))
    assert forecast["trajectory"][0]["time_label"] == "07:00"
    assert forecast["trajectory"][0]["hour"] == 7


def test_cold_calm_weather_raises_inversion_risk() -> None:
    calm = _forecast(temperature_c=2.0, wind_speed_kmh=2.0)
    windy = _forecast(temperature_c=20.0, wind_speed_kmh=25.0)
    assert calm["inversion_risk_score"] > windy["inversion_risk_score"]
    assert calm["inversion_level"] == "High"
    assert windy["inversion_level"] == "Low"


def test_live_hourly_data_is_blended() -> None:
    base = _forecast(now=datetime(2026, 12, 1, 12, 0))
    blended = _forecast(now=datetime(2026, 12, 1, 12, 0), live_hourly_pm25=[5.0] * 24)
    assert blended["trajectory"][5]["pm25"] < base["trajectory"][5]["pm25"]


def test_mass_balance_optimised_choices_reduce_dose() -> None:
    trajectory = _forecast()["trajectory"]
    best = ml_engine.simulate_indoor_mass_balance(
        trajectory, cooking_fuel="induction", purifier_mode="hepa_13", window_habit="smart_window", mask_type="n95"
    )
    baseline = ml_engine.simulate_indoor_mass_balance(trajectory)
    assert best["scenario_avg_indoor_pm25"] < best["baseline_avg_indoor_pm25"]
    assert best["lung_dose_reduction_pct"] > 25
    assert baseline["lung_dose_reduction_pct"] == 0
    assert len(best["hourly_comparison"]) == 24


def test_safe_window_end_label_is_three_hours_after_start() -> None:
    for start in range(24):
        window = _forecast(now=datetime(2026, 12, 1, start, 0))["safe_ventilation_window"]
        start_hour = int(window["start_label"][:2])
        assert window["end_label"] == f"{(start_hour + 3) % 24:02d}:00"


# --------------------------------------------------------------------------- real-data pipeline


def _rows(city: str, n_hours: int, *, start: datetime = datetime(2026, 1, 1), skip: frozenset[int] = frozenset()):
    """Tiny deterministic hourly series: pm25 = 10 + i, temp = 100 + i, rh = 50 + i % 7, wind = 1 + i % 5."""
    return [
        {
            "city": city,
            "time_utc": (start + timedelta(hours=i)).strftime("%Y-%m-%dT%H:%M"),
            "pm25": str(10.0 + i),
            "temp_c": str(100.0 + i),
            "rh_pct": str(50.0 + i % 7),
            "wind_kmh": str(1.0 + i % 5),
        }
        for i in range(n_hours)
        if i not in skip
    ]


def _hours_since_start(samples: SupervisedSamples, dataset: HourlyDataset) -> tuple[np.ndarray, np.ndarray]:
    start = dataset.series[0].start_hour
    return samples.origin_hour - start, samples.target_hour - start


def test_samples_align_targets_and_features_with_the_right_hours() -> None:
    dataset = series_from_rows(_rows("A", 30), {"A": 0.0})
    samples = build_supervised_samples(dataset, horizons=(1, 5))
    origin, target = _hours_since_start(samples, dataset)
    np.testing.assert_array_equal(target - origin, samples.horizon)
    np.testing.assert_allclose(samples.y, 10.0 + target)  # target is PM2.5 at t+k
    np.testing.assert_allclose(samples.pm25_t, 10.0 + origin)
    np.testing.assert_allclose(samples.X[:, 0], 10.0 + origin)  # current reading at t
    np.testing.assert_allclose(samples.X[:, 2], 100.0 + target)  # forecast weather at t+k (documented)
    np.testing.assert_allclose(samples.X[:, 4], 1.0 + target % 5)
    np.testing.assert_allclose(samples.X[:, 9], samples.horizon)
    has_trend = origin >= 3
    np.testing.assert_allclose(samples.X[has_trend, 1], 3.0)  # pm25[t] - pm25[t-3]
    assert np.isnan(samples.X[~has_trend, 1]).all()
    assert samples.X.shape[1] == len(FEATURE_NAMES)
    assert len(samples) == (30 - 1) + (30 - 5)


def test_pm25_features_never_use_values_after_the_origin() -> None:
    rows = _rows("A", 40)
    base = build_supervised_samples(series_from_rows(rows, {"A": 0.0}), horizons=(6,))
    for row in rows[20:]:
        row["pm25"] = "999.0"  # tamper with every PM2.5 value from hour 20 on
    tampered = build_supervised_samples(series_from_rows(rows, {"A": 0.0}), horizons=(6,))
    before = base.origin_hour < base.origin_hour.min() + 20
    np.testing.assert_array_equal(base.X[before][:, :2], tampered.X[before][:, :2])
    # Only weather/time columns (taken at t+k, documented as forecast inputs) may look ahead; PM2.5 never does.
    np.testing.assert_array_equal(base.X[:, 2:], tampered.X[:, 2:])


def test_gaps_drop_samples_and_hide_trend() -> None:
    dataset = series_from_rows(_rows("A", 30, skip=frozenset({10})), {"A": 0.0})
    assert dataset.rows == 29
    samples = build_supervised_samples(dataset, horizons=(2,))
    origin, target = _hours_since_start(samples, dataset)
    assert 10 not in origin and 10 not in target
    assert np.isnan(samples.X[origin == 13, 1]).all()  # t-3 is the missing hour


def test_local_hour_uses_city_utc_offset() -> None:
    dataset = series_from_rows(_rows("A", 10), {"A": 5.5})
    samples = build_supervised_samples(dataset, horizons=(1,))
    first = samples.subset(samples.origin_hour == samples.origin_hour.min())
    local_hour = 6  # target 01:00 UTC + 5.5 h = 06:30 local, floored to hour 6
    angle = 2 * np.pi * local_hour / 24
    assert first.X[0, 7] == pytest.approx(np.sin(angle))
    assert first.X[0, 8] == pytest.approx(np.cos(angle))


def test_time_split_keeps_test_period_out_of_training() -> None:
    dataset = series_from_rows(_rows("A", 24 * 20) + _rows("B", 24 * 20), {"A": 0.0, "B": 1.0})
    samples = build_supervised_samples(dataset)
    cutoff = time_split_cutoff(dataset.last_hour, test_days=5)
    assert cutoff == dataset.last_hour - 5 * 24 + 1
    train, test = time_split(samples, cutoff)
    assert train.any() and test.any()
    assert not (train & test).any()
    assert (samples.target_hour[train] < cutoff).all()  # no test-period target is learned
    assert (samples.origin_hour[test] >= cutoff).all()
    # samples whose origin is before the cutoff but whose target is inside it belong to neither set
    straddling = (samples.origin_hour < cutoff) & (samples.target_hour >= cutoff)
    assert straddling.any() and not (train | test)[straddling].any()


def test_regression_metrics_and_persistence_maths() -> None:
    y = np.array([10.0, 20.0, 30.0, 40.0])
    persistence = np.array([12.0, 18.0, 33.0, 37.0])
    metrics = regression_metrics(y, persistence)
    assert metrics["mae_ugm3"] == pytest.approx(2.5)
    assert metrics["rmse_ugm3"] == pytest.approx(round(math.sqrt((4 + 4 + 9 + 9) / 4), 2))
    assert metrics["r2_score"] == pytest.approx(round(1 - 26 / 500, 4))
    assert regression_metrics(y, y)["r2_score"] == 1.0
    assert regression_metrics(np.ones(3), np.ones(3))["r2_score"] == 0.0  # constant target: defined as 0


def test_skill_score() -> None:
    assert skill_score(15.0, 20.0) == pytest.approx(0.25)
    assert skill_score(20.0, 20.0) == 0.0
    assert skill_score(30.0, 20.0) == pytest.approx(-0.5)
    assert skill_score(5.0, 0.0) == 0.0


def test_reported_skill_matches_its_definition() -> None:
    summary = ml_engine.get_explainability_summary()
    expected = skill_score(summary["mae_ugm3"], summary["baseline"]["mae_ugm3"])
    assert summary["skill_vs_persistence"] == pytest.approx(expected)
    assert [h["horizon_h"] for h in summary["mae_by_horizon"]] == [1, 3, 6, 12, 18, 24]


@pytest.fixture(scope="module")
def synthetic_engine(tmp_path_factory: pytest.TempPathFactory) -> WinterSmogMLModel:
    return WinterSmogMLModel(data_path=tmp_path_factory.mktemp("nodata") / "missing.csv.gz")


def test_missing_data_file_falls_back_to_synthetic(synthetic_engine: WinterSmogMLModel) -> None:
    summary = synthetic_engine.get_explainability_summary()
    assert summary["data_source"] == "synthetic"
    assert summary["benchmark"] is None
    assert synthetic_engine.blend_weights == [1.0] * 24  # no persistence blend without real history
    assert summary["training_data"] == {"cities": [], "date_range": None, "hours": 0, "rows": 0}
    assert "formula" in summary["evaluation"]
    forecast = synthetic_engine.predict_24h_trajectory(145.0, 9.0, 5.0, 78.0)
    assert len(forecast["trajectory"]) == 24


def test_unreadable_data_file_falls_back_to_synthetic(tmp_path: Path) -> None:
    bad = tmp_path / "hourly.csv.gz"
    bad.write_bytes(b"not a gzip file")
    assert WinterSmogMLModel(data_path=bad).metrics.data_source == "synthetic"


def test_no_data_path_uses_synthetic() -> None:
    assert WinterSmogMLModel(data_path=None).metrics.data_source == "synthetic"


def test_csv_without_rows_is_rejected() -> None:
    with pytest.raises(ValueError, match="no usable rows"):
        series_from_rows([], {})


def test_explainability_summary_keys_and_types() -> None:
    summary = ml_engine.get_explainability_summary()
    expected_types: dict[str, type] = {
        "model_name": str,
        "algorithm": str,
        "data_source": str,
        "r2_score": float,
        "mae_ugm3": float,
        "rmse_ugm3": float,
        "training_samples": int,
        "test_samples": int,
        "feature_importances": list,
        "equations": dict,
        "training_data": dict,
        "evaluation": str,
        "baseline": dict,
        "skill_vs_persistence": float,
        "mae_by_horizon": list,
        "benchmark": dict,
    }
    for key, kind in expected_types.items():
        assert isinstance(summary[key], kind), key
    assert set(summary["equations"]) == {"dispersion", "indoor_ode"}
    assert set(summary["baseline"]) == {"mae_ugm3", "rmse_ugm3", "r2_score"}
    for row in summary["mae_by_horizon"]:
        assert row["model_mae_ugm3"] > 0 and row["persistence_mae_ugm3"] > 0
    assert summary["training_samples"] > 10_000 and summary["test_samples"] > 10_000


def test_committed_training_file_is_real_open_meteo_data() -> None:
    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    assert TRAINING_DATA_PATH.stat().st_size < 2_000_000
    dataset = load_hourly_dataset()
    assert dataset.rows == manifest["rows"]
    assert dataset.cities == manifest["cities"]
    assert len(dataset.cities) == 8
    summary = ml_engine.get_explainability_summary()
    assert summary["data_source"] == "open-meteo-historical"
    assert summary["training_data"]["rows"] == manifest["rows"]
    assert summary["training_data"]["date_range"] == manifest["date_range"]
    for s in dataset.series:
        finite = s.pm25[np.isfinite(s.pm25)]
        assert finite.min() >= 0 and finite.max() < 1000  # plausible PM2.5 range


def test_synthetic_generator_is_deterministic() -> None:
    a, b = generate_synthetic_samples(50, seed=3), generate_synthetic_samples(50, seed=3)
    np.testing.assert_array_equal(a.y, b.y)
    assert a.X.shape == (50, len(FEATURE_NAMES))


# ---- saved offline evaluation (scripts/evaluate_model.py) -------------------------------------

from backend.ai import ml_model as _ml  # noqa: E402


def test_committed_evaluation_matches_committed_data() -> None:
    dataset = _ml.load_hourly_dataset()
    saved = _ml.load_evaluation(dataset, seed=42)
    assert saved is not None, "evaluation.json is missing or stale: run `python -m scripts.evaluate_model`"
    assert saved.data_source == _ml.DATA_SOURCE_REAL
    assert saved.mae_ugm3 < saved.baseline["mae_ugm3"]


def test_stale_missing_or_corrupt_evaluation_is_ignored(tmp_path: Path) -> None:
    dataset = _ml.load_hourly_dataset()
    assert _ml.load_evaluation(dataset, seed=42, path=tmp_path / "missing.json") is None
    corrupt = tmp_path / "corrupt.json"
    corrupt.write_text("{not json", encoding="utf-8")
    assert _ml.load_evaluation(dataset, seed=42, path=corrupt) is None
    stale = tmp_path / "stale.json"
    _ml.save_evaluation(_ml.ml_engine.metrics, dataset, seed=7, path=stale)
    assert _ml.load_evaluation(dataset, seed=42, path=stale) is None  # different seed => different model
    assert _ml.load_evaluation(dataset, seed=7, path=stale) is not None


def test_saved_evaluation_round_trips(tmp_path: Path) -> None:
    dataset = _ml.load_hourly_dataset()
    path = tmp_path / "evaluation.json"
    _ml.save_evaluation(_ml.ml_engine.metrics, dataset, seed=42, path=path)
    loaded = _ml.load_evaluation(dataset, seed=42, path=path)
    assert loaded == _ml.ml_engine.metrics
    assert json.loads(path.read_text(encoding="utf-8"))["fingerprint"]["rows"] == dataset.rows


def test_evaluation_with_wrong_blend_weights_is_ignored(tmp_path: Path) -> None:
    dataset = _ml.load_hourly_dataset()
    path = tmp_path / "evaluation.json"
    _ml.save_evaluation(_ml.ml_engine.metrics, dataset, seed=42, path=path)
    payload = json.loads(path.read_text(encoding="utf-8"))
    payload["metrics"]["blend_weights"] = [1.0, 1.0]
    path.write_text(json.dumps(payload), encoding="utf-8")
    assert _ml.load_evaluation(dataset, seed=42, path=path) is None


def test_served_model_uses_validation_blend_weights() -> None:
    weights = ml_engine.blend_weights
    assert len(weights) == 24
    assert all(0.0 <= w <= 1.0 for w in weights)
    assert weights[0] < 1.0  # the raw model over-reacts at 1 h, so validation leans on persistence there


def test_zero_blend_weights_reduce_the_forecast_to_persistence(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(ml_engine.metrics, "blend_weights", [0.0] * 24)
    forecast = _forecast(current_pm25=80.0, now=datetime(2026, 12, 1, 12, 0))
    assert {p["pm25"] for p in forecast["trajectory"]} == {80.0}


def test_full_blend_weights_use_the_raw_model(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(ml_engine.metrics, "blend_weights", [1.0] * 24)
    forecast = _forecast(current_pm25=80.0, now=datetime(2026, 12, 1, 12, 0))
    assert len({p["pm25"] for p in forecast["trajectory"]}) > 1
