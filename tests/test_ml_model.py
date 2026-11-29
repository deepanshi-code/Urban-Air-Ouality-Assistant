"""Tests for the AQI conversion, ML forecaster, and indoor mass-balance simulator."""

from __future__ import annotations

from datetime import datetime

import pytest

from backend.ai.ml_model import ml_engine, pm25_to_us_aqi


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
    summary = ml_engine.get_explainability_summary()
    assert summary["r2_score"] > 0.85
    assert summary["mae_ugm3"] > 0
    assert len(summary["feature_importances"]) == 7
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
