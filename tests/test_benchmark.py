"""
Regression guard for the committed benchmark (backend/data/training/benchmark.json, docs/BENCHMARK.md).

Regenerate with ``python -m scripts.benchmark_model`` after any intended model change; these tests fail
if the model, data or protocol drift silently, or if the published claims stop holding.
"""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

import pytest

from backend.ai import ml_model
from backend.ai.forecast_eval import BASELINES, MODEL, MODEL_UNBLENDED, PERSISTENCE, best_baseline, skill_score
from backend.ai.ml_model import BenchmarkRun
from scripts.benchmark_model import BENCHMARK_JSON, BENCHMARK_MD, METHOD_ORDER, build_payload, render_markdown

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def payload() -> dict[str, Any]:
    data: dict[str, Any] = json.loads(BENCHMARK_JSON.read_text(encoding="utf-8"))
    return data


@pytest.fixture(scope="module")
def fresh_run() -> BenchmarkRun:
    """One fresh train/validation/test run on the committed data (a few seconds)."""
    return ml_model.ml_engine.run_benchmark(ml_model.load_hourly_dataset())


def _horizon(payload: dict[str, Any], k: int) -> dict[str, dict[str, float]]:
    rows = [row["methods"] for row in payload["report"]["by_horizon"] if row["horizon_h"] == k]
    assert rows, f"no {k} h row"
    return rows[0]


def test_benchmark_matches_the_committed_data_and_algorithm(payload: dict[str, Any]) -> None:
    dataset = ml_model.load_hourly_dataset()
    assert payload["fingerprint"] == ml_model.evaluation_fingerprint(dataset, seed=42), "re-run scripts.benchmark_model"
    manifest = json.loads((ROOT / payload["data"]["manifest"]).read_text(encoding="utf-8"))
    assert payload["data"]["rows"] == manifest["rows"]
    assert payload["data"]["date_range"] == manifest["date_range"]


def test_benchmark_is_internally_consistent(payload: dict[str, Any]) -> None:
    report, proto = payload["report"], payload["protocol"]
    assert set(payload["methods"]) == set(METHOD_ORDER)
    assert proto["train"]["targets_before"] == proto["validation"]["start"]
    assert proto["validation"]["end_before"] == proto["test"]["start"]
    overall = report["overall"]
    for scores in overall.values():
        assert scores["samples"] == proto["test_samples"]
        assert 0 < scores["mae_ugm3"] <= scores["rmse_ugm3"]
        assert 0.0 <= scores["aqi_category_accuracy"] <= 1.0
        assert abs(scores["bias_ugm3"]) <= scores["mae_ugm3"]
    for group in ("by_horizon", "by_city"):
        for method in METHOD_ORDER:
            assert sum(row["methods"][method]["samples"] for row in report[group]) <= proto["test_samples"]
    assert sum(row["methods"][MODEL]["samples"] for row in report["by_city"]) == proto["test_samples"]
    assert [row["horizon_h"] for row in report["by_horizon"]] == [1, 3, 6, 12, 18, 24]
    assert [row["city"] for row in report["by_city"]] == payload["data"]["cities"]

    headline = payload["headline"]
    assert headline["model_mae_ugm3"] == overall[MODEL]["mae_ugm3"]
    assert headline["persistence_mae_ugm3"] == overall[PERSISTENCE]["mae_ugm3"]
    assert headline["best_baseline"] == best_baseline(overall)
    assert headline["skill_vs_persistence"] == skill_score(overall[MODEL]["mae_ugm3"], overall[PERSISTENCE]["mae_ugm3"])

    weights = payload["blend_weights"]
    assert len(weights) == 24 and all(0.0 <= w <= 1.0 for w in weights)
    assert [row["blend_weight"] for row in report["blend_effect"]] == weights
    for row in report["blend_effect"]:
        if row["blend_weight"] == 1.0:
            assert row["blended_mae_ugm3"] == row["unblended_mae_ugm3"]


