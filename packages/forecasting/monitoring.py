from typing import Any

import numpy as np
from scipy import stats


def compute_psi(expected: np.ndarray, actual: np.ndarray, buckets: int = 10) -> float:
    """Population Stability Index (PSI) distinguishing input distribution shift."""
    if len(expected) < 5 or len(actual) < 5:
        return 0.0
    quantiles = np.linspace(0, 100, buckets + 1)
    bins = np.unique(np.percentile(expected, quantiles))
    if len(bins) < 3:
        return 0.0
    bins[0] = -np.inf
    bins[-1] = np.inf

    exp_counts, _ = np.histogram(expected, bins=bins)
    act_counts, _ = np.histogram(actual, bins=bins)
    exp_pct = np.clip(exp_counts / max(len(expected), 1), 1e-4, 1.0)
    act_pct = np.clip(act_counts / max(len(actual), 1), 1e-4, 1.0)
    psi = float(np.sum((act_pct - exp_pct) * np.log(act_pct / exp_pct)))
    return round(max(0.0, psi), 4)


def evaluate_drift_and_degradation(
    reference_demand: np.ndarray,
    recent_demand: np.ndarray,
    reference_preds: np.ndarray,
    recent_preds: np.ndarray,
    baseline_mae: float | None = None,
    delayed_actuals_mae: float | None = None,
) -> dict[str, Any]:
    """Explicitly separates data drift (PSI / KS) from confirmed model accuracy degradation."""
    demand_psi = compute_psi(reference_demand, recent_demand)
    pred_psi = compute_psi(reference_preds, recent_preds)

    ks_stat, ks_p = (0.0, 1.0)
    if len(reference_demand) >= 10 and len(recent_demand) >= 10:
        ks_res = stats.ks_2samp(reference_demand, recent_demand)
        ks_stat, ks_p = float(ks_res.statistic), float(ks_res.pvalue)

    data_drift_detected = demand_psi >= 0.20 or (ks_p < 0.01 and ks_stat >= 0.15)
    prediction_drift_detected = pred_psi >= 0.20

    confirmed_degradation = False
    degradation_pct = None
    if baseline_mae is not None and delayed_actuals_mae is not None and baseline_mae > 1e-6:
        degradation_pct = round(((delayed_actuals_mae - baseline_mae) / baseline_mae) * 100.0, 2)
        confirmed_degradation = delayed_actuals_mae > baseline_mae * 1.20

    return {
        "demand_psi": demand_psi,
        "prediction_psi": pred_psi,
        "ks_statistic": round(ks_stat, 4),
        "ks_pvalue": round(ks_p, 6),
        "data_drift_status": "drift_detected" if data_drift_detected else ("moderate_shift" if demand_psi >= 0.10 else "stable"),
        "prediction_drift_status": "drift_detected" if prediction_drift_detected else "stable",
        "confirmed_accuracy_degradation": confirmed_degradation,
        "baseline_mae": baseline_mae,
        "delayed_actuals_mae": delayed_actuals_mae,
        "mae_change_pct": degradation_pct,
        "summary": (
            "Confirmed accuracy degradation on delayed ground truth — retraining recommended."
            if confirmed_degradation
            else (
                "Input data distribution shift detected (accuracy not yet degraded)."
                if data_drift_detected
                else "Input distributions and forecast accuracy remain within expected bounds."
            )
        ),
    }
