"""Download real hourly PM2.5 + weather history for the preset cities from Open-Meteo.

Produces the committed, reproducible training set used by ``backend/ai/ml_model.py``:

* ``backend/data/training/hourly.csv.gz`` with columns
  ``city, time_utc, pm25, temp_c, rh_pct, wind_kmh`` (one row per city-hour, rows with any
  missing value dropped), and
* ``backend/data/training/manifest.json`` with provenance.

Sources (both free, no API key):

* PM2.5: Open-Meteo Air Quality API (CAMS atmospheric-composition model data, *not* ground
  monitors) — https://air-quality-api.open-meteo.com/v1/air-quality
* Weather: Open-Meteo Historical Weather API (ERA5-based reanalysis) —
  https://archive-api.open-meteo.com/v1/archive

Usage::

    python scripts/build_training_data.py                       # 90 days ending 2026-11-30
    python scripts/build_training_data.py --end-date 2026-11-30 --days 90
"""

from __future__ import annotations

import argparse
import csv
import gzip
import io
import json
import math
import sys
import time
import urllib.parse
import urllib.request
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
CITIES_FILE = ROOT / "backend" / "data" / "cities.json"
OUT_DIR = ROOT / "backend" / "data" / "training"
AIR_QUALITY_URL = "https://air-quality-api.open-meteo.com/v1/air-quality"
ARCHIVE_URL = "https://archive-api.open-meteo.com/v1/archive"
USER_AGENT = "urban-air-quality-assistant-training-builder/1.0"
DEFAULT_END_DATE = "2026-11-30"
DEFAULT_DAYS = 90
PAUSE_S = 1.0
RETRIES = 4


def _get_json(base_url: str, params: dict[str, str | float]) -> dict[str, Any]:
    """GET ``base_url`` with query ``params`` and retries with exponential back-off."""
    url = f"{base_url}?{urllib.parse.urlencode(params)}"
    last_error: Exception | None = None
    for attempt in range(RETRIES):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})  # noqa: S310 - fixed https host
            with urllib.request.urlopen(req, timeout=60) as resp:  # noqa: S310
                payload: dict[str, Any] = json.loads(resp.read().decode("utf-8"))
            if payload.get("error"):
                raise RuntimeError(f"API error: {payload.get('reason')}")
            return payload
        except Exception as exc:  # retry network / HTTP / API errors alike
            last_error = exc
            wait = 2.0**attempt
            print(f"  attempt {attempt + 1} failed ({exc}); retrying in {wait:.0f}s", file=sys.stderr)
            time.sleep(wait)
    raise RuntimeError(f"Giving up on {base_url}: {last_error}")


def _finite(value: Any) -> float | None:
    if value is None:
        return None
    number = float(value)
    return number if math.isfinite(number) else None


def fetch_city(name: str, lat: float, lon: float, start: date, end: date) -> list[dict[str, Any]]:
    """Return joined hourly rows for one city (missing values dropped)."""
    common: dict[str, str | float] = {
        "latitude": lat,
        "longitude": lon,
        "start_date": start.isoformat(),
        "end_date": end.isoformat(),
        "timezone": "UTC",
    }
    aq = _get_json(AIR_QUALITY_URL, {**common, "hourly": "pm2_5"})
    time.sleep(PAUSE_S)
    wx = _get_json(
        ARCHIVE_URL,
        {**common, "hourly": "temperature_2m,relative_humidity_2m,wind_speed_10m", "wind_speed_unit": "kmh"},
    )
    time.sleep(PAUSE_S)

    pm_by_time = dict(zip(aq["hourly"]["time"], aq["hourly"]["pm2_5"], strict=True))
    wx_h = wx["hourly"]
    rows: list[dict[str, Any]] = []
    for t, temp, rh, wind in zip(
        wx_h["time"], wx_h["temperature_2m"], wx_h["relative_humidity_2m"], wx_h["wind_speed_10m"], strict=True
    ):
        values = (_finite(pm_by_time.get(t)), _finite(temp), _finite(rh), _finite(wind))
        if any(v is None for v in values):
            continue
        pm25, temp_c, rh_pct, wind_kmh = (float(v) for v in values if v is not None)
        rows.append(
            {
                "city": name,
                "time_utc": t,
                "pm25": round(pm25, 1),
                "temp_c": round(temp_c, 1),
                "rh_pct": round(rh_pct, 0),
                "wind_kmh": round(wind_kmh, 1),
            }
        )
    return rows


