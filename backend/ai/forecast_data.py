"""
Training data and features for the PM2.5 forecaster.

Loads the committed Open-Meteo hourly history (``backend/data/training/hourly.csv.gz``), lays each
city out on a gap-aware hourly grid, and turns it into supervised (origin t, horizon k) samples.

Feature assumptions (documented in the Model Lab and ``docs/BENCHMARK.md``):

* From the observation history only the PM2.5 reading at t and its change over the previous 3 h
  are used, so no PM2.5 value after the origin ever reaches the features.
* Weather and time at the target hour t+k are treated as *known* because a weather forecast exists
  at inference time; in training the observed (reanalysis) value stands in for that forecast.
* Local hour uses each city's fixed UTC offset from ``cities.json`` (daylight saving is ignored).
"""

from __future__ import annotations

import csv
import gzip
import json
import math
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import numpy.typing as npt

FloatArray = npt.NDArray[np.float64]
IntArray = npt.NDArray[np.int64]

DATA_DIR = Path(__file__).resolve().parents[1] / "data"
TRAINING_DATA_PATH = DATA_DIR / "training" / "hourly.csv.gz"
MANIFEST_PATH = DATA_DIR / "training" / "manifest.json"
CITIES_PATH = DATA_DIR / "cities.json"

HORIZONS = tuple(range(1, 25))
TEST_DAYS = 14
VALIDATION_DAYS = 14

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


def _diurnal_emission_factor(hour: int) -> float:
    """Model bimodal urban traffic + winter evening residential heating emissions."""
    morning_rush = math.exp(-((hour - 8.5) ** 2) / 5.0) * 0.42
    evening_rush_heating = math.exp(-((hour - 20.0) ** 2) / 9.0) * 0.65
    afternoon_dip = -math.exp(-((hour - 14.5) ** 2) / 6.0) * 0.25
    return max(0.25, 0.72 + morning_rush + evening_rush_heating + afternoon_dip)


DIURNAL_TABLE = np.array([_diurnal_emission_factor(h) for h in range(24)])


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
    local_hour: IntArray,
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
            DIURNAL_TABLE[hours],
            np.sin(angle),
            np.cos(angle),
            horizon,
        ]
    ).astype(np.float64)


# --------------------------------------------------------------------------- hourly series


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

    def local_hours(self) -> IntArray:
        """Local hour of day (0-23) of every grid hour, using the city's fixed UTC offset."""
        absolute = np.arange(len(self.pm25), dtype=np.int64) + self.start_hour
        local: IntArray = np.floor(np.mod(absolute + self.utc_offset_hours, 24)).astype(np.int64)
        return local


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


def hour_to_date(hour: int) -> str:
    """ISO date (UTC) of an epoch hour."""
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


# --------------------------------------------------------------------------- supervised samples


