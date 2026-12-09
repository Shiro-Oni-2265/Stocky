import numpy as np
import pandas as pd


def enforce_quantile_coherence(p10: np.ndarray, p50: np.ndarray, p90: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Ensures non-negativity and strict monotonic ordering: 0 <= p10 <= p50 <= p90."""
    stacked = np.vstack([p10, p50, p90])
    stacked = np.maximum(0.0, stacked)
    stacked.sort(axis=0)
    return stacked[0], stacked[1], stacked[2]


def apply_forecast_fallbacks(
    inference_df: pd.DataFrame,
    p10: np.ndarray,
    p50: np.ndarray,
    p90: np.ndarray,
    category_medians: dict[int, float] | None = None,
    global_median: float = 4.0,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, list[bool], list[str | None]]:
    """Applies explicit documented fallback strategies for cold-start, intermittent, and OOD cases."""
    cat_meds = category_medians or {}
    out_p10 = p10.copy()
    out_p50 = p50.copy()
    out_p90 = p90.copy()
    is_fb: list[bool] = []
    reasons: list[str | None] = []

    for i, row in inference_df.reset_index(drop=True).iterrows():
        total_obs = float(row.get("total_obs_count", 0.0))
        zero_rate = float(row.get("roll_zero_rate_28", 0.0))
        rm28 = float(row.get("roll_mean_28", 0.0))
        rm7 = float(row.get("roll_mean_7", 0.0))
        price_ratio = float(row.get("price_ratio_to_28d", 1.0))

        reason: str | None = None
        if total_obs < 14:
            # Cold-start: blend available observations with category-level prior and widen uncertainty
            cat_prior = cat_meds.get(int(row.get("category_code_idx", 0)), global_median)
            prior = 0.5 * rm7 + 0.5 * cat_prior if total_obs > 0 else cat_prior
            out_p50[i] = max(0.0, 0.5 * out_p50[i] + 0.5 * prior)
            out_p10[i] = max(0.0, out_p50[i] * 0.45)
            out_p90[i] = max(out_p50[i], out_p50[i] * 1.85 + 1.0)
            reason = "cold_start"
        elif zero_rate >= 0.70:
            # Intermittent demand: Syntetos-Boylan style smoothed mean + wide upper tail
            sba_mean = max(0.0, rm28 * 0.92)
            out_p50[i] = max(0.0, min(out_p50[i], sba_mean * 1.15) if rm28 > 0 else 0.0)
            out_p10[i] = 0.0
            out_p90[i] = max(out_p90[i], max(1.0, sba_mean * 2.5))
            reason = "intermittent_demand"
        elif price_ratio < 0.3 or price_ratio > 3.0 or np.isnan(out_p50[i]):
            # Out-of-distribution safeguard
            safe_center = max(0.0, rm28)
            out_p50[i] = safe_center
            out_p10[i] = max(0.0, safe_center * 0.5)
            out_p90[i] = max(safe_center, safe_center * 1.8 + 1.0)
            reason = "out_of_distribution"

        is_fb.append(reason is not None)
        reasons.append(reason)

    out_p10, out_p50, out_p90 = enforce_quantile_coherence(out_p10, out_p50, out_p90)
    return out_p10, out_p50, out_p90, is_fb, reasons
