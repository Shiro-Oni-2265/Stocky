from typing import Any

import numpy as np
import pandas as pd


def mae(y_true: np.ndarray, y_pred: np.ndarray) -> float:
    if len(y_true) == 0:
        return 0.0
    return float(np.mean(np.abs(y_true - y_pred)))


def rmse(y_true: np.ndarray, y_pred: np.ndarray) -> float:
    if len(y_true) == 0:
        return 0.0
    return float(np.sqrt(np.mean((y_true - y_pred) ** 2)))


def wape(y_true: np.ndarray, y_pred: np.ndarray) -> float:
    denom = float(np.sum(np.abs(y_true)))
    if denom <= 1e-9:
        return 0.0
    return float(np.sum(np.abs(y_true - y_pred)) / denom)


def forecast_bias(y_true: np.ndarray, y_pred: np.ndarray) -> float:
    """Positive bias indicates systematic over-forecasting (sum(pred - actual) / sum(actual))."""
    denom = float(np.sum(np.abs(y_true)))
    if denom <= 1e-9:
        return 0.0
    return float(np.sum(y_pred - y_true) / denom)


def mase(y_true: np.ndarray, y_pred: np.ndarray, naive_scale: float) -> float:
    """MASE using precomputed in-sample naive seasonal MAE scale; returns 0.0 if scale is near zero."""
    if naive_scale <= 1e-6:
        return 0.0
    return mae(y_true, y_pred) / naive_scale


def rmsse(y_true: np.ndarray, y_pred: np.ndarray, naive_mse_scale: float) -> float:
    if naive_mse_scale <= 1e-6:
        return 0.0
    return float(np.sqrt(np.mean((y_true - y_pred) ** 2) / naive_mse_scale))


def pinball_loss(y_true: np.ndarray, q_pred: np.ndarray, alpha: float) -> float:
    if len(y_true) == 0:
        return 0.0
    err = y_true - q_pred
    loss = np.maximum(alpha * err, (alpha - 1.0) * err)
    return float(np.mean(loss))


def interval_coverage(y_true: np.ndarray, p10: np.ndarray, p90: np.ndarray) -> float:
    if len(y_true) == 0:
        return 0.0
    inside = (y_true >= p10) & (y_true <= p90)
    return float(np.mean(inside))


def compute_all_metrics(
    df: pd.DataFrame,
    y_col: str = "y",
    p10_col: str = "p10",
    p50_col: str = "p50",
    p90_col: str = "p90",
    naive_scale: float = 1.0,
    naive_mse_scale: float = 1.0,
) -> dict[str, float]:
    if df.empty:
        return {
            "count": 0,
            "mae": 0.0,
            "rmse": 0.0,
            "wape": 0.0,
            "mase": 0.0,
            "rmsse": 0.0,
            "bias": 0.0,
            "pinball_p10": 0.0,
            "pinball_p50": 0.0,
            "pinball_p90": 0.0,
            "coverage_80": 0.0,
        }
    y = df[y_col].to_numpy(dtype=float)
    p10 = df[p10_col].to_numpy(dtype=float)
    p50 = df[p50_col].to_numpy(dtype=float)
    p90 = df[p90_col].to_numpy(dtype=float)
    return {
        "count": int(len(y)),
        "mae": round(mae(y, p50), 4),
        "rmse": round(rmse(y, p50), 4),
        "wape": round(wape(y, p50), 4),
        "mase": round(mase(y, p50, naive_scale), 4),
        "rmsse": round(rmsse(y, p50, naive_mse_scale), 4),
        "bias": round(forecast_bias(y, p50), 4),
        "pinball_p10": round(pinball_loss(y, p10, 0.10), 4),
        "pinball_p50": round(pinball_loss(y, p50, 0.50), 4),
        "pinball_p90": round(pinball_loss(y, p90, 0.90), 4),
        "coverage_80": round(interval_coverage(y, p10, p90), 4),
    }


def compute_segmented_metrics(
    df: pd.DataFrame,
    naive_scale: float = 1.0,
    naive_mse_scale: float = 1.0,
) -> dict[str, dict[str, dict[str, float]]]:
    if df.empty:
        return {}
    segments: dict[str, dict[str, dict[str, float]]] = {}
    work = df.copy()
    if "horizon_day" in work.columns:
        work["horizon_bucket"] = pd.cut(
            work["horizon_day"], bins=[0, 7, 14, 28], labels=["1-7d", "8-14d", "15-28d"]
        ).astype(str)
    for dim in ("horizon_bucket", "category_name", "store_code", "volume_tier"):
        if dim not in work.columns:
            continue
        segments[dim] = {}
        for val, grp in work.groupby(dim, observed=True):
            segments[dim][str(val)] = compute_all_metrics(
                grp, naive_scale=naive_scale, naive_mse_scale=naive_mse_scale
            )
    return segments


