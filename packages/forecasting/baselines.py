from datetime import date, timedelta

import numpy as np
import pandas as pd


def _croston_sba_forecast(series: list[float], alpha: float = 0.15) -> float:
    """Syntetos-Boylan Approximation (SBA) for intermittent demand."""
    if not series:
        return 0.0
    non_zero = [v for v in series if v > 0]
    if not non_zero:
        return 0.0

    z_hat = float(non_zero[0])
    p_hat = 1.0
    q_since_last = 1
    first_seen = False
    for val in series:
        if val > 0:
            if not first_seen:
                z_hat = float(val)
                p_hat = float(q_since_last)
                first_seen = True
            else:
                z_hat = alpha * float(val) + (1.0 - alpha) * z_hat
                p_hat = alpha * float(q_since_last) + (1.0 - alpha) * p_hat
            q_since_last = 1
        else:
            q_since_last += 1
    return max(0.0, (1.0 - alpha / 2.0) * z_hat / max(1.0, p_hat))


def _tsb_forecast(series: list[float], alpha: float = 0.15, beta: float = 0.10) -> float:
    """Teunter-Syntetos-Babai (TSB) intermittent forecast decaying demand probability on zero days."""
    if not series:
        return 0.0
    non_zero = [v for v in series if v > 0]
    if not non_zero:
        return 0.0

    p_prob = float(len(non_zero)) / max(1, len(series))
    z_hat = float(non_zero[0])
    for val in series:
        if val > 0:
            p_prob = beta * 1.0 + (1.0 - beta) * p_prob
            z_hat = alpha * float(val) + (1.0 - alpha) * z_hat
        else:
            p_prob = (1.0 - beta) * p_prob
    return max(0.0, p_prob * z_hat)


def predict_baselines(
    sales_df: pd.DataFrame,
    sku_store_pairs: list[tuple[str, str]],
    origin_date: date,
    horizon_days: int = 28,
    include_intermittent: bool = False,
) -> dict[str, pd.DataFrame]:
    """Generates Last-Value Naive, Seasonal Naive (7-day), Moving Average (14-day),
    and optional Croston-SBA / TSB intermittent demand baselines.

    Returns dict keyed by model name with columns:
    [store_id, product_id, origin_date, target_date, horizon_day, p10, p50, p90].
    """
    df = sales_df.copy()
    if not df.empty:
        df["sales_date"] = pd.to_datetime(df["sales_date"]).dt.date
        df = df[df["sales_date"] <= origin_date]
    grouped = {k: g.sort_values("sales_date") for k, g in df.groupby(["store_id", "product_id"], sort=False)} if not df.empty else {}

    out: dict[str, list[dict]] = {
        "last_value_naive": [],
        "seasonal_naive": [],
        "moving_average_14": [],
    }
    if include_intermittent:
        out["croston_sba"] = []
        out["tsb_intermittent"] = []

    for store_id, product_id in sku_store_pairs:
        g = grouped.get((store_id, product_id))
        if g is None or g.empty:
            for m in out:
                for h in range(1, horizon_days + 1):
                    out[m].append(
                        {
                            "store_id": store_id,
                            "product_id": product_id,
                            "origin_date": origin_date,
                            "target_date": origin_date + timedelta(days=h),
                            "horizon_day": h,
                            "p10": 0.0,
                            "p50": 0.0,
                            "p90": 0.0,
                        }
                    )
            continue

        by_date = g.set_index("sales_date")["quantity"].astype(float).to_dict()
        full_series = [float(v) for v in g["quantity"].astype(float).tolist()]
        last_val = max(0.0, full_series[-1])
        recent_14 = full_series[-14:]
        ma_val = max(0.0, float(np.mean(recent_14)))
        std_val = float(np.std(recent_14, ddof=0)) if len(recent_14) > 1 else max(0.5, ma_val * 0.25)

        sba_val = _croston_sba_forecast(full_series) if include_intermittent else 0.0
        tsb_val = _tsb_forecast(full_series) if include_intermittent else 0.0

        for h in range(1, horizon_days + 1):
            t_date = origin_date + timedelta(days=h)
            seasonal_ref_date = t_date - timedelta(days=7 * ((h - 1) // 7 + 1))
            s_val = max(0.0, float(by_date.get(seasonal_ref_date, ma_val)))

            spread = 1.28155 * std_val * np.sqrt(1.0 + 0.04 * (h - 1))
            models_for_h = [
                ("last_value_naive", last_val),
                ("seasonal_naive", s_val),
                ("moving_average_14", ma_val),
            ]
            if include_intermittent:
                models_for_h.extend([
                    ("croston_sba", sba_val),
                    ("tsb_intermittent", tsb_val),
                ])

            for m_name, p50 in models_for_h:
                p10 = max(0.0, p50 - spread)
                p90 = max(p50, p50 + spread)
                out[m_name].append(
                    {
                        "store_id": store_id,
                        "product_id": product_id,
                        "origin_date": origin_date,
                        "target_date": t_date,
                        "horizon_day": h,
                        "p10": float(p10),
                        "p50": float(p50),
                        "p90": float(p90),
                    }
                )

    return {k: pd.DataFrame(v) for k, v in out.items()}
