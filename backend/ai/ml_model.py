"""
Winter Smog & Indoor Air Quality Machine Learning Engine.

Provides:
1. A scikit-learn GradientBoostingRegressor trained on atmospheric winter-inversion
   features (thermal inversion strength, wind dispersion, humidity growth, diurnal
   traffic/heating cycle, and baseline pollution) to predict 24-hour PM2.5 & AQI.
2. A discrete-time Indoor Air Quality (IAQ) mass-balance differential simulator
   evaluating building infiltration, cooking spikes, window schedules, and filtration.
3. Model explainability telemetry (R^2, MAE, RMSE, feature importances).
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

import numpy as np
import numpy.typing as npt
from sklearn.ensemble import GradientBoostingRegressor
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score
from sklearn.model_selection import train_test_split
from sklearn.preprocessing import StandardScaler

from backend.models import FeatureImportance, Forecast, ForecastPoint, HourlyComparison, IndoorSimulation

FEATURE_NAMES = [
    "Baseline PM2.5 (µg/m³)",
    "Thermal Inversion Index",
    "Wind Speed (km/h)",
    "Relative Humidity (%)",
    "Diurnal Traffic & Heating Factor",
    "Hour Sin Component",
    "Hour Cos Component",
]


def pm25_to_us_aqi(pm25: float) -> int:
    """Convert PM2.5 concentration (µg/m³) to US EPA AQI using official breakpoints."""
    c = max(0.0, round(pm25, 1))
    breakpoints = [
        (0.0, 9.0, 0, 50),
        (9.1, 35.4, 51, 100),
        (35.5, 55.4, 101, 150),
        (55.5, 125.4, 151, 200),
        (125.5, 225.4, 201, 300),
        (225.5, 325.4, 301, 400),
        (325.5, 500.4, 401, 500),
    ]
    for c_low, c_high, i_low, i_high in breakpoints:
        if c <= c_high:
            return round(((i_high - i_low) / (c_high - c_low)) * (c - c_low) + i_low)
    return 500


def _diurnal_emission_factor(hour: int) -> float:
    """Model bimodal urban traffic + winter evening residential heating emissions."""
    morning_rush = math.exp(-((hour - 8.5) ** 2) / 5.0) * 0.42
    evening_rush_heating = math.exp(-((hour - 20.0) ** 2) / 9.0) * 0.65
    afternoon_dip = -math.exp(-((hour - 14.5) ** 2) / 6.0) * 0.25
    return max(0.25, 0.72 + morning_rush + evening_rush_heating + afternoon_dip)


@dataclass
class ModelMetrics:
    """Hold-out evaluation metrics and feature importances of the trained forecaster."""

    algorithm: str
    r2_score: float
    mae_ugm3: float
    rmse_ugm3: float
    training_samples: int
    feature_importances: list[FeatureImportance]


class WinterSmogMLModel:
    """Trained scikit-learn model for urban winter smog dispersion & forecasting."""

    def __init__(self, seed: int = 42) -> None:
        self.scaler = StandardScaler()
        self.model = GradientBoostingRegressor(
            n_estimators=160,
            learning_rate=0.06,
            max_depth=4,
            min_samples_leaf=8,
            random_state=seed,
        )
        self.metrics = self._train_model(seed)

    def _generate_atmospheric_dataset(self, n_samples: int, seed: int) -> tuple[npt.NDArray[np.float64], npt.NDArray[np.float64]]:
        rng = np.random.default_rng(seed)
        baseline_pm25 = rng.uniform(12.0, 260.0, size=n_samples)
        inversion_index = rng.uniform(0.0, 1.0, size=n_samples)
        wind_speed = rng.uniform(1.5, 28.0, size=n_samples)
        humidity = rng.uniform(25.0, 95.0, size=n_samples)
        hours = rng.integers(0, 24, size=n_samples)

        diurnal = np.array([_diurnal_emission_factor(int(h)) for h in hours])
        hour_sin = np.sin(2.0 * np.pi * hours / 24.0)
        hour_cos = np.cos(2.0 * np.pi * hours / 24.0)

        X = np.column_stack(
            [
                baseline_pm25,
                inversion_index,
                wind_speed,
                humidity,
                diurnal,
                hour_sin,
                hour_cos,
            ]
        )

        # Physical dispersion + hygroscopic growth + nocturnal inversion trapping
        dispersion = 1.0 / (0.45 + 0.085 * wind_speed)
        inversion_trap = 1.0 + 0.58 * inversion_index * np.where((hours >= 19) | (hours <= 8), 1.25, 0.55)
        hygroscopic = 1.0 + 0.22 * np.maximum(0.0, (humidity - 55.0) / 40.0)
        noise = rng.normal(0.0, 6.5, size=n_samples)

        target_pm25 = np.clip(
            baseline_pm25 * (0.48 + 0.52 * diurnal) * dispersion * inversion_trap * hygroscopic + noise,
            4.0,
            480.0,
        )
        return X, target_pm25

    def _train_model(self, seed: int) -> ModelMetrics:
        X, y = self._generate_atmospheric_dataset(3200, seed)
        X_train, X_test, y_train, y_test = train_test_split(X, y, test_size=0.2, random_state=seed)
        X_train_scaled = self.scaler.fit_transform(X_train)
        X_test_scaled = self.scaler.transform(X_test)

        self.model.fit(X_train_scaled, y_train)
        preds = self.model.predict(X_test_scaled)

        r2 = float(r2_score(y_test, preds))
        mae = float(mean_absolute_error(y_test, preds))
        rmse = float(math.sqrt(mean_squared_error(y_test, preds)))

        importances: list[FeatureImportance] = [
            {
                "feature": name,
                "importance_pct": round(float(imp) * 100.0, 1),
            }
            for name, imp in sorted(
                zip(FEATURE_NAMES, self.model.feature_importances_, strict=True),
                key=lambda item: item[1],
                reverse=True,
            )
        ]

        return ModelMetrics(
            algorithm="GradientBoostingRegressor (160 trees, depth 4)",
            r2_score=round(r2, 4),
            mae_ugm3=round(mae, 2),
            rmse_ugm3=round(rmse, 2),
            training_samples=len(X_train),
            feature_importances=importances,
        )

    def predict_24h_trajectory(
        self,
        current_pm25: float,
        temperature_c: float,
        wind_speed_kmh: float,
        humidity_pct: float,
        start_hour: int | None = None,
        live_hourly_pm25: list[float] | None = None,
        now: datetime | None = None,
    ) -> Forecast:
        """
        Predict the next 24h PM2.5/AQI curve and identify the optimal clean-air ventilation window.

        `now` should be the *local* time at the monitored city so hour labels are meaningful
        to residents regardless of the server's timezone.
        """
        now = now or datetime.now()
        base_hour = now.hour if start_hour is None else start_hour

        # Winter thermal inversion risk increases with cold temperatures + calm wind + high humidity
        cold_factor = max(0.0, min(1.0, (18.0 - temperature_c) / 18.0))
        calm_factor = max(0.0, min(1.0, (14.0 - wind_speed_kmh) / 12.0))
        inversion_index = round(min(1.0, 0.52 * cold_factor + 0.48 * calm_factor), 2)

        rows: list[list[float]] = []
        hours_meta: list[tuple[int, int, str, float, float]] = []
        for offset in range(24):
            hr = (base_hour + offset) % 24
            ts = (now + timedelta(hours=offset)).replace(minute=0, second=0, microsecond=0)
            # Simulated diurnal wind & humidity variation
            wind_adj = max(1.5, wind_speed_kmh * (1.22 if 11 <= hr <= 16 else 0.82))
            hum_adj = min(96.0, max(25.0, humidity_pct + (8.0 if (hr <= 7 or hr >= 21) else -9.0)))
            diurnal = _diurnal_emission_factor(hr)
            rows.append(
                [
                    max(5.0, current_pm25),
                    inversion_index,
                    wind_adj,
                    hum_adj,
                    diurnal,
                    math.sin(2.0 * np.pi * hr / 24.0),
                    math.cos(2.0 * np.pi * hr / 24.0),
                ]
            )
            hours_meta.append((offset, hr, ts.strftime("%H:00"), round(wind_adj, 1), round(hum_adj, 0)))

        X_pred = self.scaler.transform(np.array(rows))
        ml_preds = self.model.predict(X_pred)

        # Anchor step 0 smoothly to observed current_pm25 and blend live forecast if available
        anchor_ratio = current_pm25 / max(1.0, float(ml_preds[0]))
        blend_anchor = max(0.65, min(1.45, anchor_ratio))

        trajectory: list[ForecastPoint] = []
        for idx, (offset, hr, label, wind_adj, hum_adj) in enumerate(hours_meta):
            decay_weight = math.exp(-offset / 10.0)
            adjusted_ml = float(ml_preds[idx]) * (1.0 + (blend_anchor - 1.0) * decay_weight)
            if live_hourly_pm25 and idx < len(live_hourly_pm25) and live_hourly_pm25[idx] is not None:
                pm25_val = 0.55 * float(live_hourly_pm25[idx]) + 0.45 * adjusted_ml
            else:
                pm25_val = adjusted_ml

            pm25_val = round(max(4.0, pm25_val), 1)
            aqi_val = pm25_to_us_aqi(pm25_val)
            trajectory.append(
                {
                    "offset_hour": offset,
                    "hour": hr,
                    "time_label": label,
                    "pm25": pm25_val,
                    "aqi": aqi_val,
                    "wind_kmh": wind_adj,
                    "humidity_pct": hum_adj,
                    "is_ventilation_safe": False,
                }
            )

        # Find best consecutive 3-hour window (preferring daytime 10:00-17:00 if close)
        best_start = 0
        best_score = float("inf")
        for i in range(0, len(trajectory) - 2):
            window = trajectory[i : i + 3]
            avg_pm = sum(p["pm25"] for p in window) / 3.0
            daytime_bonus = -6.0 if all(10 <= p["hour"] <= 17 for p in window) else 0.0
            score = avg_pm + daytime_bonus
            if score < best_score:
                best_score = score
                best_start = i

        for j in range(best_start, best_start + 3):
            trajectory[j]["is_ventilation_safe"] = True

        peak_point = max(trajectory, key=lambda p: p["aqi"])
        min_point = min(trajectory, key=lambda p: p["aqi"])
        safe_window_points = trajectory[best_start : best_start + 3]

        return {
            "inversion_risk_score": round(inversion_index * 100),
            "inversion_level": "High" if inversion_index >= 0.65 else "Moderate" if inversion_index >= 0.35 else "Low",
            "safe_ventilation_window": {
                "start_label": safe_window_points[0]["time_label"],
                "end_label": f"{(safe_window_points[-1]['hour'] + 1) % 24:02d}:00",
                "avg_pm25": round(sum(p["pm25"] for p in safe_window_points) / 3.0, 1),
                "avg_aqi": round(sum(p["aqi"] for p in safe_window_points) / 3.0),
            },
            "peak_smog": {
                "time_label": peak_point["time_label"],
                "aqi": peak_point["aqi"],
                "pm25": peak_point["pm25"],
            },
            "cleanest_hour": {
                "time_label": min_point["time_label"],
                "aqi": min_point["aqi"],
                "pm25": min_point["pm25"],
            },
            "trajectory": trajectory,
        }

    def simulate_indoor_mass_balance(
        self,
        outdoor_trajectory: list[ForecastPoint],
        cooking_fuel: str = "gas",
        purifier_mode: str = "none",
        window_habit: str = "always_open",
        mask_type: str = "none",
        home_type: str = "apartment",
        outdoor_hours_per_day: float = 2.0,
    ) -> IndoorSimulation:
        """
        Solve 24-hour indoor PM2.5 mass-balance ODE and compare baseline vs optimized scenario.

        Room volume V = 140 m^3 (typical family living zone).
        """
        room_volume_m3 = 180.0 if home_type == "house" else 135.0
        ach_map = {
            "always_open": 1.65,
            "sealed_peak": 0.45,
            "smart_window": 0.38,  # sealed during smog, aired during safe window
        }
        cadr_map = {
            "none": 0.0,
            "diy_box": 220.0,  # Corsi-Rosenthal MERV-13 box fan CADR ~220 m^3/h
            "hepa_13": 360.0,  # True HEPA purifier CADR ~360 m^3/h
        }
        cooking_source_ug_per_h = {
            "gas": 4800.0,  # High ultrafine/NO2/PM2.5 spike during 08:00 & 19:00 cooking
            "biomass": 9500.0,
            "electric_hood": 1400.0,
            "induction": 750.0,
        }
        mask_penetration = {
            "none": 1.0,
            "surgical": 0.62,
            "n95": 0.08,
        }

        def run_curve(c_fuel: str, p_mode: str, w_habit: str) -> list[float]:
            cadr = cadr_map.get(p_mode, 0.0)
            dep_rate = 0.25  # natural gravitational deposition /h
            penetration = 0.88 if w_habit == "always_open" else 0.72
            c_in = outdoor_trajectory[0]["pm25"] * (0.78 if w_habit == "always_open" else 0.55)
            series: list[float] = []
            for pt in outdoor_trajectory:
                hr = pt["hour"]
                c_out = pt["pm25"]
                is_safe = pt.get("is_ventilation_safe", False)
                # Smart-window households air out only during the ML-predicted clean window.
                ach = (1.4 if is_safe else 0.32) if w_habit == "smart_window" else ach_map.get(w_habit, 0.8)

                is_cooking = hr in (8, 13, 19, 20)
                source = cooking_source_ug_per_h.get(c_fuel, 4200.0) if is_cooking else 240.0

                # Steady-step semi-implicit Euler integration (dt = 1h)
                loss_rate = ach + dep_rate + (cadr / room_volume_m3)
                inflow = penetration * ach * c_out + (source / room_volume_m3)
                c_in = (c_in + inflow) / (1.0 + loss_rate)
                series.append(round(max(2.0, c_in), 1))
            return series

        # Baseline = gas cooking + no purifier + windows left open intermittently
        baseline_indoor = run_curve("gas", "none", "always_open")
        scenario_indoor = run_curve(cooking_fuel, purifier_mode, window_habit)

        # Minute ventilation ~ 0.65 m^3/h average across day (~15.6 m^3 inhaled/day)
        indoor_hours = max(0.0, 24.0 - outdoor_hours_per_day)
        m_pen = mask_penetration.get(mask_type, 1.0)
        avg_outdoor = sum(p["pm25"] for p in outdoor_trajectory) / len(outdoor_trajectory)

        baseline_inhaled_ug = (
            sum(baseline_indoor) / len(baseline_indoor) * indoor_hours * 0.60 + avg_outdoor * outdoor_hours_per_day * 0.85
        )
        scenario_inhaled_ug = (
            sum(scenario_indoor) / len(scenario_indoor) * indoor_hours * 0.60 + avg_outdoor * m_pen * outdoor_hours_per_day * 0.85
        )

        reduction_pct = max(
            0.0,
            round(((baseline_inhaled_ug - scenario_inhaled_ug) / max(1.0, baseline_inhaled_ug)) * 100.0, 1),
        )
        avg_base_in = round(sum(baseline_indoor) / len(baseline_indoor), 1)
        avg_scen_in = round(sum(scenario_indoor) / len(scenario_indoor), 1)

        # Berkeley Earth equivalence: ~22 µg/m³ daily average PM2.5 ≈ 1 cigarette/day
        base_cigs = round((baseline_inhaled_ug / 15.6) / 22.0, 2)
        scen_cigs = round((scenario_inhaled_ug / 15.6) / 22.0, 2)

        hourly_comparison: list[HourlyComparison] = [
            {
                "time_label": outdoor_trajectory[i]["time_label"],
                "outdoor_pm25": outdoor_trajectory[i]["pm25"],
                "baseline_indoor_pm25": baseline_indoor[i],
                "optimized_indoor_pm25": scenario_indoor[i],
                "is_ventilation_safe": outdoor_trajectory[i].get("is_ventilation_safe", False),
            }
            for i in range(len(outdoor_trajectory))
        ]

        return {
            "avg_outdoor_pm25": round(avg_outdoor, 1),
            "baseline_avg_indoor_pm25": avg_base_in,
            "scenario_avg_indoor_pm25": avg_scen_in,
            "baseline_daily_dose_ug": round(baseline_inhaled_ug, 1),
            "scenario_daily_dose_ug": round(scenario_inhaled_ug, 1),
            "lung_dose_reduction_pct": reduction_pct,
            "baseline_cigarette_equiv": base_cigs,
            "scenario_cigarette_equiv": scen_cigs,
            "hourly_comparison": hourly_comparison,
        }

    def get_explainability_summary(self) -> dict[str, Any]:
        """Model card for the UI: algorithm, hold-out metrics, feature importances, governing equations."""
        return {
            "model_name": "VayuNet Winter Smog Forecaster + IAQ Mass-Balance Solver",
            "algorithm": self.metrics.algorithm,
            "r2_score": self.metrics.r2_score,
            "mae_ugm3": self.metrics.mae_ugm3,
            "rmse_ugm3": self.metrics.rmse_ugm3,
            "training_samples": self.metrics.training_samples,
            "feature_importances": self.metrics.feature_importances,
            "equations": {
                "dispersion": "C_out(t) ~ Baseline * Diurnal(t) * [1 / (0.45 + 0.085*Wind)] * (1 + InversionTrap) * Hygroscopic(RH)",
                "indoor_ode": "dC_in/dt = p * ACH * C_out(t) + S_indoor / V - (ACH + k_dep + CADR / V) * C_in(t)",
            },
        }


# Singleton initialized once on startup
ml_engine = WinterSmogMLModel()
