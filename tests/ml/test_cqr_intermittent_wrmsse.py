from datetime import date, timedelta

import numpy as np
import pandas as pd

from packages.forecasting.backtest import run_rolling_origin_experiment
from packages.forecasting.baselines import _croston_sba_forecast, _tsb_forecast, predict_baselines
from packages.forecasting.conformal import apply_cqr_offsets, compute_cqr_offsets
from packages.forecasting.metrics import compute_wrmsse, interval_coverage
from packages.forecasting.tuning import tune_lightgbm_hyperparameters
from tests.ml.test_forecasting import _make_synthetic_panel


def test_cqr_offsets_restore_coverage_on_undercovering_intervals():
    rng = np.random.default_rng(7)
    n = 120
    y_val = rng.normal(loc=20.0, scale=4.0, size=n)
    # Intentionally narrow raw intervals (~35% raw coverage)
    raw_p10 = np.full(n, 18.5)
    raw_p90 = np.full(n, 21.5)
    horizons = np.tile(np.arange(1, 29), 5)[:n]

    assert interval_coverage(y_val, raw_p10, raw_p90) < 0.60
    offsets = compute_cqr_offsets(y_val, raw_p10, raw_p90, horizons, alpha=0.20)
    assert offsets["global"] > 0.0

    # Independent held-out set from same distribution
    y_test = rng.normal(loc=20.0, scale=4.0, size=200)
    h_test = np.tile(np.arange(1, 29), 8)[:200]
    cal_10, cal_50, cal_90 = apply_cqr_offsets(
        np.full(200, 18.5), np.full(200, 20.0), np.full(200, 21.5), h_test, offsets
    )
    cov = interval_coverage(y_test, cal_10, cal_90)
    assert cov >= 0.75
    assert np.all(cal_10 >= 0.0)
    assert np.all(cal_10 <= cal_50)
    assert np.all(cal_50 <= cal_90)


def test_croston_sba_and_tsb_behavior_on_intermittent_and_obsolete_demand():
    dying_sku = [5.0, 0.0, 4.0, 0.0, 5.0] + [0.0] * 40
    sba_val = _croston_sba_forecast(dying_sku)
    tsb_val = _tsb_forecast(dying_sku)
    assert sba_val > 0.0
    # TSB decays demand probability continuously across trailing zeros, approaching 0 for obsolete stock
    assert 0.0 <= tsb_val < sba_val

    sales_df, _ = _make_synthetic_panel(days=60, include_cold_start=False, include_intermittent=True)
    origin = sales_df["sales_date"].max()
    res = predict_baselines(
        sales_df,
        [("S1", "P_INTERMIT")],
        origin_date=origin,
        horizon_days=7,
        include_intermittent=True,
    )
    assert "croston_sba" in res and "tsb_intermittent" in res
    assert (res["croston_sba"]["p50"] >= 0).all()
    assert (res["tsb_intermittent"]["p50"] >= 0).all()


def test_hierarchical_wrmsse_and_optuna_validation_tuning():
    sales_df, meta = _make_synthetic_panel(days=120, include_cold_start=False, include_intermittent=True)
    exp = run_rolling_origin_experiment(
        sales_df=sales_df,
        products_meta=meta,
        holiday_dates=set(),
        promo_windows=[],
        horizon_days=7,
        random_seed=42,
        run_ablation=False,
        run_secondary_model=False,
        tune_hyperparameters=True,
        n_tuning_trials=3,
    )
    assert "wrmsse" in exp["metrics"]["lightgbm_quantile"]
    assert "croston_sba" in exp["metrics"]
    assert "tsb_intermittent" in exp["metrics"]
    assert exp["wrmsse_breakdown"]["levels"].keys() == {"total", "store", "category", "sku_store"}
    assert exp["tuning"] is not None and exp["tuning"]["trials_completed"] == 3

    # Direct WRMSSE sanity: exact match produces 0.0
    perfect_eval = pd.DataFrame(
        [
            {"store_id": "S1", "product_id": "P_STEADY", "origin_date": date(2026, 3, 1), "target_date": date(2026, 3, 2) + timedelta(days=i), "y": 20.0, "p50": 20.0}
            for i in range(5)
        ]
    )
    w = compute_wrmsse(sales_df, perfect_eval, meta)
    assert w["wrmsse"] == 0.0

    # Smoke test Optuna helper directly
    from packages.forecasting.features import build_training_frame

    tr = build_training_frame(sales_df, meta, set(), [], [date(2026, 2, 1)], max_horizon=7)
    va = build_training_frame(sales_df, meta, set(), [], [date(2026, 2, 15)], max_horizon=7)
    t_res = tune_lightgbm_hyperparameters(tr, va, n_trials=2, timeout_sec=10, random_seed=42)
    assert "learning_rate" in t_res["best_params"]
