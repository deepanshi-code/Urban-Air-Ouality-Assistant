"""
Benchmark the PM2.5 forecaster against simple baselines and write the results.

    python -m scripts.benchmark_model

Writes ``backend/data/training/benchmark.json`` (machine-readable, checked by tests/test_benchmark.py)
and ``docs/BENCHMARK.md`` (tables generated from the same numbers). The run is deterministic: fixed
seeds, capped BLAS/OpenMP threads, and no timestamps in the output, so re-running on the same data
and library versions reproduces both files.

Protocol (see docs/BENCHMARK.md): train on the earlier period, choose every tunable (the per-horizon
blend weights) on a 14-day validation window, then score once on the final 14-day test window.
"""

from __future__ import annotations

import hashlib
import json
import platform
import sys
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any

import numpy as np
import sklearn

from backend.ai.forecast_data import MANIFEST_PATH, TRAINING_DATA_PATH, hour_to_date
from backend.ai.forecast_eval import (
    AQI_CATEGORY_NAMES,
    BASELINES,
    BENCHMARK_HORIZONS,
    METHOD_LABELS,
    MODEL,
    MODEL_UNBLENDED,
    PERSISTENCE,
    best_baseline,
    skill_score,
)
from backend.ai.ml_model import TRAINING_THREADS, BenchmarkRun, WinterSmogMLModel, evaluation_fingerprint, load_hourly_dataset

ROOT = Path(__file__).resolve().parents[1]
BENCHMARK_JSON = ROOT / "backend" / "data" / "training" / "benchmark.json"
BENCHMARK_MD = ROOT / "docs" / "BENCHMARK.md"
METHOD_ORDER = (MODEL, MODEL_UNBLENDED, *BASELINES)


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _rel(path: Path) -> str:
    return path.relative_to(ROOT).as_posix()


def build_payload(run: BenchmarkRun, seed: int) -> dict[str, Any]:
    """Machine-readable benchmark (no timestamps, so identical inputs give identical bytes)."""
    dataset = load_hourly_dataset()
    overall = run.report["overall"]
    best = best_baseline(overall)
    plan = run.plan
    return {
        "generated_by": "python -m scripts.benchmark_model",
        "fingerprint": evaluation_fingerprint(dataset, seed),
        "data": {
            "file": _rel(TRAINING_DATA_PATH),
            "sha256": _sha256(TRAINING_DATA_PATH),
            "manifest": _rel(MANIFEST_PATH),
            "cities": dataset.cities,
            "rows": dataset.rows,
            "date_range": {"start": hour_to_date(dataset.first_hour), "end": hour_to_date(dataset.last_hour)},
        },
        "protocol": {
            "train": {"targets_before": hour_to_date(plan.validation_start)},
            "validation": {"start": hour_to_date(plan.validation_start), "end_before": hour_to_date(plan.test_start)},
            "test": {"start": hour_to_date(plan.test_start), "end": hour_to_date(dataset.last_hour)},
            "final_training_samples": run.training_samples,
            "validation_samples": run.validation_samples,
            "test_samples": run.test_samples,
            "seed": seed,
            "threads": TRAINING_THREADS,
            "environment": {
                "python": platform.python_version(),
                "numpy": np.__version__,
                "scikit_learn": sklearn.__version__,
            },
        },
        "methods": {key: METHOD_LABELS[key] for key in METHOD_ORDER},
        "aqi_categories": list(AQI_CATEGORY_NAMES),
        "blend_weights": run.blend_weights,
        "climatology_blend_weights_on_persistence": run.climatology_weights,
        "headline": {
            "model_mae_ugm3": overall[MODEL]["mae_ugm3"],
            "model_unblended_mae_ugm3": overall[MODEL_UNBLENDED]["mae_ugm3"],
            "persistence_mae_ugm3": overall[PERSISTENCE]["mae_ugm3"],
            "skill_vs_persistence": skill_score(overall[MODEL]["mae_ugm3"], overall[PERSISTENCE]["mae_ugm3"]),
            "best_baseline": best,
            "best_baseline_mae_ugm3": overall[best]["mae_ugm3"],
            "skill_vs_best_baseline": skill_score(overall[MODEL]["mae_ugm3"], overall[best]["mae_ugm3"]),
            "model_aqi_category_accuracy": overall[MODEL]["aqi_category_accuracy"],
            "persistence_aqi_category_accuracy": overall[PERSISTENCE]["aqi_category_accuracy"],
        },
        "report": run.report,
        "summary": run.metrics.benchmark,
    }


# --------------------------------------------------------------------------- markdown


