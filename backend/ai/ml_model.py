"""
Winter Smog & Indoor Air Quality Machine Learning Engine.

Provides:
1. A scikit-learn HistGradientBoostingRegressor that forecasts PM2.5 1-24 h ahead. It is
   trained on *real* hourly history for the preset cities (Open-Meteo: CAMS PM2.5 plus
   reanalysis weather, committed in ``backend/data/training``) and evaluated against
   persistence, seasonal-naive and climatology baselines on a strictly later, held-out period.
2. A discrete-time Indoor Air Quality (IAQ) mass-balance differential simulator
   evaluating building infiltration, cooking spikes, window schedules, and filtration.
3. Model explainability telemetry (hold-out metrics, baseline comparison, skill, per-horizon
   error, permutation feature importances, and data provenance).

Modelling assumptions (documented for the Model Lab and ``docs/BENCHMARK.md``):

* Target: PM2.5 at t+k (k = 1..24 h). The regressor learns ``log(PM2.5_{t+k} / PM2.5_t)`` so it
  is a learned correction to persistence that works across clean and polluted cities.
* The served forecast blends that prediction with persistence per horizon:
  ``w_k * model + (1 - w_k) * PM2.5_t``. The weights are chosen by least MAE on a validation window
  *before* the test window, because the raw model over-reacts at short lead times.
* Features: see ``backend/ai/forecast_data.py``. Weather at t+k is treated as *known* (a weather
  forecast exists at inference time); in training the observed reanalysis value stands in, so the
  evaluation is optimistic about weather. At inference only the current reading is passed in, so
  future weather is extrapolated with simple diurnal adjustments (see ``predict_24h_trajectory``).
"""

from __future__ import annotations

import json
import logging
import math
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, cast

import numpy as np
from sklearn.ensemble import HistGradientBoostingRegressor
from threadpoolctl import threadpool_limits  # type: ignore[import-untyped]

from backend.ai.forecast_data import (
    CITIES_PATH,
    DATA_DIR,
    DIURNAL_TABLE,
    FEATURE_NAMES,
    HORIZONS,
    MANIFEST_PATH,
    N_FEATURES,
    TEST_DAYS,
    TRAINING_DATA_PATH,
    VALIDATION_DAYS,
    CitySeries,
    FloatArray,
    HourlyDataset,
    SplitPlan,
    SupervisedSamples,
    build_feature_matrix,
    build_supervised_samples,
    hour_to_date,
    hourly_climatology,
    inversion_index,
    load_hourly_dataset,
    series_from_rows,
    time_split,
    time_split_cutoff,
)
from backend.ai.forecast_eval import (
    BENCHMARK_HORIZONS,
    BLEND_GRID,
    MODEL,
    MODEL_UNBLENDED,
    PERSISTENCE,
    apply_blend,
    baseline_forecasts,
    benchmark_report,
    blend_effect,
    fit_blend_weights,
    regression_metrics,
    skill_score,
    summarise,
)
from backend.models import (
    BenchmarkSummary,
    ErrorMetrics,
    FeatureImportance,
    Forecast,
    ForecastPoint,
    HorizonError,
    HourlyComparison,
    IndoorSimulation,
    ModelExplainability,
    TrainingDataInfo,
)

__all__ = [
    "ALGORITHM_LABEL",
    "CITIES_PATH",
    "DATA_SOURCE_REAL",
    "DATA_SOURCE_SYNTHETIC",
    "EVALUATION_PATH",
    "FEATURE_NAMES",
    "MANIFEST_PATH",
    "REPORTED_HORIZONS",
    "TRAINING_DATA_PATH",
    "BenchmarkRun",
    "CitySeries",
    "HourlyDataset",
    "ModelMetrics",
    "SupervisedSamples",
    "WinterSmogMLModel",
    "build_supervised_samples",
    "evaluation_fingerprint",
    "generate_synthetic_samples",
    "load_evaluation",
    "load_hourly_dataset",
    "ml_engine",
    "pm25_to_us_aqi",
    "regression_metrics",
    "save_evaluation",
    "series_from_rows",
    "skill_score",
    "time_split",
    "time_split_cutoff",
]

logger = logging.getLogger(__name__)

# Hold-out evaluation computed offline by scripts/evaluate_model.py, reused at startup when its
# fingerprint (data, algorithm, protocol, seed) matches, so the server only fits the inference model.
EVALUATION_PATH = DATA_DIR / "training" / "evaluation.json"