def main(argv: list[str] | None = None) -> int:
    """Download, validate, and write the training CSV + manifest."""
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--end-date", default=DEFAULT_END_DATE, help="last UTC day included (YYYY-MM-DD)")
    parser.add_argument("--days", type=int, default=DEFAULT_DAYS, help="number of days ending at --end-date")
    parser.add_argument("--out-dir", type=Path, default=OUT_DIR)
    args = parser.parse_args(argv)

    end = date.fromisoformat(args.end_date)
    start = end - timedelta(days=args.days - 1)
    cities = json.loads(CITIES_FILE.read_text(encoding="utf-8"))

    all_rows: list[dict[str, Any]] = []
    for city in cities:
        print(f"Fetching {city['name']} {start}..{end}")
        rows = fetch_city(city["name"], float(city["lat"]), float(city["lon"]), start, end)
        if not rows:
            raise RuntimeError(f"No usable rows for {city['name']}")
        pm = [r["pm25"] for r in rows]
        temps = [r["temp_c"] for r in rows]
        winds = [r["wind_kmh"] for r in rows]
        print(
            f"  {len(rows)} rows | PM2.5 {min(pm):.1f}-{max(pm):.1f} (mean {sum(pm) / len(pm):.1f}) | "
            f"T {min(temps):.1f}-{max(temps):.1f} C | wind {min(winds):.1f}-{max(winds):.1f} km/h"
        )
        all_rows.extend(rows)

    args.out_dir.mkdir(parents=True, exist_ok=True)
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=["city", "time_utc", "pm25", "temp_c", "rh_pct", "wind_kmh"], lineterminator="\n")
    writer.writeheader()
    writer.writerows(all_rows)
    csv_path = args.out_dir / "hourly.csv.gz"
    # mtime=0 keeps the gzip bytes reproducible for identical data.
    with open(csv_path, "wb") as raw, gzip.GzipFile(filename="hourly.csv", mode="wb", fileobj=raw, mtime=0) as gz:
        gz.write(buffer.getvalue().encode("utf-8"))

    manifest = {
        "description": "Hourly PM2.5 and surface weather used to train and evaluate the 24h PM2.5 forecaster.",
        "script": "scripts/build_training_data.py",
        "generated_at": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "sources": {
            "pm25": {
                "url": AIR_QUALITY_URL,
                "variables": ["pm2_5"],
                "note": "Open-Meteo Air Quality API: CAMS atmospheric-composition model output (gridded), not ground-station measurements.",
            },
            "weather": {
                "url": ARCHIVE_URL,
                "variables": ["temperature_2m", "relative_humidity_2m", "wind_speed_10m"],
                "note": "Open-Meteo Historical Weather API (reanalysis).",
            },
            "licence": "Open-Meteo data is offered under CC BY 4.0.",
        },
        "timezone": "UTC",
        "date_range": {"start": start.isoformat(), "end": end.isoformat()},
        "cities": [c["name"] for c in cities],
        "columns": ["city", "time_utc", "pm25", "temp_c", "rh_pct", "wind_kmh"],
        "rows": len(all_rows),
        "rows_dropped_policy": "rows with any missing value are dropped",
    }
    (args.out_dir / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(f"Wrote {len(all_rows)} rows to {csv_path} ({csv_path.stat().st_size / 1024:.0f} KiB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
