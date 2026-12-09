from datetime import date, timedelta

import numpy as np
import pandas as pd
import pytest

from packages.forecasting.backtest import run_rolling_origin_experiment
from packages.forecasting.baselines import predict_baselines
from packages.forecasting.features import (
    FEATURE_COLUMNS,
    build_inference_frame,
    build_training_frame,
)
from packages.forecasting.lgbm_model import LightGBMQuantileForecaster


@pytest.mark.parametrize("observed_price", [15000.0, 0.0])
def test_training_features_ignore_all_future_sales_fields_and_match_inference(observed_price):
    sales, meta = _make_synthetic_panel(90, False, False)
    sales["unit_price"] = observed_price
    origin = date(2026, 2, 15)
    meta["S1"]["store_code_idx"] = 7
    # A schedule explicitly supplied by the caller is known at origin.
    promos = [(origin + timedelta(days=2), origin + timedelta(days=3), "P_STEADY", "S1")]
    train = build_training_frame(sales, meta, set(), promos, [origin], 7)
    mutated = sales.copy()
    future = mutated["sales_date"] > origin
    mutated.loc[future, "quantity"] = 99999.0
    mutated.loc[future, "unit_price"] = 999999.0
    mutated.loc[future, "on_promotion"] = ~mutated.loc[future, "on_promotion"]
    mutated.loc[future, "was_stockout"] = True
    other = build_training_frame(mutated, meta, set(), promos, [origin], 7)
    pd.testing.assert_frame_equal(train[FEATURE_COLUMNS], other[FEATURE_COLUMNS])
    inference = build_inference_frame(sales, [("S1", "P_STEADY")], meta, set(), promos, origin, 7)
    pd.testing.assert_frame_equal(train[FEATURE_COLUMNS], inference[FEATURE_COLUMNS])
    assert (train["store_code_idx"] == 7).all()
    assert train["on_promo"].tolist() == [0, 1, 1, 0, 0, 0, 0]


def test_backtest_rejects_short_history_before_fitting(monkeypatch):
    sales, meta = _make_synthetic_panel(70, False, False)

    def forbidden_fit(*args, **kwargs):
        pytest.fail("An overlapping or empty chronological split reached model fitting")

    monkeypatch.setattr(LightGBMQuantileForecaster, "fit", forbidden_fit)
    with pytest.raises(ValueError, match="Insufficient history"):
        run_rolling_origin_experiment(sales, meta, set(), [], horizon_days=28)


def test_promotion_gate_uses_validation_not_test_labels():
    sales, meta = _make_synthetic_panel(110, False, False)
    kwargs = dict(horizon_days=7, run_ablation=False, run_secondary_model=False)
    original = run_rolling_origin_experiment(sales, meta, set(), [], **kwargs)
    changed = sales.copy()
    last_origin = date.fromisoformat(original["splits"]["test_origins"][-1])
    changed.loc[changed["sales_date"] > last_origin, "quantity"] = 1_000_000.0
    rerun = run_rolling_origin_experiment(changed, meta, set(), [], **kwargs)
    assert original["metrics"] != rerun["metrics"]
    assert original["passes_validation_gate"] == rerun["passes_validation_gate"]
    assert original["validation_metrics"] == rerun["validation_metrics"]


def _make_synthetic_panel(days: int = 120, include_cold_start: bool = True, include_intermittent: bool = True):
    start = date(2026, 1, 1)
    rows = []
    rng = np.random.default_rng(42)
    for d_off in range(days):
        cur = start + timedelta(days=d_off)
        # Steady SKU
        rows.append(
            {
                "store_id": "S1",
                "product_id": "P_STEADY",
                "sales_date": cur,
                "quantity": float(max(1, round(20.0 + (4.0 if cur.weekday() >= 5 else 0.0) + rng.normal(0, 2.0)))),
                "unit_price": 15000.0,
                "on_promotion": (d_off % 21) in (0, 1, 2),
                "was_stockout": False,
            }
        )
        if include_intermittent:
            rows.append(
                {
                    "store_id": "S1",
                    "product_id": "P_INTERMIT",
                    "sales_date": cur,
                    "quantity": float(rng.integers(1, 4)) if rng.random() < 0.15 else 0.0,
                    "unit_price": 45000.0,
                    "on_promotion": False,
                    "was_stockout": False,
                }
            )
    if include_cold_start:
        for d_off in range(days - 6, days):
            cur = start + timedelta(days=d_off)
            rows.append(
                {
                    "store_id": "S1",
                    "product_id": "P_COLD",
                    "sales_date": cur,
                    "quantity": 6.0,
                    "unit_price": 22000.0,
                    "on_promotion": False,
                    "was_stockout": False,
                }
            )
    meta = {
        "P_STEADY": {"category_code_idx": 0, "category_name": "BEV", "selling_price": 15000.0, "is_perishable": False},
        "P_INTERMIT": {"category_code_idx": 1, "category_name": "SNACK", "selling_price": 45000.0, "is_perishable": False},
        "P_COLD": {"category_code_idx": 0, "category_name": "BEV", "selling_price": 22000.0, "is_perishable": False},
        "S1": {"store_code_idx": 0, "store_code": "HCM-Q1"},
    }
    return pd.DataFrame(rows), meta


