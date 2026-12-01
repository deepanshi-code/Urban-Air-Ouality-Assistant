"""Tests for the curated city loader (backend/data/cities.json)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from backend.services import cities

GOOD = {
    "name": "Testopolis",
    "utc_offset_hours": 5.5,
    "country": "Nowhere",
    "region": "Somewhere",
    "lat": 10.0,
    "lon": 20.0,
    "fallback_pm25": 50.0,
    "fallback_pm10": 80.0,
    "fallback_no2": 20.0,
    "fallback_o3": 30.0,
    "fallback_so2": 5.0,
    "fallback_co": 500,
    "fallback_temp_c": 10.0,
    "fallback_humidity": 70.0,
    "fallback_wind_kmh": 6.0,
    "winter_note": "Test note.",
}


def _write(tmp_path: Path, payload: object) -> Path:
    path = tmp_path / "cities.json"
    path.write_text(json.dumps(payload), encoding="utf-8")
    return path


def test_shipped_file_is_valid() -> None:
    loaded = cities.load_cities()
    assert len(loaded) == 8
    assert loaded[0]["name"] == "New Delhi"  # first entry is the app default
    assert cities.preset_names() == [c["name"] for c in loaded]
    assert all(set(c) == cities.REQUIRED_KEYS for c in loaded)


def test_valid_custom_file(tmp_path: Path) -> None:
    assert cities.load_cities(_write(tmp_path, [GOOD]))[0]["name"] == "Testopolis"


def test_extra_keys_are_dropped(tmp_path: Path) -> None:
    loaded = cities.load_cities(_write(tmp_path, [{**GOOD, "unexpected": 1}]))
    assert "unexpected" not in loaded[0]


@pytest.mark.parametrize(
    ("payload", "message"),
    [
        ([], "non-empty JSON list"),
        ({"name": "x"}, "non-empty JSON list"),
        (["not an object"], "must be a JSON object"),
        ([{k: v for k, v in GOOD.items() if k != "lat"}], "missing keys: lat"),
        ([{**GOOD, "name": ""}], "non-empty string"),
        ([{**GOOD, "fallback_pm25": "high"}], "must be a number"),
        ([{**GOOD, "fallback_pm25": True}], "must be a number"),
        ([{**GOOD, "lat": 123.0}], "out-of-range"),
        ([GOOD, {**GOOD, "name": "TESTOPOLIS"}], "unique"),
    ],
)
def test_invalid_files_are_rejected(tmp_path: Path, payload: object, message: str) -> None:
    with pytest.raises(cities.CityDataError, match=message):
        cities.load_cities(_write(tmp_path, payload))


def test_unreadable_file(tmp_path: Path) -> None:
    with pytest.raises(cities.CityDataError, match="Cannot read"):
        cities.load_cities(tmp_path / "missing.json")
    bad = tmp_path / "bad.json"
    bad.write_text("{not json", encoding="utf-8")
    with pytest.raises(cities.CityDataError, match="Cannot read"):
        cities.load_cities(bad)
