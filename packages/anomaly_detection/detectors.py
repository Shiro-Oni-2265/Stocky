from datetime import date
from typing import Any

import numpy as np
import pandas as pd
from sklearn.ensemble import IsolationForest


def detect_rule_based(df: pd.DataFrame) -> list[dict[str, Any]]:
    """Statistical rule-based detector using rolling 28-day median & IQR bounds."""
    alerts: list[dict[str, Any]] = []
    if df.empty:
        return alerts

    for (store_id, product_id), g in df.groupby(["store_id", "product_id"], sort=False):
        g = g.sort_values("sales_date").reset_index(drop=True)
        if len(g) < 14:
            continue
        q = g["quantity"].to_numpy(dtype=float)
        # Check recent 7 days against prior history
        for idx in range(max(14, len(g) - 10), len(g)):
            hist = q[max(0, idx - 28) : idx]
            med = float(np.median(hist))
            q75, q25 = float(np.percentile(hist, 75)), float(np.percentile(hist, 25))
            iqr = max(1.0, q75 - q25)
            low = max(0.0, med - 2.5 * iqr)
            high = max(med * 2.2, med + 3.0 * iqr)
            obs = float(q[idx])

            if obs > high and obs >= med + 6.0:
                score = min(1.0, (obs - high) / max(high, 1.0) + 0.5)
                alerts.append(
                    {
                        "store_id": store_id,
                        "product_id": product_id,
                        "detected_for_date": g.loc[idx, "sales_date"],
                        "anomaly_type": "demand_spike",
                        "detector_name": "rule_based_iqr",
                        "severity": "high" if obs > high * 1.35 else "medium",
                        "anomaly_score": round(float(score), 4),
                        "observed_value": obs,
                        "expected_value": round(med, 2),
                        "expected_low": round(low, 2),
                        "expected_high": round(high, 2),
                        "evidence": {"rolling_28d_median": round(med, 2), "iqr": round(iqr, 2)},
                        "recommended_action": "Verify whether a promotion, bulk purchase, or POS entry error occurred before adjusting forecasts.",
                    }
                )
            elif med >= 10.0 and obs <= max(1.0, med * 0.15) and not bool(g.loc[idx, "was_stockout"]):
                alerts.append(
                    {
                        "store_id": store_id,
                        "product_id": product_id,
                        "detected_for_date": g.loc[idx, "sales_date"],
                        "anomaly_type": "demand_drop",
                        "detector_name": "rule_based_iqr",
                        "severity": "medium",
                        "anomaly_score": 0.72,
                        "observed_value": obs,
                        "expected_value": round(med, 2),
                        "expected_low": round(low, 2),
                        "expected_high": round(high, 2),
                        "evidence": {"rolling_28d_median": round(med, 2), "was_stockout_flagged": False},
                        "recommended_action": "Inspect shelf availability, POS synchronization, or unrecorded stockouts.",
                    }
                )
    return alerts


def detect_robust_mad(df: pd.DataFrame, z_threshold: float = 3.5) -> list[dict[str, Any]]:
    """Robust Modified Z-score using Median Absolute Deviation (MAD)."""
    alerts: list[dict[str, Any]] = []
    if df.empty:
        return alerts

    for (store_id, product_id), g in df.groupby(["store_id", "product_id"], sort=False):
        g = g.sort_values("sales_date").reset_index(drop=True)
        if len(g) < 14:
            continue
        q = g["quantity"].to_numpy(dtype=float)
        for idx in range(max(14, len(g) - 10), len(g)):
            hist = q[max(0, idx - 28) : idx]
            med = float(np.median(hist))
            mad = float(np.median(np.abs(hist - med)))
            scale = max(1.0, mad / 0.6745)
            obs = float(q[idx])
            mod_z = (obs - med) / scale
            if abs(mod_z) >= z_threshold and abs(obs - med) >= 5.0:
                atype = "demand_spike" if mod_z > 0 else "demand_drop"
                exp_low = max(0.0, med - z_threshold * scale)
                exp_high = med + z_threshold * scale
                alerts.append(
                    {
                        "store_id": store_id,
                        "product_id": product_id,
                        "detected_for_date": g.loc[idx, "sales_date"],
                        "anomaly_type": atype,
                        "detector_name": "robust_mad_zscore",
                        "severity": "high" if abs(mod_z) >= 5.0 else "medium",
                        "anomaly_score": round(min(1.0, abs(mod_z) / 8.0), 4),
                        "observed_value": obs,
                        "expected_value": round(med, 2),
                        "expected_low": round(exp_low, 2),
                        "expected_high": round(exp_high, 2),
                        "evidence": {"modified_z": round(float(mod_z), 3), "mad": round(mad, 3), "median": round(med, 2)},
                        "recommended_action": "Review sales receipt logs and inventory movements for this date to confirm demand shift vs data entry issue.",
                    }
                )
    return alerts


