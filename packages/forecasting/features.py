import math
from collections.abc import Iterable
from datetime import date, timedelta

import numpy as np
import pandas as pd

FEATURE_COLUMNS: list[str] = [
    "horizon",
    "lag_1",
    "lag_7",
    "lag_14",
    "lag_28",
    "roll_mean_7",
    "roll_mean_14",
    "roll_mean_28",
    "uncensored_roll_mean_28",
    "roll_std_7",
    "roll_std_28",
    "roll_zero_rate_28",
    "stockout_rate_28",
    "trend_7_vs_28",
    "obs_count_28",
    "total_obs_count",
    "dow",
    "dow_sin",
    "dow_cos",
    "month",
    "is_weekend",
    "is_holiday",
    "on_promo",
    "price",
    "price_ratio_to_28d",
    "category_code_idx",
    "store_code_idx",
    "is_perishable",
]


def _prepare_daily_panel(sales_df: pd.DataFrame) -> pd.DataFrame:
    """Ensures dense daily calendar per (store_id, product_id) without peeking past max date."""
    if sales_df.empty:
        return sales_df.copy()
    df = sales_df.copy()
    df["sales_date"] = pd.to_datetime(df["sales_date"]).dt.date
    df["quantity"] = df["quantity"].astype(float)
    df["unit_price"] = df["unit_price"].astype(float)
    df["on_promotion"] = df["on_promotion"].astype(bool)
    df["was_stockout"] = df["was_stockout"].astype(bool)
    return df.sort_values(["store_id", "product_id", "sales_date"]).reset_index(drop=True)


def _compute_origin_snapshot_features(
    hist: pd.DataFrame,
    origin_date: date,
) -> dict[str, float]:
    """Computes strictly causal lag & rolling statistics using ONLY records <= origin_date."""
    sub = hist[hist["sales_date"] <= origin_date].sort_values("sales_date")
    if sub.empty:
        return {
            "lag_1": 0.0,
            "lag_7": 0.0,
            "lag_14": 0.0,
            "lag_28": 0.0,
            "roll_mean_7": 0.0,
            "roll_mean_14": 0.0,
            "roll_mean_28": 0.0,
            "uncensored_roll_mean_28": 0.0,
            "roll_std_7": 0.0,
            "roll_std_28": 0.0,
            "roll_zero_rate_28": 1.0,
            "stockout_rate_28": 0.0,
            "trend_7_vs_28": 1.0,
            "obs_count_28": 0.0,
            "total_obs_count": 0.0,
            "mean_price_28": 0.0,
        }

    by_date = sub.set_index("sales_date")["quantity"].to_dict()
    price_by_date = sub.set_index("sales_date")["unit_price"].to_dict()
    stockout_by_date = sub.set_index("sales_date")["was_stockout"].to_dict()

    def _get_lag(d_offset: int) -> float:
        d = origin_date - timedelta(days=d_offset)
        return float(by_date.get(d, sub["quantity"].iloc[-1] if d_offset == 0 else 0.0))

    last_28_dates = [origin_date - timedelta(days=i) for i in range(28)]
    vals_28 = [float(by_date[d]) for d in last_28_dates if d in by_date]
    uncensored_28 = [
        float(by_date[d]) for d in last_28_dates if d in by_date and not stockout_by_date.get(d, False)
    ]
    vals_14 = [float(by_date[d]) for d in last_28_dates[:14] if d in by_date]
    vals_7 = [float(by_date[d]) for d in last_28_dates[:7] if d in by_date]
    prices_28 = [float(price_by_date[d]) for d in last_28_dates if d in price_by_date and price_by_date[d] > 0]
    stockouts_28 = [1.0 if stockout_by_date.get(d, False) else 0.0 for d in last_28_dates if d in by_date]

    rm7 = float(np.mean(vals_7)) if vals_7 else 0.0
    rm14 = float(np.mean(vals_14)) if vals_14 else 0.0
    rm28 = float(np.mean(vals_28)) if vals_28 else 0.0
    urm28 = float(np.mean(uncensored_28)) if uncensored_28 else rm28

    return {
        "lag_1": float(by_date.get(origin_date, float(sub["quantity"].iloc[-1]))),
        "lag_7": _get_lag(6),
        "lag_14": _get_lag(13),
        "lag_28": _get_lag(27),
        "roll_mean_7": rm7,
        "roll_mean_14": rm14,
        "roll_mean_28": rm28,
        "uncensored_roll_mean_28": urm28,
        "roll_std_7": float(np.std(vals_7, ddof=0)) if vals_7 else 0.0,
        "roll_std_28": float(np.std(vals_28, ddof=0)) if vals_28 else 0.0,
        "roll_zero_rate_28": float(np.mean([1.0 if v <= 0 else 0.0 for v in vals_28])) if vals_28 else 1.0,
        "stockout_rate_28": float(np.mean(stockouts_28)) if stockouts_28 else 0.0,
        "trend_7_vs_28": float((rm7 + 0.1) / (rm28 + 0.1)),
        "obs_count_28": float(len(vals_28)),
        "total_obs_count": float(len(sub)),
        "mean_price_28": float(np.mean(prices_28)) if prices_28 else float(sub["unit_price"].iloc[-1]),
    }