DATA_SOURCE_REAL = "open-meteo-historical"
DATA_SOURCE_SYNTHETIC = "synthetic"

REPORTED_HORIZONS = BENCHMARK_HORIZONS
TRAIN_ORIGIN_STRIDE = 4  # every 4th origin hour keeps startup training to a few seconds
TREND_DROPOUT = 0.25  # share of training rows whose 3-h trend is hidden (it is unknown at inference)
PM_FLOOR = 1.0  # µg/m³ floor before taking logs
PERMUTATION_ROWS = 8_000
TRAINING_THREADS = 4  # capping OpenMP threads avoids oversubscription slowdowns on busy laptops
NO_BLEND = [1.0] * len(HORIZONS)  # weight 1 on the model at every horizon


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


def generate_synthetic_samples(n_samples: int, seed: int) -> SupervisedSamples:
    """
    Fallback-only dataset drawn from the hand-written dispersion formula.

    Used when the real data file is missing; metrics on it only measure fit to the formula.
    """
    rng = np.random.default_rng(seed)
    pm25_t = rng.uniform(12.0, 260.0, size=n_samples)
    temp = rng.uniform(-5.0, 30.0, size=n_samples)
    wind = rng.uniform(1.5, 28.0, size=n_samples)
    humidity = rng.uniform(25.0, 95.0, size=n_samples)
    hours = rng.integers(0, 24, size=n_samples).astype(np.int64)
    horizon = rng.integers(1, 25, size=n_samples).astype(np.int64)
    trend = pm25_t * rng.normal(0.0, 0.08, size=n_samples)  # uninformative in the formula; an all-NaN column cannot be binned
    X = build_feature_matrix(pm25_t, trend, temp, humidity, wind, hours, horizon.astype(np.float64))

    diurnal = DIURNAL_TABLE[hours]
    dispersion = 1.0 / (0.45 + 0.085 * wind)
    inversion_trap = 1.0 + 0.58 * inversion_index(temp, wind) * np.where((hours >= 19) | (hours <= 8), 1.25, 0.55)
    hygroscopic = 1.0 + 0.22 * np.maximum(0.0, (humidity - 55.0) / 40.0)
    noise = rng.normal(0.0, 6.5, size=n_samples)
    y = np.clip(pm25_t * (0.48 + 0.52 * diurnal) * dispersion * inversion_trap * hygroscopic + noise, 4.0, 480.0)
    idx = np.arange(n_samples, dtype=np.int64)
    return SupervisedSamples(X, y, pm25_t, idx, idx, horizon, np.zeros(n_samples, dtype=np.int64), hours, pm25_t.copy())


# --------------------------------------------------------------------------- model


@dataclass
class ModelMetrics:
    """Hold-out evaluation of the served (blended) forecaster and of the persistence baseline."""

    algorithm: str
    data_source: str
    r2_score: float
    mae_ugm3: float
    rmse_ugm3: float
    training_samples: int
    test_samples: int
    feature_importances: list[FeatureImportance]
    baseline: ErrorMetrics
    skill_vs_persistence: float
    mae_by_horizon: list[HorizonError]
    evaluation: str
    training_data: TrainingDataInfo
    blend_weights: list[float]  # weight on the model at horizon k is blend_weights[k - 1]
    benchmark: BenchmarkSummary | None
    extras: dict[str, float] = field(default_factory=dict)


@dataclass
class BenchmarkRun:
    """Everything one train/validation/test run produced (``scripts/benchmark_model.py`` writes it out)."""

    plan: SplitPlan
    report: dict[str, Any]  # overall / by_horizon / by_city scores of every method, blend_effect (1-24 h)
    blend_weights: list[float]
    climatology_weights: list[float]
    validation_samples: int
    training_samples: int
    test_samples: int
    metrics: ModelMetrics


def _new_regressor(seed: int) -> HistGradientBoostingRegressor:
    # Hyper-parameters fixed a priori (not tuned on the test period).
    return HistGradientBoostingRegressor(
        max_iter=150,
        learning_rate=0.1,
        max_leaf_nodes=31,
        min_samples_leaf=40,
        l2_regularization=1.0,
        early_stopping=False,
        random_state=seed,
    )