def test_model_beats_persistence_overall_and_from_six_hours(payload: dict[str, Any]) -> None:
    overall = payload["report"]["overall"]
    assert overall[MODEL]["mae_ugm3"] < overall[PERSISTENCE]["mae_ugm3"]
    assert overall[MODEL]["aqi_category_accuracy"] > overall[PERSISTENCE]["aqi_category_accuracy"]
    for k in (6, 12, 18, 24):
        methods = _horizon(payload, k)
        assert methods[MODEL]["mae_ugm3"] < methods[PERSISTENCE]["mae_ugm3"], f"{k} h"
    for row in payload["report"]["blend_effect"]:
        if row["horizon_h"] >= 6:
            assert row["blended_mae_ugm3"] < row["persistence_mae_ugm3"], f"{row['horizon_h']} h"


def test_blended_model_is_no_worse_than_persistence_at_one_hour(payload: dict[str, Any]) -> None:
    methods = _horizon(payload, 1)
    assert methods[MODEL]["mae_ugm3"] <= methods[PERSISTENCE]["mae_ugm3"]
    assert methods[MODEL_UNBLENDED]["mae_ugm3"] > methods[PERSISTENCE]["mae_ugm3"]  # the problem the blend fixes


def test_model_beats_the_best_baseline_overall(payload: dict[str, Any]) -> None:
    overall = payload["report"]["overall"]
    best = min(overall[b]["mae_ugm3"] for b in BASELINES)
    assert overall[MODEL]["mae_ugm3"] < best
    assert overall[MODEL]["mae_ugm3"] <= overall[MODEL_UNBLENDED]["mae_ugm3"]


def test_fresh_run_reproduces_the_committed_benchmark(payload: dict[str, Any], fresh_run: BenchmarkRun) -> None:
    fresh = fresh_run.report["overall"]
    committed = payload["report"]["overall"]
    # Guards against silent model changes; 2% allows floating-point drift across platforms/BLAS builds.
    assert math.isclose(fresh[MODEL]["mae_ugm3"], committed[MODEL]["mae_ugm3"], rel_tol=0.02)
    assert math.isclose(fresh[MODEL_UNBLENDED]["mae_ugm3"], committed[MODEL_UNBLENDED]["mae_ugm3"], rel_tol=0.02)
    for baseline in BASELINES:  # baselines involve no model fitting, so they must match (almost) exactly
        assert math.isclose(fresh[baseline]["mae_ugm3"], committed[baseline]["mae_ugm3"], rel_tol=1e-3), baseline
    assert fresh_run.test_samples == payload["protocol"]["test_samples"]
    assert max(abs(a - b) for a, b in zip(fresh_run.blend_weights, payload["blend_weights"], strict=True)) <= 0.1


def test_startup_evaluation_and_model_card_agree_with_the_benchmark(payload: dict[str, Any], fresh_run: BenchmarkRun) -> None:
    dataset = ml_model.load_hourly_dataset()
    saved = ml_model.load_evaluation(dataset, seed=42)
    assert saved is not None, "evaluation.json is missing or stale: run `python -m scripts.evaluate_model`"
    assert saved.mae_ugm3 == payload["headline"]["model_mae_ugm3"]
    assert saved.blend_weights == payload["blend_weights"]
    assert math.isclose(saved.mae_ugm3, fresh_run.metrics.mae_ugm3, rel_tol=0.02)
    summary = ml_model.ml_engine.get_explainability_summary()
    assert summary["benchmark"] == payload["summary"]
    assert summary["mae_ugm3"] == payload["headline"]["model_mae_ugm3"]


def test_benchmark_markdown_is_generated_from_the_json(payload: dict[str, Any]) -> None:
    assert BENCHMARK_MD.read_text(encoding="utf-8") == render_markdown(payload), "re-run scripts.benchmark_model"


def test_payload_builder_matches_the_committed_file(payload: dict[str, Any], fresh_run: BenchmarkRun) -> None:
    rebuilt = build_payload(fresh_run, seed=42)
    assert rebuilt["fingerprint"] == payload["fingerprint"]
    assert rebuilt["data"] == payload["data"]
    assert rebuilt["methods"] == payload["methods"]
    assert "Where the model loses" in render_markdown(rebuilt)
