import os
import platform
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import mlflow
from sqlalchemy import select
from sqlalchemy.orm import Session

from packages.domain.config import get_settings
from packages.domain.models import ModelVersion
from packages.forecasting.features import FEATURE_COLUMNS
from packages.forecasting.lgbm_model import LightGBMQuantileForecaster


def register_and_log_model(
    db: Session,
    organization_id: str,
    experiment_result: dict[str, Any],
    dataset_version: str = "demo_v1",
    random_seed: int = 42,
    auto_promote_if_valid: bool = True,
) -> ModelVersion:
    """Persists model artifact, logs parameters/metrics to MLflow, and records ModelVersion in DB.

    Validation gate: a newly trained model is only promoted to `is_active=True` if
    `experiment_result["passes_validation_gate"]` is True.
    """
    settings = get_settings()
    art_dir = settings.artifact_path / organization_id
    art_dir.mkdir(parents=True, exist_ok=True)

    version_tag = datetime.now(UTC).strftime("v%Y%m%d_%H%M%S")
    artifact_file = art_dir / f"lgbm_quantile_{version_tag}.joblib"
    forecaster: LightGBMQuantileForecaster = experiment_result["forecaster"]
    forecaster.save(str(artifact_file))

    mlflow_run_id: str | None = None
    try:
        tracking_uri = Path(settings.mlflow_tracking_uri).resolve().as_uri()
        mlflow.set_tracking_uri(tracking_uri)
        mlflow.set_experiment(f"stocky-{organization_id[:8]}")
        with mlflow.start_run(run_name=f"lgbm_{version_tag}") as run:
            mlflow.log_params(
                {
                    "algorithm": "lightgbm_quantile",
                    "random_seed": random_seed,
                    "dataset_version": dataset_version,
                    "n_estimators": forecaster.n_estimators,
                    "learning_rate": forecaster.learning_rate,
                    "num_leaves": forecaster.num_leaves,
                }
            )
            lgb_metrics = experiment_result["metrics"].get("lightgbm_quantile", {})
            for k, v in lgb_metrics.items():
                if isinstance(v, int | float):
                    mlflow.log_metric(k, float(v))
            mlflow.log_artifact(str(artifact_file))
            mlflow_run_id = run.info.run_id
    except Exception:
        mlflow_run_id = None

    should_promote = bool(auto_promote_if_valid and experiment_result.get("passes_validation_gate", False))
    if should_promote:
        prev_active = db.scalars(
            select(ModelVersion).where(
                ModelVersion.organization_id == organization_id,
                ModelVersion.is_active == True,  # noqa: E712
            )
        ).all()
        for prev in prev_active:
            prev.is_active = False

    mv = ModelVersion(
        organization_id=organization_id,
        model_name="stocky_lgbm_quantile",
        version=version_tag,
        algorithm="LightGBMQuantileRegressor",
        status="active" if should_promote else ("validated" if experiment_result.get("passes_validation_gate") else "rejected_validation"),
        is_active=should_promote,
        dataset_version=dataset_version,
        random_seed=random_seed,
        training_duration_sec=float(experiment_result.get("training_duration_sec", 0.0)),
        artifact_path=str(artifact_file),
        mlflow_run_id=mlflow_run_id,
        hyperparameters_json={
            "n_estimators": forecaster.n_estimators,
            "learning_rate": forecaster.learning_rate,
            "num_leaves": forecaster.num_leaves,
            "min_child_samples": forecaster.min_child_samples,
        },
        feature_definitions_json=list(FEATURE_COLUMNS),
        metrics_json=experiment_result["metrics"].get("lightgbm_quantile", {}),
        baseline_comparison_json={
            "models": experiment_result["metrics"],
            "validation_metrics": experiment_result.get("validation_metrics", {}),
            "promotion_gate_source": experiment_result.get("promotion_gate_source"),
            "ablation": experiment_result.get("ablation", {}),
            "segmented_metrics": experiment_result.get("segmented_metrics", {}),
            "mae_vs_seasonal_naive_pct": experiment_result.get("mae_vs_seasonal_naive_pct", 0.0),
            "passes_validation_gate": experiment_result.get("passes_validation_gate", False),
            "splits": experiment_result.get("splits", {}),
        },
        feature_importance_json=experiment_result.get("feature_importance", []),
        environment_json={
            "python": sys.version.split()[0],
            "platform": platform.platform(),
            "pid": os.getpid(),
        },
    )
    db.add(mv)
    db.commit()
    db.refresh(mv)
    return mv
