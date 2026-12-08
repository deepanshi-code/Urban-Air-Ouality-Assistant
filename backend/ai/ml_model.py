"""
Winter Smog & Indoor Air Quality Machine Learning Engine.

Provides:
1. A scikit-learn HistGradientBoostingRegressor that forecasts PM2.5 1-24 h ahead. It is
   trained on *real* hourly history for the preset cities (Open-Meteo: CAMS PM2.5 plus
   reanalysis weather, committed in ``backend/data/training``) and evaluated against a
   persistence baseline on a strictly later, held-out time period.
2. A discrete-time Indoor Air Quality (IAQ) mass-balance differential simulator
   evaluating building infiltration, cooking spikes, window schedules, and filtration.
3. Model explainability telemetry (hold-out metrics, baseline comparison, skill, per-horizon
   error, permutation feature importances, and data provenance).

Modelling assumptions (documented for the Model Lab):

* Target: PM2.5 at t+k (k = 1..24 h). The regressor learns ``log(PM2.5_{t+k} / PM2.5_t)`` so it
  is a learned correction to persistence that works across clean and polluted cities.
* Features at the origin t: the current PM2.5 reading and its change over the previous 3 h.
* Features at the target hour t+k: temperature, humidity, wind, a derived inversion index,
  the diurnal emission factor and hour-of-day sin/cos. Weather at t+k is treated as *known*
  because a weather forecast exists at inference time; in training we use the observed
  (reanalysis) value, so the evaluation assumes a perfect weather forecast and is optimistic
  about that part. At inference we only have the current reading, so future weather is
  extrapolated with simple diurnal adjustments (see ``predict_24h_trajectory``).
* Local hour uses each city's fixed UTC offset from ``cities.json`` (daylight saving is ignored).
"""

from __future__ import annotations

import csv
import gzip
import json
import logging
import math
from collections.abc import Sequence
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, cast

import numpy as np
import numpy.typing as npt
from sklearn.ensemble import HistGradientBoostingRegressor
from threadpoolctl import threadpool_limits  # type: ignore[import-untyped]

