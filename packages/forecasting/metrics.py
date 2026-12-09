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
