"""Split-Conformalized Quantile Regression (CQR) for horizon-bucketed prediction interval calibration."""

import math

import numpy as np


def _horizon_bucket(h: int) -> str:
    if h <= 7:
        return "1-7d"
    if h <= 14:
        return "8-14d"
    return "15-28d"


def compute_cqr_offsets(
    y_val: np.ndarray,
    raw_p10: np.ndarray,
    raw_p90: np.ndarray,
    horizons: np.ndarray,
    alpha: float = 0.20,
    min_bucket_samples: int = 25,
) -> dict[str, float]:
    """Computes finite-sample CQR symmetric expansion offsets per horizon bucket.

    Non-conformity score: E_i = max(q_low_i - y_i, y_i - q_high_i).
    Uses quantile level ceil((n + 1) * (1 - alpha)) / n, clamped >= 0.0 so nominal
    coverage is restored on under-covering horizons without collapsing raw quantile intervals.
    """
    n = len(y_val)
    if n < 5:
        return {"global": 0.0, "1-7d": 0.0, "8-14d": 0.0, "15-28d": 0.0}

    y = np.asarray(y_val, dtype=float)
    lo = np.asarray(raw_p10, dtype=float)
    hi = np.maximum(lo, np.asarray(raw_p90, dtype=float))
    h_arr = np.asarray(horizons, dtype=int)

    scores = np.maximum(lo - y, y - hi)

    def _finite_quantile(vals: np.ndarray) -> float:
        m = len(vals)
        if m == 0:
            return 0.0
        q_level = min(1.0, math.ceil((m + 1) * (1.0 - alpha)) / m)
        q_val = float(np.quantile(vals, q_level, method="higher") if hasattr(np, "quantile") else np.percentile(vals, q_level * 100.0))
        return round(max(0.0, q_val), 4)

    global_q = _finite_quantile(scores)
    offsets: dict[str, float] = {"global": global_q}
    bucket_labels = np.array([_horizon_bucket(int(h)) for h in h_arr])
    for bucket in ("1-7d", "8-14d", "15-28d"):
        mask = bucket_labels == bucket
        if int(np.sum(mask)) >= min_bucket_samples:
            offsets[bucket] = _finite_quantile(scores[mask])
        else:
            offsets[bucket] = global_q
    return offsets


def apply_cqr_offsets(
    raw_p10: np.ndarray,
    raw_p50: np.ndarray,
    raw_p90: np.ndarray,
    horizons: np.ndarray,
    offsets: dict[str, float] | None,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Applies horizon-bucketed CQR offsets while preserving non-negativity and ordering."""
    p10 = np.asarray(raw_p10, dtype=float).copy()
    p50 = np.maximum(0.0, np.asarray(raw_p50, dtype=float).copy())
    p90 = np.asarray(raw_p90, dtype=float).copy()

    if not offsets:
        return np.maximum(0.0, p10), p50, np.maximum(p50, p90)

    default_off = float(offsets.get("global", 0.0))
    h_arr = np.asarray(horizons, dtype=int)
    adj = np.array([float(offsets.get(_horizon_bucket(int(h)), default_off)) for h in h_arr], dtype=float)

    cal_p10 = np.maximum(0.0, np.minimum(p50, p10 - adj))
    cal_p90 = np.maximum(p50, p90 + adj)
    return cal_p10, p50, cal_p90
