import time
from datetime import date, timedelta
from typing import Any

import numpy as np
import pandas as pd

from packages.forecasting.baselines import predict_baselines
from packages.forecasting.features import FEATURE_COLUMNS, build_training_frame
from packages.forecasting.lgbm_model import LightGBMQuantileForecaster, train_hist_gb_benchmark
from packages.forecasting.metrics import compute_all_metrics, compute_segmented_metrics


def _compute_naive_scales(sales_df: pd.DataFrame, cutoff_date: date) -> tuple[float, float]:
    """Computes in-sample 7-day seasonal naive MAE and MSE scales strictly <= cutoff_date."""
    sub = sales_df[sales_df["sales_date"] <= cutoff_date].sort_values(["store_id", "product_id", "sales_date"])
    diffs = []
    for _, g in sub.groupby(["store_id", "product_id"], sort=False):
        q = g["quantity"].to_numpy(dtype=float)
        if len(q) > 7:
            diffs.extend((q[7:] - q[:-7]).tolist())
    if not diffs:
        return 1.0, 1.0
    arr = np.array(diffs, dtype=float)
    return max(1e-3, float(np.mean(np.abs(arr)))), max(1e-3, float(np.mean(arr ** 2)))


def run_rolling_origin_experiment(
    sales_df: pd.DataFrame,
    products_meta: dict[str, dict],
    holiday_dates: set[date],
    promo_windows: list[tuple[date, date, str | None, str | None]],
    horizon_days: int = 28,
    random_seed: int = 42,
    run_ablation: bool = True,
    run_secondary_model: bool = True,
) -> dict[str, Any]:
    """Executes chronological train/val/test split + rolling-origin backtesting without data leakage.

    Split structure (strictly chronological):
    - Training targets end no later than the validation origin.
    - Validation: one origin, targets end no later than first test origin.
    - Test origin(s): final 2 rolling origins ending at `max_date - horizon_days`
    """
    t0 = time.perf_counter()
    df = sales_df.copy()
    df["sales_date"] = pd.to_datetime(df["sales_date"]).dt.date
    df["quantity"] = df["quantity"].astype(float)

    min_d = df["sales_date"].min()
    max_d = df["sales_date"].max()
    total_days = (max_d - min_d).days + 1
    # 28 observed days before first training origin, three full horizon
    # windows (train/validation/test), and 14 days between test origins.
    if horizon_days < 1 or total_days < 43 + 3 * horizon_days:
        raise ValueError(f"Insufficient history ({total_days} days) for horizon={horizon_days} backtesting.")

    # Test windows overlap when horizon > 14; forecast cases are not IID.
    test_origin_2 = max_d - timedelta(days=horizon_days)
    test_origin_1 = test_origin_2 - timedelta(days=14)
    val_origin = test_origin_1 - timedelta(days=horizon_days)

    train_start_origin = min_d + timedelta(days=28)
    train_origins: list[date] = []
    cur = train_start_origin
    while cur <= val_origin - timedelta(days=horizon_days):
        train_origins.append(cur)
        cur += timedelta(days=7)
    if not train_origins:
        raise ValueError("Insufficient history for disjoint training and validation targets.")

    train_frame = build_training_frame(
        df, products_meta, holiday_dates, promo_windows, train_origins, max_horizon=horizon_days
    )
    val_frame = build_training_frame(
        df, products_meta, holiday_dates, promo_windows, [val_origin], max_horizon=horizon_days
    )
    test_origins = [test_origin_1, test_origin_2]
    test_frame = build_training_frame(
        df, products_meta, holiday_dates, promo_windows, test_origins, max_horizon=horizon_days
    )
    if any(frame.empty for frame in (train_frame, val_frame, test_frame)):
        raise ValueError("Insufficient history: one or more evaluation frames are empty.")
    if train_frame["target_date"].max() > val_origin or val_frame["target_date"].max() > test_origin_1:
        raise ValueError("Chronological target boundaries overlap.")

    naive_scale, naive_mse_scale = _compute_naive_scales(df, val_origin)

    forecaster = LightGBMQuantileForecaster(random_seed=random_seed)
    fit_info = forecaster.fit(train_frame, val_frame)

    lgb_test_preds = forecaster.predict(test_frame, apply_fallbacks=True)
    lgb_eval_df = test_frame[["store_id", "product_id", "origin_date", "target_date", "y"]].merge(
        lgb_test_preds,
        on=["store_id", "product_id", "origin_date", "target_date"],
        how="inner",
    )

    # Attach metadata for segmented reporting
    lgb_eval_df["category_name"] = lgb_eval_df["product_id"].map(
        lambda pid: products_meta.get(pid, {}).get("category_name", "Unknown")
    )
    lgb_eval_df["store_code"] = lgb_eval_df["store_id"].map(
        lambda sid: products_meta.get(sid, {}).get("store_code", sid)
    )

    model_metrics: dict[str, dict[str, float]] = {
        "lightgbm_quantile": compute_all_metrics(
            lgb_eval_df, naive_scale=naive_scale, naive_mse_scale=naive_mse_scale
        )
    }

    # Evaluate baselines on identical test origins & rows
    sku_store_pairs = sorted({(r.store_id, r.product_id) for r in test_frame[["store_id", "product_id"]].itertuples()})
    baseline_dfs: dict[str, list[pd.DataFrame]] = {
        "last_value_naive": [],
        "seasonal_naive": [],
        "moving_average_14": [],
    }
    for orig in test_origins:
        b_preds = predict_baselines(df, sku_store_pairs, origin_date=orig, horizon_days=horizon_days)
        for b_name, b_df in b_preds.items():
            baseline_dfs[b_name].append(b_df)

    for b_name, parts in baseline_dfs.items():
        b_all = pd.concat(parts, ignore_index=True)
        merged_b = test_frame[["store_id", "product_id", "origin_date", "target_date", "y"]].merge(
            b_all,
            on=["store_id", "product_id", "origin_date", "target_date"],
            how="inner",
        )
        model_metrics[b_name] = compute_all_metrics(
            merged_b, naive_scale=naive_scale, naive_mse_scale=naive_mse_scale
        )

    if run_secondary_model and not train_frame.empty and not test_frame.empty:
        hgb_preds = train_hist_gb_benchmark(train_frame, test_frame, random_seed=random_seed)
        merged_h = test_frame[["store_id", "product_id", "origin_date", "target_date", "y"]].merge(
            hgb_preds,
            on=["store_id", "product_id", "origin_date", "target_date"],
            how="inner",
        )
        model_metrics["hist_gb_quantile"] = compute_all_metrics(
            merged_h, naive_scale=naive_scale, naive_mse_scale=naive_mse_scale
        )

    ablation_results: dict[str, dict[str, float]] = {}
    if run_ablation:
        lag_cols = [c for c in FEATURE_COLUMNS if not (c.startswith("lag_") or c.startswith("roll_") or c == "uncensored_roll_mean_28")]
        cal_cols = [c for c in FEATURE_COLUMNS if c not in ("is_weekend", "is_holiday", "on_promo", "dow_sin", "dow_cos")]
        for ab_name, cols in (("without_lag_rolling_features", lag_cols), ("without_calendar_promo_features", cal_cols)):
            ab_model = LightGBMQuantileForecaster(random_seed=random_seed, feature_cols=cols)
            ab_model.fit(train_frame, val_frame)
            ab_pred = ab_model.predict(test_frame, apply_fallbacks=True)
            ab_merged = test_frame[["store_id", "product_id", "origin_date", "target_date", "y"]].merge(
                ab_pred,
                on=["store_id", "product_id", "origin_date", "target_date"],
                how="inner",
            )
            ablation_results[ab_name] = compute_all_metrics(
                ab_merged, naive_scale=naive_scale, naive_mse_scale=naive_mse_scale
            )

    segmented = compute_segmented_metrics(lgb_eval_df, naive_scale=naive_scale, naive_mse_scale=naive_mse_scale)
    importance = forecaster.feature_importance(sample_X=test_frame)
    elapsed = round(time.perf_counter() - t0, 3)

    # Determine honest relative improvement vs seasonal naive
    sn_mae = model_metrics["seasonal_naive"]["mae"]
    lgb_mae = model_metrics["lightgbm_quantile"]["mae"]
    mae_improvement_pct = round(((sn_mae - lgb_mae) / sn_mae) * 100.0, 2) if sn_mae > 0 else 0.0

    # Promotion is determined on validation only. Test metrics remain held out.
    val_preds = forecaster.predict(val_frame, apply_fallbacks=True)
    join_keys = ["store_id", "product_id", "origin_date", "target_date"]
    val_truth = val_frame[[*join_keys, "y"]]
    validation_metrics = {
        "lightgbm_quantile": compute_all_metrics(
            val_truth.merge(val_preds, on=join_keys, validate="one_to_one"),
            naive_scale=naive_scale, naive_mse_scale=naive_mse_scale,
        )
    }
    val_pairs = sorted(set(zip(val_frame["store_id"], val_frame["product_id"], strict=True)))
    for name, predictions in predict_baselines(df, val_pairs, val_origin, horizon_days).items():
        validation_metrics[name] = compute_all_metrics(
            val_truth.merge(predictions, on=join_keys, validate="one_to_one"),
            naive_scale=naive_scale, naive_mse_scale=naive_mse_scale,
        )
    best_baseline_mae = min(
        validation_metrics["last_value_naive"]["mae"],
        validation_metrics["seasonal_naive"]["mae"],
        validation_metrics["moving_average_14"]["mae"],
    )
    passes_validation_gate = validation_metrics["lightgbm_quantile"]["mae"] <= best_baseline_mae * 1.05

    return {
        "forecaster": forecaster,
        "fit_info": fit_info,
        "metrics": model_metrics,
        "validation_metrics": validation_metrics,
        "promotion_gate_source": "validation",
        "segmented_metrics": segmented,
        "ablation": ablation_results,
        "feature_importance": importance,
        "mae_vs_seasonal_naive_pct": mae_improvement_pct,
        "passes_validation_gate": passes_validation_gate,
        "best_baseline_mae": best_baseline_mae,
        "training_duration_sec": elapsed,
        "splits": {
            "train_origins": [str(d) for d in train_origins],
            "val_origin": str(val_origin),
            "test_origins": [str(d) for d in test_origins],
            "train_target_end": str(train_frame["target_date"].max()),
            "validation_target_end": str(val_frame["target_date"].max()),
            "test_windows_overlap": horizon_days > 14,
        },
        "error_analysis_worst_skus": (
            lgb_eval_df.assign(abs_err=np.abs(lgb_eval_df["y"] - lgb_eval_df["p50"]))
            .groupby("product_id", as_index=False)["abs_err"]
            .mean()
            .sort_values("abs_err", ascending=False)
            .head(5)
            .to_dict(orient="records")
        ),
    }