@dataclass
class SupervisedSamples:
    """(origin, horizon) samples: features X, target PM2.5 and bookkeeping columns."""

    X: FloatArray
    y: FloatArray  # PM2.5 at the target hour t+k
    pm25_t: FloatArray  # PM2.5 at the origin (the persistence forecast)
    origin_hour: IntArray
    target_hour: IntArray
    horizon: IntArray
    city: IntArray  # index into HourlyDataset.series
    local_hour: IntArray  # local hour of day at the target hour
    lag24: FloatArray  # PM2.5 24 h before the target hour (known at the origin since k <= 24); NaN if missing

    def subset(self, mask: npt.NDArray[np.bool_]) -> SupervisedSamples:
        """Rows selected by a boolean mask."""
        return SupervisedSamples(
            self.X[mask],
            self.y[mask],
            self.pm25_t[mask],
            self.origin_hour[mask],
            self.target_hour[mask],
            self.horizon[mask],
            self.city[mask],
            self.local_hour[mask],
            self.lag24[mask],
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
    if any(k < 1 or k > 24 for k in horizons):
        raise ValueError("horizons must be between 1 and 24 h")
    columns: list[list[npt.NDArray[np.float64] | IntArray]] = [[] for _ in range(9)]
    for city_idx, s in enumerate(dataset.series):
        n = len(s.pm25)
        local_hours = s.local_hours()
        for k in horizons:
            origins = np.arange(0, n - k, origin_stride, dtype=np.int64)
            targets = origins + k
            prev = origins - 3
            trend = np.full(len(origins), np.nan)
            has_prev = prev >= 0
            trend[has_prev] = s.pm25[origins[has_prev]] - s.pm25[prev[has_prev]]
            lag_idx = targets - 24
            lag24 = np.full(len(origins), np.nan)
            has_lag = lag_idx >= 0
            lag24[has_lag] = s.pm25[lag_idx[has_lag]]
            valid = (
                np.isfinite(s.pm25[origins])
                & np.isfinite(s.pm25[targets])
                & np.isfinite(s.temp_c[targets])
                & np.isfinite(s.rh_pct[targets])
                & np.isfinite(s.wind_kmh[targets])
            )
            o, t = origins[valid], targets[valid]
            hour_t = local_hours[t]
            X = build_feature_matrix(
                s.pm25[o], trend[valid], s.temp_c[t], s.rh_pct[t], s.wind_kmh[t], hour_t, np.full(len(o), float(k))
            )
            for column, values in zip(
                columns,
                (
                    X,
                    s.pm25[t],
                    s.pm25[o],
                    o + s.start_hour,
                    t + s.start_hour,
                    np.full(len(o), k, dtype=np.int64),
                    np.full(len(o), city_idx, dtype=np.int64),
                    hour_t,
                    lag24[valid],
                ),
                strict=True,
            ):
                column.append(values)
    if not columns[0]:
        raise ValueError("no supervised samples could be built")
    X_all = np.vstack(columns[0]).astype(np.float64)
    rest = [np.concatenate(c) for c in columns[1:]]
    return SupervisedSamples(
        X=X_all,
        y=rest[0].astype(np.float64),
        pm25_t=rest[1].astype(np.float64),
        origin_hour=rest[2].astype(np.int64),
        target_hour=rest[3].astype(np.int64),
        horizon=rest[4].astype(np.int64),
        city=rest[5].astype(np.int64),
        local_hour=rest[6].astype(np.int64),
        lag24=rest[7].astype(np.float64),
    )


# --------------------------------------------------------------------------- time splits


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


@dataclass(frozen=True)
class SplitPlan:
    """Three consecutive periods: train < validation_start <= validation < test_start <= test."""

    validation_start: int
    test_start: int

    @classmethod
    def for_dataset(cls, dataset: HourlyDataset, test_days: int = TEST_DAYS, validation_days: int = VALIDATION_DAYS) -> SplitPlan:
        """Test = the last ``test_days`` days; validation = the ``validation_days`` days before it."""
        test_start = time_split_cutoff(dataset.last_hour, test_days)
        return cls(validation_start=test_start - validation_days * 24, test_start=test_start)

    def train_for_validation(self, samples: SupervisedSamples) -> npt.NDArray[np.bool_]:
        """Samples used to fit the model whose validation predictions pick the blend weights."""
        return samples.target_hour < self.validation_start

    def validation(self, samples: SupervisedSamples) -> npt.NDArray[np.bool_]:
        """Origins inside the validation window whose targets are also before the test period."""
        return (samples.origin_hour >= self.validation_start) & (samples.target_hour < self.test_start)

    def train_for_test(self, samples: SupervisedSamples) -> npt.NDArray[np.bool_]:
        """Train + validation period (every target strictly before the test period)."""
        return samples.target_hour < self.test_start

    def test(self, samples: SupervisedSamples) -> npt.NDArray[np.bool_]:
        """Origins inside the final test window (scored once, for reporting)."""
        return samples.origin_hour >= self.test_start


def hourly_climatology(dataset: HourlyDataset, before_hour: int) -> FloatArray:
    """
    Per-city mean PM2.5 by local hour of day, from hours strictly before ``before_hour``.

    Shape ``(n_cities, 24)``. An hour bin with no data falls back to that city's overall mean.
    """
    table = np.full((len(dataset.series), 24), np.nan)
    for idx, s in enumerate(dataset.series):
        absolute = np.arange(len(s.pm25), dtype=np.int64) + s.start_hour
        keep = (absolute < before_hour) & np.isfinite(s.pm25)
        if not keep.any():
            raise ValueError(f"no PM2.5 history for {s.name} before the cutoff")
        hours = s.local_hours()[keep]
        values = s.pm25[keep]
        sums = np.bincount(hours, weights=values, minlength=24)
        counts = np.bincount(hours, minlength=24)
        row = np.divide(sums, counts, out=np.full(24, np.nan), where=counts > 0)
        table[idx] = np.where(np.isfinite(row), row, float(values.mean()))
    return table