def _table(header: Sequence[str], rows: Sequence[Sequence[Any]], numeric: bool = True) -> str:
    """Markdown table; the first column is left-aligned, the rest right-aligned when ``numeric``."""
    align = "---:" if numeric else "---"
    lines = ["| " + " | ".join(header) + " |", "|" + "|".join(["---"] + [align] * (len(header) - 1)) + "|"]
    lines += ["| " + " | ".join(str(cell) for cell in row) + " |" for row in rows]
    return "\n".join(lines)


def _pct(value: float) -> str:
    return f"{value * 100:.1f}%"


def _metric_table(groups: Sequence[Mapping[str, Any]], key: str, label: str, metric: str, fmt: Callable[[float], str]) -> str:
    header = [label, *(METHOD_LABELS[m] for m in METHOD_ORDER)]
    if metric == "mae_ugm3":
        header += ["Skill vs persistence", "Skill vs best baseline"]
    rows = []
    for group in groups:
        methods = group["methods"]
        row = [group[key], *(fmt(methods[m][metric]) for m in METHOD_ORDER)]
        if metric == "mae_ugm3":
            best = best_baseline(methods)
            model_mae = methods[MODEL]["mae_ugm3"]
            row += [
                _pct(skill_score(model_mae, methods[PERSISTENCE]["mae_ugm3"])),
                f"{_pct(skill_score(model_mae, methods[best]['mae_ugm3']))} ({METHOD_LABELS[best]})",
            ]
        rows.append(row)
    return _table(header, rows)


METRICS: tuple[tuple[str, str, Callable[[float], str]], ...] = (
    ("mae_ugm3", "MAE (µg/m³)", lambda v: f"{v:.2f}"),
    ("rmse_ugm3", "RMSE (µg/m³)", lambda v: f"{v:.2f}"),
    ("r2_score", "R²", lambda v: f"{v:.3f}"),
    ("bias_ugm3", "Bias, forecast − observed (µg/m³)", lambda v: f"{v:+.2f}"),
    ("aqi_category_accuracy", "Correct US-EPA AQI category", _pct),
)