ALGORITHM_LABEL = (
    "HistGradientBoostingRegressor (150 iterations, 31 leaves) on log(PM2.5[t+k] / PM2.5[t]), "
    "blended with persistence per horizon"
)
PROTOCOL = {
    "test_days": TEST_DAYS,
    "validation_days": VALIDATION_DAYS,
    "train_origin_stride": TRAIN_ORIGIN_STRIDE,
    "blend_grid": [float(w) for w in BLEND_GRID],
}


def evaluation_fingerprint(dataset: HourlyDataset, seed: int) -> dict[str, Any]:
    """Identity of an evaluation: which data, algorithm, protocol and seed produced it."""
    return {
        "rows": dataset.rows,
        "first_hour": dataset.first_hour,
        "last_hour": dataset.last_hour,
        "cities": dataset.cities,
        "algorithm": ALGORITHM_LABEL,
        "protocol": PROTOCOL,
        "seed": seed,
    }


def save_evaluation(metrics: ModelMetrics, dataset: HourlyDataset, seed: int, path: Path = EVALUATION_PATH) -> None:
    """Persist a hold-out evaluation together with the fingerprint it is valid for."""
    payload = {"fingerprint": evaluation_fingerprint(dataset, seed), "metrics": asdict(metrics)}
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def load_evaluation(dataset: HourlyDataset, seed: int, path: Path = EVALUATION_PATH) -> ModelMetrics | None:
    """Saved evaluation if it exists, parses, and matches this exact data/algorithm/seed; otherwise None."""
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
        if payload.get("fingerprint") != evaluation_fingerprint(dataset, seed):
            logger.info("Saved model evaluation is stale; re-evaluating at startup")
            return None
        metrics = ModelMetrics(**cast(dict[str, Any], payload["metrics"]))
        if len(metrics.blend_weights) != len(HORIZONS):
            raise ValueError("blend weights do not cover every horizon")
        return metrics
    except (OSError, ValueError, KeyError, TypeError) as exc:
        logger.info("No usable saved model evaluation (%s); evaluating at startup", type(exc).__name__)
        return None


def _evaluation_text(plan: SplitPlan, dataset: HourlyDataset, mae_no_trend: float) -> str:
    validation_start, test_start = hour_to_date(plan.validation_start), hour_to_date(plan.test_start)
    end_date = hour_to_date(dataset.last_hour)
    return (
        f"Time-based hold-out: the model is fit on targets before {test_start} and scored once on every origin "
        f"from {test_start} to {end_date} (last {TEST_DAYS} days, all cities, horizons 1-24 h). The per-horizon blend "
        f"with persistence was chosen on a validation window ({validation_start} to {test_start}) using a model fit "
        "only on earlier data; no test-period value is used for training or tuning. Weather at the target hour is the "
        "observed reanalysis value (a stand-in for a perfect weather forecast), so scores are optimistic about "
        "weather; PM2.5 is CAMS model data, not ground monitors. Without the 3-h PM2.5 trend (as at inference) test "
        f"MAE is {mae_no_trend} µg/m³. The served model is refit on the full period."
    )