def compute_wrmsse(
    train_sales_df: pd.DataFrame,
    eval_df: pd.DataFrame,
    products_meta: dict[str, dict] | None = None,
) -> dict[str, Any]:
    """Computes M5-style hierarchical Weighted RMSSE across Total, Store, Category, and SKU-Store levels.

    Each series is weighted by its last-28-day training dollar volume and scaled by in-sample
    first-difference MSE computed starting from its first non-zero active sale day.
    """
    if train_sales_df.empty or eval_df.empty:
        return {"wrmsse": 0.0, "levels": {}}

    meta = products_meta or {}
    tr = train_sales_df.copy()
    tr["sales_date"] = pd.to_datetime(tr["sales_date"]).dt.date
    tr["quantity"] = tr["quantity"].astype(float)
    tr["unit_price"] = tr["unit_price"].astype(float) if "unit_price" in tr.columns else 1.0
    tr["revenue"] = tr["quantity"] * tr["unit_price"]
    if "category_name" not in tr.columns:
        tr["category_name"] = tr["product_id"].map(lambda pid: meta.get(pid, {}).get("category_name", "General"))

    ev = eval_df.copy()
    if "category_name" not in ev.columns:
        ev["category_name"] = ev["product_id"].map(lambda pid: meta.get(pid, {}).get("category_name", "General"))
    ev_date_cols = [c for c in ("origin_date", "target_date") if c in ev.columns]
    if not ev_date_cols:
        return {"wrmsse": 0.0, "levels": {}}

    max_tr_date = tr["sales_date"].max()
    rev_cutoff = pd.Timestamp(max_tr_date).date() - pd.Timedelta(days=27)
    tr_recent = tr[tr["sales_date"] >= rev_cutoff]

    levels_spec: list[tuple[str, list[str]]] = [
        ("total", []),
        ("store", ["store_id"]),
        ("category", ["category_name"]),
        ("sku_store", ["store_id", "product_id"]),
    ]

    level_scores: dict[str, float] = {}
    for level_name, keys in levels_spec:
        tr_agg = tr.groupby(keys + ["sales_date"], as_index=False)["quantity"].sum() if keys else tr.groupby(["sales_date"], as_index=False)["quantity"].sum()
        ev_agg = ev.groupby(keys + ev_date_cols, as_index=False)[["y", "p50"]].sum() if keys else ev.groupby(ev_date_cols, as_index=False)[["y", "p50"]].sum()

        if keys:
            w_df = tr_recent.groupby(keys, as_index=False)["revenue"].sum()
            weights_map = {tuple(getattr(r, k) for k in keys): float(r.revenue) for r in w_df.itertuples(index=False)}
        else:
            weights_map = {(): float(tr_recent["revenue"].sum())}

        total_w = sum(weights_map.values())
        series_groups_tr = {(): tr_agg.sort_values("sales_date")} if not keys else {
            (k if isinstance(k, tuple) else (k,)): g.sort_values("sales_date")
            for k, g in tr_agg.groupby(keys, sort=False)
        }
        series_groups_ev = {(): ev_agg} if not keys else {
            (k if isinstance(k, tuple) else (k,)): g
            for k, g in ev_agg.groupby(keys, sort=False)
        }

        weighted_sum = 0.0
        n_groups = max(1, len(series_groups_ev))
        for g_key, g_ev in series_groups_ev.items():
            g_tr = series_groups_tr.get(g_key)
            scale = 1.0
            if g_tr is not None and not g_tr.empty:
                q_arr = g_tr["quantity"].to_numpy(dtype=float)
                nz = np.flatnonzero(q_arr > 0)
                active = q_arr[nz[0]:] if len(nz) > 0 else q_arr
                if len(active) > 1:
                    scale = max(1e-4, float(np.mean(np.diff(active) ** 2)))
            mse = float(np.mean((g_ev["y"].to_numpy(dtype=float) - g_ev["p50"].to_numpy(dtype=float)) ** 2))
            rmsse_i = float(np.sqrt(mse / scale))
            w_i = (weights_map.get(g_key, 0.0) / total_w) if total_w > 1e-9 else (1.0 / n_groups)
            weighted_sum += w_i * rmsse_i

        level_scores[level_name] = round(weighted_sum, 4)

    overall = float(np.mean(list(level_scores.values()))) if level_scores else 0.0
    return {"wrmsse": round(overall, 4), "levels": level_scores}