from backend.models import (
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

logger = logging.getLogger(__name__)

FloatArray = npt.NDArray[np.float64]

DATA_DIR = Path(__file__).resolve().parents[1] / "data"
TRAINING_DATA_PATH = DATA_DIR / "training" / "hourly.csv.gz"
# Hold-out evaluation computed offline by scripts/evaluate_model.py, reused at startup when its
# fingerprint (data, algorithm, seed) matches, so the server only fits the inference model.
EVALUATION_PATH = DATA_DIR / "training" / "evaluation.json"
MANIFEST_PATH = DATA_DIR / "training" / "manifest.json"
CITIES_PATH = DATA_DIR / "cities.json"

DATA_SOURCE_REAL = "open-meteo-historical"
DATA_SOURCE_SYNTHETIC = "synthetic"

HORIZONS = tuple(range(1, 25))
REPORTED_HORIZONS = (1, 6, 12, 24)
TEST_DAYS = 14
TRAIN_ORIGIN_STRIDE = 4  # every 4th origin hour keeps startup training to a few seconds
TREND_DROPOUT = 0.25  # share of training rows whose 3-h trend is hidden (it is unknown at inference)
PM_FLOOR = 1.0  # µg/m³ floor before taking logs
PERMUTATION_ROWS = 8_000
TRAINING_THREADS = 4  # capping OpenMP threads avoids oversubscription slowdowns on busy laptops

FEATURE_NAMES = [
    "Current PM2.5 (µg/m³)",
    "PM2.5 change over previous 3 h",
    "Temperature at target hour (°C)",
    "Relative humidity at target hour (%)",
    "Wind speed at target hour (km/h)",
    "Thermal inversion index",
    "Diurnal traffic & heating factor",
    "Hour sin component",
    "Hour cos component",
    "Forecast horizon (h)",
]
N_FEATURES = len(FEATURE_NAMES)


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


_DIURNAL_TABLE = np.array([_diurnal_emission_factor(h) for h in range(24)])


def inversion_index(temperature_c: FloatArray | float, wind_kmh: FloatArray | float) -> FloatArray:
    """Thermal-inversion proxy in [0, 1]: cold air and calm wind trap pollution near the ground."""
    cold = np.clip((18.0 - np.asarray(temperature_c, dtype=np.float64)) / 18.0, 0.0, 1.0)
    calm = np.clip((14.0 - np.asarray(wind_kmh, dtype=np.float64)) / 12.0, 0.0, 1.0)
    return np.asarray(np.minimum(1.0, 0.52 * cold + 0.48 * calm), dtype=np.float64)


def build_feature_matrix(
    pm25_t: FloatArray,
    trend_3h: FloatArray,
    temp_c: FloatArray,
    rh_pct: FloatArray,
    wind_kmh: FloatArray,
    local_hour: npt.NDArray[np.int64],
    horizon: FloatArray,
) -> FloatArray:
    """Assemble the model's feature matrix (columns in ``FEATURE_NAMES`` order)."""
    hours = np.mod(local_hour, 24)
    angle = 2.0 * np.pi * hours / 24.0
    return np.column_stack(
        [
            pm25_t,
            trend_3h,
            temp_c,
            rh_pct,
            wind_kmh,
            inversion_index(temp_c, wind_kmh),
            _DIURNAL_TABLE[hours],
            np.sin(angle),
            np.cos(angle),
            horizon,
        ]
    ).astype(np.float64)


# --------------------------------------------------------------------------- data


@dataclass
class CitySeries:
    """One city's hourly observations on a gap-aware grid (NaN where an hour is missing)."""

    name: str
    utc_offset_hours: float
    start_hour: int  # first grid hour, as hours since the Unix epoch (UTC)
    pm25: FloatArray
    temp_c: FloatArray
    rh_pct: FloatArray
    wind_kmh: FloatArray


@dataclass
class HourlyDataset:
    """Real hourly training data loaded from the committed CSV."""

    series: list[CitySeries]
    rows: int
    first_hour: int
    last_hour: int

    @property
    def cities(self) -> list[str]:
        """City names in file order."""
        return [s.name for s in self.series]


def _epoch_hour(timestamp: str) -> int:
    dt = datetime.fromisoformat(timestamp).replace(tzinfo=UTC)
    return int(dt.timestamp() // 3600)


def _hour_to_date(hour: int) -> str:
    return datetime.fromtimestamp(hour * 3600, tz=UTC).date().isoformat()


def series_from_rows(rows: Sequence[dict[str, str]], utc_offsets: dict[str, float]) -> HourlyDataset:
    """Build per-city hourly grids from CSV-like rows (``city,time_utc,pm25,temp_c,rh_pct,wind_kmh``)."""
    by_city: dict[str, list[tuple[int, float, float, float, float]]] = {}
    for row in rows:
        values = (float(row["pm25"]), float(row["temp_c"]), float(row["rh_pct"]), float(row["wind_kmh"]))
        if not all(math.isfinite(v) for v in values):
            continue
        by_city.setdefault(row["city"], []).append((_epoch_hour(row["time_utc"]), *values))
    if not by_city:
        raise ValueError("training data contains no usable rows")

    series: list[CitySeries] = []
    for name, records in by_city.items():
        records.sort()
        start = records[0][0]
        length = records[-1][0] - start + 1
        grid = np.full((4, length), np.nan)
        for hour, pm, temp, rh, wind in records:
            grid[:, hour - start] = (pm, temp, rh, wind)
        series.append(CitySeries(name, utc_offsets.get(name, 0.0), start, grid[0], grid[1], grid[2], grid[3]))
    return HourlyDataset(
        series=series,
        rows=sum(len(r) for r in by_city.values()),
        first_hour=min(s.start_hour for s in series),
        last_hour=max(s.start_hour + len(s.pm25) - 1 for s in series),
    )


def load_hourly_dataset(path: Path = TRAINING_DATA_PATH, cities_path: Path = CITIES_PATH) -> HourlyDataset:
    """Read the committed gzip CSV; raises ``OSError``/``ValueError``/``KeyError`` if it is unusable."""
    offsets = {c["name"]: float(c["utc_offset_hours"]) for c in json.loads(cities_path.read_text(encoding="utf-8"))}
    with gzip.open(path, mode="rt", encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    return series_from_rows(rows, offsets)


@dataclass
class SupervisedSamples:
    """(origin, horizon) samples: features X, target PM2.5 and bookkeeping columns."""

    X: FloatArray
    y: FloatArray  # PM2.5 at the target hour t+k
    pm25_t: FloatArray  # PM2.5 at the origin (the persistence forecast)
    origin_hour: npt.NDArray[np.int64]
    target_hour: npt.NDArray[np.int64]
    horizon: npt.NDArray[np.int64]

    def subset(self, mask: npt.NDArray[np.bool_]) -> SupervisedSamples:
        """Rows selected by a boolean mask."""
        return SupervisedSamples(
            self.X[mask], self.y[mask], self.pm25_t[mask], self.origin_hour[mask], self.target_hour[mask], self.horizon[mask]
        )

    def __len__(self) -> int:
        return len(self.y)


def build_supervised_samples(
    dataset: HourlyDataset,
    horizons: Sequence[int] = HORIZONS,
    origin_stride: int = 1,
) -> SupervisedSamples:
    """
    Turn hourly series into (origin t, horizon k) samples.

    Only the PM2.5 reading at t and its 3-h change (t-3 -> t) come from the observation history;
    weather/time features are taken at t+k (assumed known from a weather forecast). A sample
    is kept only if PM2.5 at t and every value at t+k exist; a missing t-3 gives a NaN trend.
    """
    parts: list[
        tuple[FloatArray, FloatArray, FloatArray, npt.NDArray[np.int64], npt.NDArray[np.int64], npt.NDArray[np.int64]]
    ] = []
    for s in dataset.series:
        n = len(s.pm25)
        for k in horizons:
            origins = np.arange(0, n - k, origin_stride, dtype=np.int64)
            targets = origins + k
            prev = origins - 3
            trend = np.full(len(origins), np.nan)
            has_prev = prev >= 0
            trend[has_prev] = s.pm25[origins[has_prev]] - s.pm25[prev[has_prev]]
            valid = (
                np.isfinite(s.pm25[origins])
                & np.isfinite(s.pm25[targets])
                & np.isfinite(s.temp_c[targets])
                & np.isfinite(s.rh_pct[targets])
                & np.isfinite(s.wind_kmh[targets])
            )
            o, t, tr = origins[valid], targets[valid], trend[valid]
            target_abs = t + s.start_hour
            local_hour = np.floor(np.mod(target_abs + s.utc_offset_hours, 24)).astype(np.int64)
            X = build_feature_matrix(
                s.pm25[o], tr, s.temp_c[t], s.rh_pct[t], s.wind_kmh[t], local_hour, np.full(len(o), float(k))
            )
            parts.append((X, s.pm25[t], s.pm25[o], o + s.start_hour, target_abs, np.full(len(o), k, dtype=np.int64)))
    if not parts:
        raise ValueError("no supervised samples could be built")
    return SupervisedSamples(
        X=np.vstack([p[0] for p in parts]),
        y=np.concatenate([p[1] for p in parts]),
        pm25_t=np.concatenate([p[2] for p in parts]),
        origin_hour=np.concatenate([p[3] for p in parts]),
        target_hour=np.concatenate([p[4] for p in parts]),
        horizon=np.concatenate([p[5] for p in parts]),
    )


def time_split_cutoff(last_hour: int, test_days: int = TEST_DAYS) -> int:
    """First hour (epoch hours, UTC) of the held-out test period: the last ``test_days`` days."""
    return last_hour - test_days * 24 + 1


def time_split(samples: SupervisedSamples, cutoff_hour: int) -> tuple[npt.NDArray[np.bool_], npt.NDArray[np.bool_]]:
    """
    Leakage-free split: test = origins inside the test period; train = samples whose *target*
    (and therefore origin) lies strictly before it, so no test-period value is ever learned.
    """
    test = samples.origin_hour >= cutoff_hour
    train = samples.target_hour < cutoff_hour
    return train, test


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

    diurnal = _DIURNAL_TABLE[hours]
    dispersion = 1.0 / (0.45 + 0.085 * wind)
    inversion_trap = 1.0 + 0.58 * inversion_index(temp, wind) * np.where((hours >= 19) | (hours <= 8), 1.25, 0.55)
    hygroscopic = 1.0 + 0.22 * np.maximum(0.0, (humidity - 55.0) / 40.0)
    noise = rng.normal(0.0, 6.5, size=n_samples)
    y = np.clip(pm25_t * (0.48 + 0.52 * diurnal) * dispersion * inversion_trap * hygroscopic + noise, 4.0, 480.0)
    idx = np.arange(n_samples, dtype=np.int64)
    return SupervisedSamples(X, y, pm25_t, idx, idx, horizon)


# --------------------------------------------------------------------------- model


@dataclass
class ModelMetrics:
    """Hold-out evaluation of the forecaster and of the persistence baseline."""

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
    extras: dict[str, float] = field(default_factory=dict)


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


ALGORITHM_LABEL = "HistGradientBoostingRegressor (150 iterations, 31 leaves) on log(PM2.5[t+k] / PM2.5[t])"


def evaluation_fingerprint(dataset: HourlyDataset, seed: int) -> dict[str, Any]:
    """Identity of an evaluation: which data, algorithm and seed produced it."""
    return {
        "rows": dataset.rows,
        "first_hour": dataset.first_hour,
        "last_hour": dataset.last_hour,
        "cities": dataset.cities,
        "algorithm": ALGORITHM_LABEL,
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
        return ModelMetrics(**cast(dict[str, Any], payload["metrics"]))
    except (OSError, ValueError, KeyError, TypeError) as exc:
        logger.info("No usable saved model evaluation (%s); evaluating at startup", type(exc).__name__)
        return None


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

    def _evaluate(
        self, model: HistGradientBoostingRegressor, test: SupervisedSamples
    ) -> tuple[ErrorMetrics, ErrorMetrics, list[HorizonError], FloatArray]:
        preds = self._predict_pm25(model, test.X)
        model_metrics = regression_metrics(test.y, preds)
        baseline = regression_metrics(test.y, test.pm25_t)
        by_horizon: list[HorizonError] = []
        for k in REPORTED_HORIZONS:
            mask = test.horizon == k
            if mask.any():
                by_horizon.append(
                    {
                        "horizon_h": k,
                        "model_mae_ugm3": round(float(np.mean(np.abs(test.y[mask] - preds[mask]))), 2),
                        "persistence_mae_ugm3": round(float(np.mean(np.abs(test.y[mask] - test.pm25_t[mask]))), 2),
                    }
                )
        return model_metrics, baseline, by_horizon, preds

    def _train_on_real(self, dataset: HourlyDataset, evaluation_path: Path | None) -> ModelMetrics:
        """Reuse a matching saved evaluation (or compute one), then fit the served model on all data."""
        metrics = load_evaluation(dataset, self.seed, evaluation_path) if evaluation_path is not None else None
        if metrics is None:
            metrics = self.evaluate_real(dataset)
        train_all = build_supervised_samples(dataset, origin_stride=TRAIN_ORIGIN_STRIDE)
        self.model.fit(self._with_trend_dropout(train_all.X), self._log_ratio(train_all))
        return metrics

    def evaluate_real(self, dataset: HourlyDataset) -> ModelMetrics:
        """Fit on the earlier period only and score once on the later hold-out period (no leakage)."""
        cutoff = time_split_cutoff(dataset.last_hour)
        train_all = build_supervised_samples(dataset, origin_stride=TRAIN_ORIGIN_STRIDE)
        test_all = build_supervised_samples(dataset, origin_stride=1)
        train_mask, _ = time_split(train_all, cutoff)
        _, test_mask = time_split(test_all, cutoff)
        train, test = train_all.subset(train_mask), test_all.subset(test_mask)

        # 1) Evaluation model: earlier period only, scored once on the later period.
        eval_model = _new_regressor(self.seed)
        eval_model.fit(self._with_trend_dropout(train.X), self._log_ratio(train))
        model_metrics, baseline, by_horizon, _ = self._evaluate(eval_model, test)
        importances = self._permutation_importances(eval_model, test)
        X_no_trend = test.X.copy()
        X_no_trend[:, 1] = np.nan
        mae_no_trend = round(float(np.mean(np.abs(test.y - self._predict_pm25(eval_model, X_no_trend)))), 2)

        start_date, end_date = _hour_to_date(dataset.first_hour), _hour_to_date(dataset.last_hour)
        test_start = _hour_to_date(cutoff)
        evaluation = (
            f"Time-based hold-out: trained on origins with targets before {test_start}, tested on every origin "
            f"from {test_start} to {end_date} (last {TEST_DAYS} days, all cities, horizons 1-24 h). No test-period "
            "value is used in training. Weather at the target hour is the observed reanalysis value (a stand-in for "
            "a perfect weather forecast), so scores are optimistic about weather; PM2.5 is CAMS model data, not "
            f"ground monitors. Without the 3-h PM2.5 trend (as at inference) test MAE is {mae_no_trend} µg/m³. "
            "The served model is refit on the full period."
        )
        return ModelMetrics(
            algorithm=ALGORITHM_LABEL,
            data_source=DATA_SOURCE_REAL,
            r2_score=model_metrics["r2_score"],
            mae_ugm3=model_metrics["mae_ugm3"],
            rmse_ugm3=model_metrics["rmse_ugm3"],
            training_samples=len(train),
            test_samples=len(test),
            feature_importances=importances,
            baseline=baseline,
            skill_vs_persistence=skill_score(model_metrics["mae_ugm3"], baseline["mae_ugm3"]),
            mae_by_horizon=by_horizon,
            evaluation=evaluation,
            training_data={
                "cities": dataset.cities,
                "date_range": {"start": start_date, "end": end_date},
                "hours": dataset.last_hour - dataset.first_hour + 1,
                "rows": dataset.rows,
            },
            extras={"mae_without_trend_ugm3": mae_no_trend},
        )

    def _train_on_synthetic(self, seed: int) -> ModelMetrics:
        samples = generate_synthetic_samples(4000, seed)
        rng = np.random.default_rng(seed)
        test_mask = rng.random(len(samples)) < 0.2
        train, test = samples.subset(~test_mask), samples.subset(test_mask)
        self.model.fit(train.X, self._log_ratio(train))
        model_metrics, baseline, by_horizon, _ = self._evaluate(self.model, test)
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
            mae_by_horizon=by_horizon,
            evaluation=(
                "Fallback mode: the real training file was unavailable, so the model was fit to samples generated "
                "from its own dispersion formula with a random 80/20 split. These scores only measure fit to that "
                "formula, not real-world accuracy."
            ),
            training_data={"cities": [], "date_range": None, "hours": 0, "rows": 0},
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
        ml_preds = np.concatenate([[pm_input], self._predict_pm25(self.model, X_pred)])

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
                    "PM2.5(t+k) = PM2.5(t) * exp( f_GBM[ PM2.5(t), ΔPM2.5(3h), T, RH, Wind, Inversion, Diurnal, "
                    "sin/cos hour at t+k, k ] );  Inversion = min(1, 0.52*clip((18-T)/18) + 0.48*clip((14-Wind)/12))"
                ),
                "indoor_ode": "dC_in/dt = p * ACH * C_out(t) + S_indoor / V - (ACH + k_dep + CADR / V) * C_in(t)",
            },
            "training_data": m.training_data,
            "evaluation": m.evaluation,
            "baseline": m.baseline,
            "skill_vs_persistence": m.skill_vs_persistence,
            "mae_by_horizon": m.mae_by_horizon,
        }


# Singleton initialized once on startup
ml_engine = WinterSmogMLModel()
