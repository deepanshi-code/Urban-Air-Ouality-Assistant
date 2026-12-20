"""
Evaluate the PM2.5 forecaster offline and save the result to backend/data/training/evaluation.json.

Run after changing the training data, features, blend or hyper-parameters:

    python -m scripts.evaluate_model

The server reuses this file at startup only when its fingerprint (data, algorithm, protocol, seed)
matches, so it never serves numbers from a different model; otherwise it re-evaluates on startup.
For the full baseline comparison run ``python -m scripts.benchmark_model``.
"""

from __future__ import annotations

from backend.ai.ml_model import EVALUATION_PATH, WinterSmogMLModel, load_hourly_dataset, save_evaluation


def main() -> None:
    """Run the hold-out evaluation on the committed data and write evaluation.json."""
    dataset = load_hourly_dataset()
    model = WinterSmogMLModel(evaluation_path=None)  # evaluation_path=None forces a fresh evaluation
    metrics = model.metrics
    save_evaluation(metrics, dataset, model.seed)
    print(
        f"Saved {EVALUATION_PATH}: MAE {metrics.mae_ugm3} vs persistence {metrics.baseline['mae_ugm3']} "
        f"(skill {metrics.skill_vs_persistence}), R² {metrics.r2_score}"
    )


if __name__ == "__main__":
    main()
