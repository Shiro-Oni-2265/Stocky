"""Optuna hyperparameter optimization for LightGBM Quantile Forecaster strictly on train/val splits."""

import time
from typing import Any

import numpy as np
import pandas as pd

from packages.forecasting.features import FEATURE_COLUMNS
from packages.forecasting.metrics import mae, pinball_loss


def tune_lightgbm_hyperparameters(
    train_df: pd.DataFrame,
    val_df: pd.DataFrame,
    feature_cols: list[str] = FEATURE_COLUMNS,
    n_trials: int = 8,
    timeout_sec: int = 25,
    random_seed: int = 42,
) -> dict[str, Any]:
    """Runs TPE Optuna search strictly against validation pinball + MAE (never touches test set)."""
    import lightgbm as lgb
    import optuna

    optuna.logging.set_verbosity(optuna.logging.WARNING)
    t0 = time.perf_counter()

    X_tr = train_df[feature_cols].astype(float).fillna(0.0)
    y_tr = np.maximum(0.0, train_df["y"].to_numpy(dtype=float))
    X_val = val_df[feature_cols].astype(float).fillna(0.0)
    y_val = np.maximum(0.0, val_df["y"].to_numpy(dtype=float))

    def objective(trial: optuna.Trial) -> float:
        params = {
            "learning_rate": trial.suggest_float("learning_rate", 0.02, 0.12, log=True),
            "num_leaves": trial.suggest_int("num_leaves", 15, 63),
            "min_child_samples": trial.suggest_int("min_child_samples", 8, 40),
            "n_estimators": trial.suggest_int("n_estimators", 120, 320, step=20),
            "subsample": trial.suggest_float("subsample", 0.75, 0.95),
            "colsample_bytree": trial.suggest_float("colsample_bytree", 0.75, 0.95),
        }

        val_preds = {}
        for label, alpha in (("p10", 0.10), ("p50", 0.50), ("p90", 0.90)):
            model = lgb.LGBMRegressor(
                objective="quantile",
                alpha=alpha,
                random_state=random_seed,
                n_jobs=2,
                verbose=-1,
                **params,
            )
            model.fit(
                X_tr,
                y_tr,
                eval_set=[(X_val, y_val)],
                callbacks=[lgb.early_stopping(stopping_rounds=20, verbose=False)],
            )
            val_preds[label] = np.maximum(0.0, model.predict(X_val))

        val_mae = mae(y_val, val_preds["p50"])
        mean_pinball = (
            pinball_loss(y_val, val_preds["p10"], 0.10)
            + pinball_loss(y_val, val_preds["p50"], 0.50)
            + pinball_loss(y_val, val_preds["p90"], 0.90)
        ) / 3.0
        return 0.6 * val_mae + 0.4 * mean_pinball

    sampler = optuna.samplers.TPESampler(seed=random_seed)
    study = optuna.create_study(direction="minimize", sampler=sampler)
    study.optimize(objective, n_trials=n_trials, timeout=timeout_sec)

    return {
        "best_params": dict(study.best_params),
        "best_val_objective": round(float(study.best_value), 4),
        "trials_completed": len(study.trials),
        "tuning_duration_sec": round(time.perf_counter() - t0, 3),
    }