def _target_calendar_features(
    target_date: date,
    horizon: int,
    holiday_dates: set[date],
    promo_check: bool,
    price: float,
    mean_price_28: float,
    cat_idx: int,
    store_idx: int,
    is_perishable: bool,
) -> dict[str, float]:
    dow = target_date.weekday()
    return {
        "horizon": float(horizon),
        "dow": float(dow),
        "dow_sin": math.sin(2.0 * math.pi * dow / 7.0),
        "dow_cos": math.cos(2.0 * math.pi * dow / 7.0),
        "month": float(target_date.month),
        "is_weekend": 1.0 if dow >= 5 else 0.0,
        "is_holiday": 1.0 if target_date in holiday_dates else 0.0,
        "on_promo": 1.0 if promo_check else 0.0,
        "price": float(price),
        "price_ratio_to_28d": float(price / mean_price_28) if mean_price_28 > 0 else 1.0,
        "category_code_idx": float(cat_idx),
        "store_code_idx": float(store_idx),
        "is_perishable": 1.0 if is_perishable else 0.0,
    }


def build_training_frame(
    sales_df: pd.DataFrame,
    products_meta: dict[str, dict],
    holiday_dates: set[date],
    promo_windows: list[tuple[date, date, str | None, str | None]],
    origin_dates: Iterable[date],
    max_horizon: int = 28,
) -> pd.DataFrame:
    """Builds leakage-free supervised training rows `(store_id, product_id, origin_date, horizon)`.

    Every lag and rolling feature uses ONLY sales <= origin_date.
    Target y is observed sales on `origin_date + horizon`.
    """
    panel = _prepare_daily_panel(sales_df)
    if panel.empty:
        return pd.DataFrame()

    rows: list[dict] = []
    grouped = {k: g for k, g in panel.groupby(["store_id", "product_id"], sort=False)}

    for (store_id, product_id), g in grouped.items():
        meta = products_meta.get(product_id, {})
        cat_idx = int(meta.get("category_code_idx", 0))
        store_idx = int(products_meta.get(store_id, {}).get("store_code_idx", 0))
        is_perishable = bool(meta.get("is_perishable", False))
        y_by_date = g.set_index("sales_date")["quantity"].to_dict()

        for origin in origin_dates:
            hist_le = g[g["sales_date"] <= origin]
            if hist_le.empty:
                continue
            snap = _compute_origin_snapshot_features(hist_le, origin)
            mean_price_28 = snap.pop("mean_price_28")
            origin_price = float(hist_le.iloc[-1]["unit_price"])
            for h in range(1, max_horizon + 1):
                t_date = origin + timedelta(days=h)
                if t_date not in y_by_date:
                    continue
                has_promo = bool(
                    any(
                        s <= t_date <= e
                        and (p_id is None or p_id == product_id)
                        and (s_id is None or s_id == store_id)
                        for s, e, p_id, s_id in promo_windows
                    )
                )
                cal = _target_calendar_features(
                    t_date, h, holiday_dates, has_promo, origin_price, mean_price_28, cat_idx, store_idx, is_perishable
                )
                rows.append(
                    {
                        "store_id": store_id,
                        "product_id": product_id,
                        "origin_date": origin,
                        "target_date": t_date,
                        "y": float(y_by_date[t_date]),
                        **snap,
                        **cal,
                    }
                )

    return pd.DataFrame(rows)


def build_inference_frame(
    sales_df: pd.DataFrame,
    sku_store_pairs: list[tuple[str, str]],
    products_meta: dict[str, dict],
    holiday_dates: set[date],
    promo_windows: list[tuple[date, date, str | None, str | None]],
    origin_date: date,
    horizon_days: int = 28,
) -> pd.DataFrame:
    """Builds leakage-free inference rows for future dates `(origin_date + 1 .. origin_date + horizon_days)`."""
    panel = _prepare_daily_panel(sales_df)
    grouped = {k: g for k, g in panel.groupby(["store_id", "product_id"], sort=False)} if not panel.empty else {}

    rows: list[dict] = []
    for store_id, product_id in sku_store_pairs:
        g = grouped.get((store_id, product_id), pd.DataFrame(columns=["sales_date", "quantity", "unit_price", "on_promotion", "was_stockout"]))
        meta = products_meta.get(product_id, {})
        cat_idx = int(meta.get("category_code_idx", 0))
        store_idx = int(products_meta.get(store_id, {}).get("store_code_idx", 0))
        is_perishable = bool(meta.get("is_perishable", False))
        base_price = float(meta.get("selling_price", 0.0))
        observed = g[g["sales_date"] <= origin_date].sort_values("sales_date")
        origin_price = float(observed.iloc[-1]["unit_price"]) if not observed.empty else base_price

        snap = _compute_origin_snapshot_features(g, origin_date)
        mean_price_28 = snap.pop("mean_price_28")
        for h in range(1, horizon_days + 1):
            t_date = origin_date + timedelta(days=h)
            has_promo = any(
                s <= t_date <= e
                and (p_id is None or p_id == product_id)
                and (s_id is None or s_id == store_id)
                for s, e, p_id, s_id in promo_windows
            )
            cal = _target_calendar_features(
                t_date, h, holiday_dates, has_promo, origin_price, mean_price_28, cat_idx, store_idx, is_perishable
            )
            rows.append(
                {
                    "store_id": store_id,
                    "product_id": product_id,
                    "origin_date": origin_date,
                    "target_date": t_date,
                    **snap,
                    **cal,
                }
            )
    return pd.DataFrame(rows)