def render_markdown(payload: Mapping[str, Any]) -> str:
    """Human-readable BENCHMARK.md generated from the benchmark payload."""
    report, headline, proto, data = payload["report"], payload["headline"], payload["protocol"], payload["data"]
    overall = report["overall"]
    weights = payload["blend_weights"]
    best_label = METHOD_LABELS[headline["best_baseline"]]

    overall_rows = [
        [
            METHOD_LABELS[m],
            f"{overall[m]['mae_ugm3']:.2f}",
            f"{overall[m]['rmse_ugm3']:.2f}",
            f"{overall[m]['r2_score']:.3f}",
            f"{overall[m]['bias_ugm3']:+.2f}",
            _pct(overall[m]["aqi_category_accuracy"]),
            _pct(skill_score(overall[m]["mae_ugm3"], overall[PERSISTENCE]["mae_ugm3"])),
        ]
        for m in METHOD_ORDER
    ]
    blend_rows = [
        [
            row["horizon_h"],
            f"{row['blend_weight']:.2f}",
            f"{row['unblended_mae_ugm3']:.2f}",
            f"{row['blended_mae_ugm3']:.2f}",
            f"{row['persistence_mae_ugm3']:.2f}",
            f"{row['blended_mae_ugm3'] - row['unblended_mae_ugm3']:+.2f}",
            "yes" if row["blended_mae_ugm3"] < row["persistence_mae_ugm3"] else "no",
        ]
        for row in report["blend_effect"]
    ]
    unchanged = [str(r["horizon_h"]) for r in report["blend_effect"] if r["blend_weight"] == 1.0]
    hurt = [str(r["horizon_h"]) for r in report["blend_effect"] if r["blended_mae_ugm3"] > r["unblended_mae_ugm3"]]
    city_losses = [
        f"{row['city']} (model {row['methods'][MODEL]['mae_ugm3']:.2f} vs {METHOD_LABELS[best_baseline(row['methods'])]} "
        f"{row['methods'][best_baseline(row['methods'])]['mae_ugm3']:.2f})"
        for row in report["by_city"]
        if row["methods"][MODEL]["mae_ugm3"] > row["methods"][best_baseline(row["methods"])]["mae_ugm3"]
    ]
    city_wins = [
        row["city"]
        for row in report["by_city"]
        if row["methods"][MODEL]["mae_ugm3"] <= row["methods"][best_baseline(row["methods"])]["mae_ugm3"]
    ]
    behind_persistence = [
        row["city"] for row in report["by_city"] if row["methods"][MODEL]["mae_ugm3"] > row["methods"][PERSISTENCE]["mae_ugm3"]
    ]
    not_beating = [str(r["horizon_h"]) for r in report["blend_effect"] if r["blended_mae_ugm3"] >= r["persistence_mae_ugm3"]]

    sections = [
        "# PM2.5 forecast benchmark",
        "",
        "<!-- Generated by `python -m scripts.benchmark_model` from backend/data/training/benchmark.json. "
        "Do not edit by hand; re-run the script. -->",
        "",
        "## Headline",
        "",
        f"On the final {proto['test_samples']:,} held-out forecasts (14 days × 8 cities × horizons 1-24 h), the served "
        f"forecaster's MAE is **{headline['model_mae_ugm3']:.2f} µg/m³** against **{headline['persistence_mae_ugm3']:.2f}** "
        f"for persistence (skill {_pct(headline['skill_vs_persistence'])}) and **{headline['best_baseline_mae_ugm3']:.2f}** "
        f"for the best baseline, {best_label} (skill {_pct(headline['skill_vs_best_baseline'])}). It puts "
        f"{_pct(headline['model_aqi_category_accuracy'])} of forecasts in the correct US-EPA AQI category, against "
        f"{_pct(headline['persistence_aqi_category_accuracy'])} for persistence. Before the persistence blend the model's "
        f"MAE was {headline['model_unblended_mae_ugm3']:.2f}.",
        "",
        "## Protocol",
        "",
        f"1. **Train**: every (origin, horizon) sample whose *target* hour is before {proto['train']['targets_before']}.",
        f"2. **Validation** ({proto['validation']['start']} to before {proto['validation']['end_before']}, "
        f"{proto['validation_samples']:,} samples; origins and targets both inside the window): a model fit on the train "
        "period predicts this window, and the only tunables are chosen here by least MAE on a grid "
        "0, 0.05, …, 1: the per-horizon weight on the model in the model/persistence blend, and the per-horizon weight on "
        "persistence in the persistence → climatology baseline.",
        f"3. **Test** ({proto['test']['start']} to {proto['test']['end']}, every origin hour, {proto['test_samples']:,} "
        f"samples): the model is refit on every target before the test window ({proto['final_training_samples']:,} samples), "
        "the validation weights are applied unchanged, and every method is scored once on the same samples. "
        "No test-period value is used in training, tuning or choosing anything.",
        "4. Hyper-parameters of the gradient-boosting model were fixed a priori (150 iterations, 31 leaves, learning rate 0.1) "
        "and were not tuned on either window.",
        f"5. Determinism: seed {proto['seed']}, {proto['threads']} BLAS/OpenMP threads, Python {proto['environment']['python']}, "
        f"NumPy {proto['environment']['numpy']}, scikit-learn {proto['environment']['scikit_learn']}. "
        "Re-running `python -m scripts.benchmark_model` reproduces `backend/data/training/benchmark.json`.",
        "",
        "Metrics: MAE, RMSE, R² (around the test-set mean), bias = mean(forecast − observed), skill = 1 − MAE / MAE of the "
        "reference, and the share of forecasts that fall in the same US-EPA AQI category (2024 PM2.5 breakpoints: "
        + ", ".join(AQI_CATEGORY_NAMES)
        + ") as the observed value, because the category is what people act on.",
        "",
        "## Data provenance",
        "",
        f"`{data['file']}` (sha256 `{data['sha256'][:16]}…`), {data['rows']:,} city-hours for "
        f"{', '.join(data['cities'])}, {data['date_range']['start']} to {data['date_range']['end']} (UTC). Sources, licence "
        f"and build script are recorded in [`{data['manifest']}`](../{data['manifest']}).",
        "",
        "## Methods",
        "",
        _table(
            ["Method", "Forecast of PM2.5 at t+k"],
            [
                [METHOD_LABELS[MODEL], "w_k × gradient boosting + (1 − w_k) × PM2.5(t); w_k from the validation window"],
                [METHOD_LABELS[MODEL_UNBLENDED], "PM2.5(t) × exp(f_GBM(features)), the raw model"],
                [METHOD_LABELS["persistence"], "PM2.5(t)"],
                [METHOD_LABELS["seasonal_naive"], "PM2.5(t + k − 24), the same hour the day before (known at t)"],
                [METHOD_LABELS["climatology"], "Mean PM2.5 of that city at that local hour of day over the training period"],
                [
                    METHOD_LABELS["persistence_climatology_blend"],
                    "a_k × persistence + (1 − a_k) × climatology; a_k from the validation window",
                ],
            ],
            numeric=False,
        ),
        "",
        "## Overall (test window)",
        "",
        _table(
            ["Method", "MAE (µg/m³)", "RMSE (µg/m³)", "R²", "Bias (µg/m³)", "Correct AQI category", "Skill vs persistence"],
            overall_rows,
        ),
        "",
        "## By forecast horizon",
        "",
    ]
    for metric, label, fmt in METRICS:
        sections += [f"### {label}", "", _metric_table(report["by_horizon"], "horizon_h", "Horizon (h)", metric, fmt), ""]
    sections += ["## By city", ""]
    for metric, label, fmt in METRICS:
        sections += [f"### {label}", "", _metric_table(report["by_city"], "city", "City", metric, fmt), ""]
    sections += [
        "## Short-horizon fix: blending with persistence",
        "",
        "The raw model over-reacts at short lead times: at 1 h its mean absolute predicted log change is about twice the "
        "observed one, because the trees share structure across horizons and diurnal/wind signals learned for long "
        "horizons leak into short ones. A per-horizon blend with persistence corrects this. Weights on the model "
        "(chosen on validation only): " + ", ".join(f"{k} h {weights[k - 1]:.2f}" for k in BENCHMARK_HORIZONS) + ".",
        "",
        _table(
            [
                "Horizon (h)",
                "Weight on model",
                "MAE before blend",
                "MAE after blend",
                "Persistence MAE",
                "Change from blend",
                "Beats persistence",
            ],
            blend_rows,
        ),
        "",
        (
            f"The blend made test MAE worse at horizon(s) {', '.join(hurt)} h."
            if hurt
            else "The blend did not make test MAE worse at any horizon."
        )
        + (f" At {', '.join(unchanged)} h the validation weight is 1, so nothing changes there." if unchanged else "")
        + (
            " The blended model beats persistence at every horizon."
            if not not_beating
            else f" The blended model does **not** beat persistence at horizon(s) {', '.join(not_beating)} h."
        ),
        "",
        "## Where the model loses",
        "",
        (
            "By city, the served model is beaten by its best baseline in "
            + "; ".join(city_losses)
            + f". It beats every baseline only in {', '.join(city_wins)}, so its overall advantage comes from those cities; "
            "elsewhere a simple baseline is as good or better."
            if city_losses
            else "The served model beats every baseline in every city."
        )
        + (f" It is behind plain persistence in {', '.join(behind_persistence)}." if behind_persistence else ""),
        "",
        "## Caveats",
        "",
        "- **PM2.5 is CAMS model output, not ground monitors.** Open-Meteo's air-quality archive is gridded atmospheric-"
        "composition model data; the benchmark measures how well we forecast that product, which can differ from what a "
        "local sensor reports.",
        "- **Observed weather stands in for a weather forecast.** Weather features at the target hour are reanalysis values, "
        "i.e. a perfect forecast; real forecast errors would make the model (but not the baselines) somewhat worse. At "
        "inference the app only passes current weather and extrapolates it, a further gap.",
        "- **90 autumn days, 8 cities.** The test window (late November) is much more polluted in New Delhi and Lahore than "
        "the training period, so the model and the climatology-based baselines under-forecast on average (negative bias). Results may not transfer to other "
        "seasons or cities, and 14 test days is a small sample of weather regimes.",
        "- **One test split.** Origins overlap across horizons and consecutive hours are correlated, so the effective sample "
        "size is far smaller than the sample count; differences of a few percent should not be over-read.",
        "- **The served model is refit on all 90 days**, so it is not the exact model scored here (it has seen more data).",
        "",
        "## Reproduce",
        "",
        "```bash",
        "python -m scripts.evaluate_model    # refreshes backend/data/training/evaluation.json (startup cache)",
        "python -m scripts.benchmark_model   # refreshes benchmark.json and this file",
        "pytest tests/test_benchmark.py      # regression guard",
        "```",
        "",
    ]
    return "\n".join(sections)