def detect_isolation_forest(df: pd.DataFrame, contamination: float = 0.03, seed: int = 42) -> list[dict[str, Any]]:
    """Multivariate Isolation Forest detector over sales volume & relative deviations."""
    alerts: list[dict[str, Any]] = []
    if df.empty or len(df) < 30:
        return alerts

    work = df.sort_values(["store_id", "product_id", "sales_date"]).copy()
    work["roll_med_14"] = (
        work.groupby(["store_id", "product_id"])["quantity"]
        .transform(lambda s: s.shift(1).rolling(14, min_periods=5).median())
        .fillna(work["quantity"].median())
    )
    work["roll_std_14"] = (
        work.groupby(["store_id", "product_id"])["quantity"]
        .transform(lambda s: s.shift(1).rolling(14, min_periods=5).std())
        .fillna(1.0)
        .clip(lower=1.0)
    )
    work["ratio"] = (work["quantity"] + 0.1) / (work["roll_med_14"] + 0.1)
    work["z_local"] = (work["quantity"] - work["roll_med_14"]) / work["roll_std_14"]

    features = work[["quantity", "ratio", "z_local"]].to_numpy(dtype=float)
    iso = IsolationForest(contamination=contamination, random_state=seed, n_estimators=100)
    preds = iso.fit_predict(features)
    scores = -iso.decision_function(features)

    max_date = work["sales_date"].max()
    recent_cutoff = pd.Timestamp(max_date) - pd.Timedelta(days=10)
    work["pred"] = preds
    work["score"] = scores

    flagged = work[(work["pred"] == -1) & (pd.to_datetime(work["sales_date"]) >= recent_cutoff)]
    for row in flagged.itertuples():
        if abs(row.quantity - row.roll_med_14) < 5.0:
            continue
        atype = "demand_spike" if row.quantity > row.roll_med_14 else "demand_drop"
        alerts.append(
            {
                "store_id": row.store_id,
                "product_id": row.product_id,
                "detected_for_date": row.sales_date,
                "anomaly_type": atype,
                "detector_name": "isolation_forest",
                "severity": "high" if abs(row.z_local) >= 4.0 else "medium",
                "anomaly_score": round(float(min(1.0, max(0.5, 0.5 + row.score))), 4),
                "observed_value": float(row.quantity),
                "expected_value": round(float(row.roll_med_14), 2),
                "expected_low": round(max(0.0, float(row.roll_med_14 - 2.5 * row.roll_std_14)), 2),
                "expected_high": round(float(row.roll_med_14 + 2.5 * row.roll_std_14), 2),
                "evidence": {"ratio_to_14d_median": round(float(row.ratio), 2), "local_z": round(float(row.z_local), 2)},
                "recommended_action": "Investigate multivariate sales pattern deviation against promotional calendar and stock availability.",
            }
        )
    return alerts


def detect_forecast_residuals(
    sales_df: pd.DataFrame,
    forecasts_df: pd.DataFrame,
) -> list[dict[str, Any]]:
    """Forecast residual-based detector flagging observations outside [P10, P90] intervals."""
    alerts: list[dict[str, Any]] = []
    if sales_df.empty or forecasts_df.empty:
        return alerts

    merged = sales_df.merge(
        forecasts_df,
        left_on=["store_id", "product_id", "sales_date"],
        right_on=["store_id", "product_id", "target_date"],
        how="inner",
    )
    for row in merged.itertuples():
        obs = float(row.quantity)
        spread = max(2.0, (float(row.p90) - float(row.p10)) * 0.65)
        if obs > float(row.p90) + spread * 0.5 and obs - float(row.p50) >= 6.0:
            alerts.append(
                {
                    "store_id": row.store_id,
                    "product_id": row.product_id,
                    "detected_for_date": row.sales_date,
                    "anomaly_type": "forecast_residual_spike",
                    "detector_name": "forecast_residual",
                    "severity": "high" if obs > float(row.p90) * 1.5 else "medium",
                    "anomaly_score": round(min(1.0, (obs - float(row.p50)) / max(float(row.p90), 1.0)), 4),
                    "observed_value": obs,
                    "expected_value": round(float(row.p50), 2),
                    "expected_low": round(float(row.p10), 2),
                    "expected_high": round(float(row.p90), 2),
                    "evidence": {"p10": row.p10, "p50": row.p50, "p90": row.p90},
                    "recommended_action": "Observed demand exceeded P90 prediction interval; verify sudden demand driver or reorder urgency.",
                }
            )
    return alerts


def detect_inventory_discrepancies(
    snapshots: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Detects potential data quality or unexpected stock reconciliation issues (non-accusatory)."""
    alerts: list[dict[str, Any]] = []
    today = date.today()
    for s in snapshots:
        on_hand = int(s.get("on_hand_qty", 0))
        reserved = int(s.get("reserved_qty", 0))
        if reserved > on_hand:
            alerts.append(
                {
                    "store_id": s["store_id"],
                    "product_id": s["product_id"],
                    "detected_for_date": today,
                    "anomaly_type": "stock_reconciliation_mismatch",
                    "detector_name": "rule_based_inventory",
                    "severity": "high",
                    "anomaly_score": 0.92,
                    "observed_value": float(on_hand),
                    "expected_value": float(reserved),
                    "expected_low": float(reserved),
                    "expected_high": float(reserved + 10),
                    "evidence": {"on_hand_qty": on_hand, "reserved_qty": reserved},
                    "recommended_action": "Reserved quantity exceeds recorded on-hand stock. Perform a physical cycle count and review pending orders.",
                }
            )
    return alerts