def test_zero_temporal_leakage_mutation():
    sales_df, meta = _make_synthetic_panel(days=90, include_cold_start=False, include_intermittent=False)
    origin = date(2026, 2, 15)

    frame_orig = build_inference_frame(
        sales_df=sales_df,
        sku_store_pairs=[("S1", "P_STEADY")],
        products_meta=meta,
        holiday_dates=set(),
        promo_windows=[],
        origin_date=origin,
        horizon_days=14,
    )

    # Mutate all future sales > origin_date wildly
    mutated = sales_df.copy()
    mutated.loc[mutated["sales_date"] > origin, "quantity"] = 99999.0

    frame_mutated = build_inference_frame(
        sales_df=mutated,
        sku_store_pairs=[("S1", "P_STEADY")],
        products_meta=meta,
        holiday_dates=set(),
        promo_windows=[],
        origin_date=origin,
        horizon_days=14,
    )

    pd.testing.assert_frame_equal(frame_orig[FEATURE_COLUMNS], frame_mutated[FEATURE_COLUMNS])


def test_quantile_ordering_non_negativity_fallbacks_and_reproducibility(tmp_path):
    sales_df, meta = _make_synthetic_panel(days=120)
    origin = sales_df["sales_date"].max()

    exp = run_rolling_origin_experiment(
        sales_df=sales_df,
        products_meta=meta,
        holiday_dates=set(),
        promo_windows=[],
        horizon_days=14,
        random_seed=42,
        run_ablation=False,
        run_secondary_model=False,
    )
    forecaster: LightGBMQuantileForecaster = exp["forecaster"]

    inf = build_inference_frame(
        sales_df=sales_df,
        sku_store_pairs=[("S1", "P_STEADY"), ("S1", "P_INTERMIT"), ("S1", "P_COLD")],
        products_meta=meta,
        holiday_dates=set(),
        promo_windows=[],
        origin_date=origin,
        horizon_days=14,
    )
    preds1 = forecaster.predict(inf, apply_fallbacks=True)
    assert (preds1["p10"] >= 0).all()
    assert (preds1["p10"] <= preds1["p50"]).all()
    assert (preds1["p50"] <= preds1["p90"]).all()

    cold_rows = preds1[preds1["product_id"] == "P_COLD"]
    assert cold_rows["is_fallback"].all()
    assert (cold_rows["fallback_reason"] == "cold_start").all()

    intermit_rows = preds1[preds1["product_id"] == "P_INTERMIT"]
    assert intermit_rows["is_fallback"].all()
    assert (intermit_rows["fallback_reason"] == "intermittent_demand").all()

    # Serialization & prediction reproducibility
    artifact = tmp_path / "lgbm_test.joblib"
    forecaster.save(str(artifact))
    reloaded = LightGBMQuantileForecaster.load(str(artifact))
    preds2 = reloaded.predict(inf, apply_fallbacks=True)
    pd.testing.assert_frame_equal(preds1, preds2)

    # Baselines run cleanly and preserve non-negativity
    baselines = predict_baselines(sales_df, [("S1", "P_STEADY")], origin_date=origin, horizon_days=7)
    assert set(baselines.keys()) == {"last_value_naive", "seasonal_naive", "moving_average_14"}
    for bdf in baselines.values():
        assert len(bdf) == 7
        assert (bdf["p10"] >= 0).all()
        assert (bdf["p10"] <= bdf["p50"]).all()
        assert (bdf["p50"] <= bdf["p90"]).all()