class WinterSmogMLModel:
    """Trained scikit-learn model for urban winter smog dispersion & forecasting."""

    def __init__(
        self,
        seed: int = 42,
        data_path: Path | None = TRAINING_DATA_PATH,
        evaluation_path: Path | None = EVALUATION_PATH,
    ) -> None:
        self.seed = seed
        self.model = _new_regressor(seed)
        dataset: HourlyDataset | None = None
        if data_path is not None:
            try:
                dataset = load_hourly_dataset(data_path)
            except (OSError, ValueError, KeyError, EOFError) as exc:
                logger.warning("Real training data unavailable (%s); falling back to synthetic data", exc)
        with threadpool_limits(limits=TRAINING_THREADS):
            if dataset is not None:
                self.metrics = self._train_on_real(dataset, evaluation_path)
            else:
                self.metrics = self._train_on_synthetic(seed)

    @property
    def blend_weights(self) -> list[float]:
        """Weight on the gradient-boosting prediction at horizon k (index k - 1); the rest is persistence."""
        return self.metrics.blend_weights

    # ---- training helpers -------------------------------------------------

    def _with_trend_dropout(self, X: FloatArray) -> FloatArray:
        """Hide the 3-h trend on a fixed share of rows so the model also learns the no-history case."""
        rng = np.random.default_rng(self.seed + 1)
        X = X.copy()
        X[rng.random(len(X)) < TREND_DROPOUT, 1] = np.nan
        return X

    @staticmethod
    def _log_ratio(samples: SupervisedSamples) -> FloatArray:
        return np.log(np.maximum(samples.y, PM_FLOOR) / np.maximum(samples.pm25_t, PM_FLOOR))

    def _fit(self, samples: SupervisedSamples) -> HistGradientBoostingRegressor:
        model = _new_regressor(self.seed)
        model.fit(self._with_trend_dropout(samples.X), self._log_ratio(samples))
        return model

    def _predict_pm25(self, model: HistGradientBoostingRegressor, X: FloatArray) -> FloatArray:
        log_ratio = np.asarray(model.predict(X), dtype=np.float64)
        return np.maximum(X[:, 0], PM_FLOOR) * np.exp(log_ratio)

    def _permutation_importances(
        self, model: HistGradientBoostingRegressor, test: SupervisedSamples, repeats: int = 2
    ) -> list[FeatureImportance]:
        """Mean increase in test MAE (µg/m³ space) when each feature column is shuffled, as % shares."""
        rng = np.random.default_rng(self.seed + 2)
        if len(test) > PERMUTATION_ROWS:  # a fixed random subsample keeps startup fast
            test = test.subset(rng.permutation(len(test)) < PERMUTATION_ROWS)
        base_mae = float(np.mean(np.abs(test.y - self._predict_pm25(model, test.X))))
        raw: list[float] = []
        for col in range(N_FEATURES):
            increases = []
            for _ in range(repeats):
                X_perm = test.X.copy()
                X_perm[:, col] = rng.permutation(X_perm[:, col])
                increases.append(float(np.mean(np.abs(test.y - self._predict_pm25(model, X_perm)))) - base_mae)
            raw.append(max(0.0, float(np.mean(increases))))
        total = sum(raw)
        shares = [r / total for r in raw] if total > 0 else [1.0 / N_FEATURES] * N_FEATURES
        return [
            {"feature": name, "importance_pct": round(share * 100.0, 1)}
            for name, share in sorted(zip(FEATURE_NAMES, shares, strict=True), key=lambda item: item[1], reverse=True)
        ]

    @staticmethod
    def _by_horizon(test: SupervisedSamples, preds: FloatArray) -> list[HorizonError]:
        rows: list[HorizonError] = []
        for k in REPORTED_HORIZONS:
            mask = test.horizon == k
            if mask.any():
                rows.append(
                    {
                        "horizon_h": k,
                        "model_mae_ugm3": round(float(np.mean(np.abs(test.y[mask] - preds[mask]))), 2),
                        "persistence_mae_ugm3": round(float(np.mean(np.abs(test.y[mask] - test.pm25_t[mask]))), 2),
                    }
                )
        return rows

    def _train_on_real(self, dataset: HourlyDataset, evaluation_path: Path | None) -> ModelMetrics:
        """Reuse a matching saved evaluation (or compute one), then fit the served model on all data."""
        metrics = load_evaluation(dataset, self.seed, evaluation_path) if evaluation_path is not None else None
        if metrics is None:
            metrics = self.run_benchmark(dataset).metrics
        self.model = self._fit(build_supervised_samples(dataset, origin_stride=TRAIN_ORIGIN_STRIDE))
        return metrics

    def evaluate_real(self, dataset: HourlyDataset) -> ModelMetrics:
        """Hold-out evaluation of the served (blended) forecaster; see ``run_benchmark``."""
        return self.run_benchmark(dataset).metrics

    def run_benchmark(self, dataset: HourlyDataset) -> BenchmarkRun:
        """
        Strict train / validation / test protocol (no test data in any decision).

        1. Fit on targets before the validation window; on validation origins pick the per-horizon blend
           weights (model vs persistence, and persistence vs climatology for the blend baseline).
        2. Refit on every target before the test window; score the blended model and all baselines once
           on the test window.
        """
        with threadpool_limits(limits=TRAINING_THREADS):
            return self._run_benchmark(dataset)

    def _run_benchmark(self, dataset: HourlyDataset) -> BenchmarkRun:
        plan = SplitPlan.for_dataset(dataset)
        train_all = build_supervised_samples(dataset, origin_stride=TRAIN_ORIGIN_STRIDE)
        eval_all = build_supervised_samples(dataset, origin_stride=1)

        # 1) Validation: choose blend weights with a model that never saw the validation or test period.
        validation = eval_all.subset(plan.validation(eval_all))
        val_model = self._fit(train_all.subset(plan.train_for_validation(train_all)))
        val_raw = self._predict_pm25(val_model, validation.X)
        blend_weights = fit_blend_weights(validation.y, val_raw, validation.pm25_t, validation.horizon)
        val_climatology = hourly_climatology(dataset, plan.validation_start)
        clim_val = val_climatology[validation.city, validation.local_hour]
        climatology_weights = fit_blend_weights(validation.y, validation.pm25_t, clim_val, validation.horizon)

        # 2) Test: refit on train + validation, score everything once on the test window.
        train = train_all.subset(plan.train_for_test(train_all))
        test = eval_all.subset(plan.test(eval_all))
        test_model = self._fit(train)
        raw = self._predict_pm25(test_model, test.X)
        blended = apply_blend(raw, test.pm25_t, test.horizon, blend_weights)
        forecasts = {
            MODEL: blended,
            MODEL_UNBLENDED: raw,
            **baseline_forecasts(test, hourly_climatology(dataset, plan.test_start), climatology_weights),
        }
        report = benchmark_report(test, forecasts, dataset.cities)
        report["blend_effect"] = blend_effect(test, raw, blended, blend_weights)

        X_no_trend = test.X.copy()
        X_no_trend[:, 1] = np.nan
        no_trend = apply_blend(self._predict_pm25(test_model, X_no_trend), test.pm25_t, test.horizon, blend_weights)
        mae_no_trend = round(float(np.mean(np.abs(test.y - no_trend))), 2)

        model_metrics = regression_metrics(test.y, blended)
        baseline = regression_metrics(test.y, test.pm25_t)
        summary = summarise(report, blend_weights, _evaluation_text(plan, dataset, mae_no_trend))
        metrics = ModelMetrics(
            algorithm=ALGORITHM_LABEL,
            data_source=DATA_SOURCE_REAL,
            r2_score=model_metrics["r2_score"],
            mae_ugm3=model_metrics["mae_ugm3"],
            rmse_ugm3=model_metrics["rmse_ugm3"],
            training_samples=len(train),
            test_samples=len(test),
            feature_importances=self._permutation_importances(test_model, test),
            baseline=baseline,
            skill_vs_persistence=skill_score(model_metrics["mae_ugm3"], baseline["mae_ugm3"]),
            mae_by_horizon=self._by_horizon(test, blended),
            evaluation=summary["protocol"],
            training_data={
                "cities": dataset.cities,
                "date_range": {"start": hour_to_date(dataset.first_hour), "end": hour_to_date(dataset.last_hour)},
                "hours": dataset.last_hour - dataset.first_hour + 1,
                "rows": dataset.rows,
            },
            blend_weights=blend_weights,
            benchmark=summary,
            extras={
                "mae_without_trend_ugm3": mae_no_trend,
                "mae_unblended_ugm3": report["overall"][MODEL_UNBLENDED]["mae_ugm3"],
                "persistence_mae_ugm3": report["overall"][PERSISTENCE]["mae_ugm3"],
            },
        )
        return BenchmarkRun(
            plan=plan,
            report=report,
            blend_weights=blend_weights,
            climatology_weights=climatology_weights,
            validation_samples=len(validation),
            training_samples=len(train),
            test_samples=len(test),
            metrics=metrics,
        )

    def _train_on_synthetic(self, seed: int) -> ModelMetrics:
        samples = generate_synthetic_samples(4000, seed)
        rng = np.random.default_rng(seed)
        test_mask = rng.random(len(samples)) < 0.2
        train, test = samples.subset(~test_mask), samples.subset(test_mask)
        self.model.fit(train.X, self._log_ratio(train))
        preds = self._predict_pm25(self.model, test.X)
        model_metrics = regression_metrics(test.y, preds)
        baseline = regression_metrics(test.y, test.pm25_t)
        return ModelMetrics(
            algorithm=ALGORITHM_LABEL,
            data_source=DATA_SOURCE_SYNTHETIC,
            r2_score=model_metrics["r2_score"],
            mae_ugm3=model_metrics["mae_ugm3"],
            rmse_ugm3=model_metrics["rmse_ugm3"],
            training_samples=len(train),
            test_samples=len(test),
            feature_importances=self._permutation_importances(self.model, test),
            baseline=baseline,
            skill_vs_persistence=skill_score(model_metrics["mae_ugm3"], baseline["mae_ugm3"]),
            mae_by_horizon=self._by_horizon(test, preds),
            evaluation=(
                "Fallback mode: the real training file was unavailable, so the model was fit to samples generated "
                "from its own dispersion formula with a random 80/20 split. These scores only measure fit to that "
                "formula, not real-world accuracy. No persistence blend is applied."
            ),
            training_data={"cities": [], "date_range": None, "hours": 0, "rows": 0},
            blend_weights=list(NO_BLEND),
            benchmark=None,
        )

    # ---- inference --------------------------------------------------------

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
        to residents regardless of the server's timezone. Offset 0 is the current observation;
        offsets 1..23 are model forecasts at horizons 1..23 h. Only current weather is passed
        in, so future wind/humidity are extrapolated with simple diurnal adjustments and
        temperature is held constant (a known gap versus training, where weather at t+k was
        observed).
        """
        now = now or datetime.now()
        base_hour = now.hour if start_hour is None else start_hour

        # Winter thermal inversion risk increases with cold temperatures + calm wind
        inv_index = round(float(inversion_index(temperature_c, wind_speed_kmh)), 2)

        hours_meta: list[tuple[int, int, str, float, float]] = []
        for offset in range(24):
            hr = (base_hour + offset) % 24
            ts = (now + timedelta(hours=offset)).replace(minute=0, second=0, microsecond=0)
            # Simulated diurnal wind & humidity variation
            wind_adj = max(1.5, wind_speed_kmh * (1.22 if 11 <= hr <= 16 else 0.82))
            hum_adj = min(96.0, max(25.0, humidity_pct + (8.0 if (hr <= 7 or hr >= 21) else -9.0)))
            hours_meta.append((offset, hr, ts.strftime("%H:00"), round(wind_adj, 1), round(hum_adj, 0)))

        future = hours_meta[1:]
        n_future = len(future)
        pm_input = max(PM_FLOOR, current_pm25)
        X_pred = build_feature_matrix(
            np.full(n_future, pm_input),
            np.full(n_future, np.nan),  # no observation history is passed in
            np.full(n_future, float(temperature_c)),
            np.array([m[4] for m in future], dtype=np.float64),
            np.array([m[3] for m in future], dtype=np.float64),
            np.array([m[1] for m in future], dtype=np.int64),
            np.array([float(m[0]) for m in future]),
        )
        # Same per-horizon persistence blend as in the hold-out evaluation (weights from the validation window).
        horizons = np.array([m[0] for m in future], dtype=np.int64)
        blended = apply_blend(self._predict_pm25(self.model, X_pred), np.full(n_future, pm_input), horizons, self.blend_weights)
        ml_preds = np.concatenate([[pm_input], blended])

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
            "inversion_risk_score": round(inv_index * 100),
            "inversion_level": "High" if inv_index >= 0.65 else "Moderate" if inv_index >= 0.35 else "Low",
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

    def get_explainability_summary(self) -> ModelExplainability:
        """Model card for the UI: algorithm, hold-out metrics vs persistence, importances, provenance."""
        m = self.metrics
        return {
            "model_name": "VayuNet Winter Smog Forecaster + IAQ Mass-Balance Solver",
            "algorithm": m.algorithm,
            "data_source": m.data_source,
            "r2_score": m.r2_score,
            "mae_ugm3": m.mae_ugm3,
            "rmse_ugm3": m.rmse_ugm3,
            "training_samples": m.training_samples,
            "test_samples": m.test_samples,
            "feature_importances": m.feature_importances,
            "equations": {
                "dispersion": (
                    "PM2.5(t+k) = w_k * PM2.5(t) * exp( f_GBM[ PM2.5(t), ΔPM2.5(3h), T, RH, Wind, Inversion, Diurnal, "
                    "sin/cos hour at t+k, k ] ) + (1 - w_k) * PM2.5(t);  "
                    "Inversion = min(1, 0.52*clip((18-T)/18) + 0.48*clip((14-Wind)/12))"
                ),
                "indoor_ode": "dC_in/dt = p * ACH * C_out(t) + S_indoor / V - (ACH + k_dep + CADR / V) * C_in(t)",
            },
            "training_data": m.training_data,
            "evaluation": m.evaluation,
            "baseline": m.baseline,
            "skill_vs_persistence": m.skill_vs_persistence,
            "mae_by_horizon": m.mae_by_horizon,
            "benchmark": m.benchmark,
        }


# Singleton initialized once on startup
ml_engine = WinterSmogMLModel()
