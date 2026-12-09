from datetime import date, timedelta

import numpy as np
import pandas as pd


def predict_baselines(
    sales_df: pd.DataFrame,
    sku_store_pairs: list[tuple[str, str]],
    origin_date: date,
    horizon_days: int = 28,
) -> dict[str, pd.DataFrame]:
    """Generates Last-Value Naive, Seasonal Naive (7-day), and Moving Average (14-day) forecasts.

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
        last_val = max(0.0, float(g["quantity"].iloc[-1]))
        recent_14 = [float(v) for v in g["quantity"].tail(14).astype(float).tolist()]
        ma_val = max(0.0, float(np.mean(recent_14)))
        std_val = float(np.std(recent_14, ddof=0)) if len(recent_14) > 1 else max(0.5, ma_val * 0.25)

        for h in range(1, horizon_days + 1):
            t_date = origin_date + timedelta(days=h)
            # Seasonal naive looks back 7 * k days to the most recent matching weekday <= origin_date
            seasonal_ref_date = t_date - timedelta(days=7 * ((h - 1) // 7 + 1))
            s_val = max(0.0, float(by_date.get(seasonal_ref_date, ma_val)))

            spread = 1.28155 * std_val * np.sqrt(1.0 + 0.04 * (h - 1))
            for m_name, p50 in (
                ("last_value_naive", last_val),
                ("seasonal_naive", s_val),
                ("moving_average_14", ma_val),
            ):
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
