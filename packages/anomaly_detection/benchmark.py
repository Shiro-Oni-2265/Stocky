import random
from datetime import date, timedelta
from typing import Any

import pandas as pd

from packages.anomaly_detection.detectors import (
    detect_isolation_forest,
    detect_robust_mad,
    detect_rule_based,
)


def run_synthetic_anomaly_benchmark(seed: int = 42) -> dict[str, Any]:
    """Benchmarks rule-based, Robust MAD, and Isolation Forest using controlled synthetic anomaly injection.

    Discloses explicitly that evaluation uses controlled synthetic injection (not real fraud labels).
    """
    rng = random.Random(seed)
    start = date(2026, 6, 1)
    n_days = 60
    skus = [f"BENCH-SKU-{i:02d}" for i in range(12)]
    injected: set[tuple[str, date]] = set()
    rows: list[dict[str, Any]] = []

    for s_idx, sku in enumerate(skus):
        base = 12.0 + (s_idx % 5) * 6.0
        for d_off in range(n_days):
            cur = start + timedelta(days=d_off)
            qty = max(0.0, round(rng.gauss(base, max(1.0, base * 0.18))))
            rows.append(
                {
                    "store_id": "BENCH-STORE",
                    "product_id": sku,
                    "sales_date": cur,
                    "quantity": float(qty),
                    "was_stockout": False,
                }
            )

    df = pd.DataFrame(rows)
    # Inject 10 clear anomalies in the final 10-day evaluation window
    eval_start = start + timedelta(days=50)
    for i in range(10):
        sku = skus[i % len(skus)]
        target_d = eval_start + timedelta(days=i % 9)
        mask = (df["product_id"] == sku) & (df["sales_date"] == target_d)
        if i % 2 == 0:
            df.loc[mask, "quantity"] = df.loc[mask, "quantity"] * 3.8 + 10.0
        else:
            df.loc[mask, "quantity"] = 0.0
        injected.add((sku, target_d))

    detectors = {
        "rule_based_iqr": detect_rule_based(df),
        "robust_mad_zscore": detect_robust_mad(df),
        "isolation_forest": detect_isolation_forest(df),
    }

    report: dict[str, dict[str, Any]] = {}
    for name, preds in detectors.items():
        pred_keys = {(p["product_id"], p["detected_for_date"]) for p in preds}
        tp = len(pred_keys & injected)
        fp = len(pred_keys - injected)
        fn = len(injected - pred_keys)
        precision = round(tp / max(tp + fp, 1), 4)
        recall = round(tp / max(tp + fn, 1), 4)
        f1 = round((2 * precision * recall) / max(precision + recall, 1e-9), 4) if (precision + recall) > 0 else 0.0
        report[name] = {
            "true_positives": tp,
            "false_positives": fp,
            "false_negatives": fn,
            "precision": precision,
            "recall": recall,
            "f1": f1,
        }

    best_detector = max(report.items(), key=lambda kv: kv[1]["f1"])[0]
    return {
        "evaluation_type": "controlled_synthetic_injection",
        "limitation_note": "Evaluated on controlled synthetic anomalies because labeled retail theft/fraud ground truth is unavailable.",
        "injected_count": len(injected),
        "detectors": report,
        "selected_default_strategy": best_detector,
    }