def main() -> None:
    """Run the benchmark, print a summary, and write benchmark.json + BENCHMARK.md."""
    model = WinterSmogMLModel()
    run = model.run_benchmark(load_hourly_dataset())
    payload = build_payload(run, model.seed)
    BENCHMARK_JSON.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    BENCHMARK_MD.parent.mkdir(parents=True, exist_ok=True)
    BENCHMARK_MD.write_text(render_markdown(payload), encoding="utf-8")

    headline = payload["headline"]
    out = sys.stdout
    out.write(f"Wrote {_rel(BENCHMARK_JSON)} and {_rel(BENCHMARK_MD)}\n")
    out.write(
        f"Model MAE {headline['model_mae_ugm3']} (before blend {headline['model_unblended_mae_ugm3']}) | persistence "
        f"{headline['persistence_mae_ugm3']} | best baseline {headline['best_baseline']} {headline['best_baseline_mae_ugm3']}\n"
    )
    for row in run.report["by_horizon"]:
        methods = row["methods"]
        out.write(
            f"  {row['horizon_h']:>2} h: model {methods[MODEL]['mae_ugm3']:6.2f}  persistence "
            f"{methods[PERSISTENCE]['mae_ugm3']:6.2f}  weight {run.blend_weights[row['horizon_h'] - 1]:.2f}\n"
        )


if __name__ == "__main__":
    main()
