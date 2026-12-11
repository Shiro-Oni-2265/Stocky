"""Runs official Kaggle M5 benchmark if CSVs are present, or M5-schema pipeline verification if absent."""

import argparse
import json
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

from packages.data_pipeline.m5_loader import check_m5_files_available, load_m5_subset
from packages.forecasting.backtest import run_rolling_origin_experiment


def _build_synthetic_m5_schema_panel(seed: int = 42) -> tuple[pd.DataFrame, dict[str, dict], set[date]]:
    """Generates an explicitly labeled synthetic M5-schema panel (3 stores x 12 SKUs x 180d)
    for hierarchical WRMSSE and m5_loader schema contract verification when official CSVs are absent.
    """
    rng = np.random.default_rng(seed)
    start = date(2026, 6, 1)
    stores = ["CA_1", "CA_2", "TX_1"]
    cats = ["FOODS", "HOBBIES", "HOUSEHOLD"]
    rows = []
    meta: dict[str, dict] = {}
    holidays = {start + timedelta(days=30), start + timedelta(days=90), start + timedelta(days=150)}

    for s_idx, sid in enumerate(stores):
        meta[sid] = {"store_code_idx": s_idx, "store_code": sid}
    for i in range(12):
        cat = cats[i % len(cats)]
        pid = f"{cat}_3_{i:03d}"
        price = round(2.5 + (i % 5) * 1.4, 2)
        meta[pid] = {
            "sku": pid,
            "name": pid,
            "category_code_idx": i % len(cats),
            "category_name": cat,
            "selling_price": price,
            "is_perishable": cat == "FOODS",
        }
        base_rate = 1.5 + (i % 4) * 1.8
        for sid in stores:
            s_mult = 1.0 + 0.15 * stores.index(sid)
            for d_off in range(180):
                cur = start + timedelta(days=d_off)
                weekend_boost = 1.25 if cur.weekday() >= 5 else 1.0
                promo = (d_off % 21) in (4, 5)
                lam = base_rate * s_mult * weekend_boost * (1.3 if promo else 1.0)
                if cat == "HOBBIES" and rng.random() < 0.45:
                    qty = 0.0
                else:
                    qty = float(rng.poisson(lam))
                rows.append(
                    {
                        "store_id": sid,
                        "product_id": pid,
                        "sales_date": cur,
                        "quantity": qty,
                        "unit_price": price * (0.9 if promo else 1.0),
                        "on_promotion": promo,
                        "was_stockout": False,
                    }
                )
    return pd.DataFrame(rows), meta, holidays


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--m5-dir", type=Path, default=Path("datasets/m5"))
    parser.add_argument("--output", type=Path, default=Path("experiments/m5_benchmark_results.json"))
    args = parser.parse_args()

    avail = check_m5_files_available(args.m5_dir)
    official_present = all(avail.values())

    if official_present:
        loaded = load_m5_subset(args.m5_dir, store_ids=("CA_1", "CA_2"), max_items=40, max_days=180)
        df = loaded["frame"].rename(columns={"item_id": "product_id"})
        df["on_promotion"] = False
        df["was_stockout"] = False
        cats = sorted(df["cat_id"].unique().tolist())
        stores = sorted(df["store_id"].unique().tolist())
        meta: dict[str, dict] = {}
        for idx, sid in enumerate(stores):
            meta[sid] = {"store_code_idx": idx, "store_code": sid}
        for r in df[["product_id", "cat_id", "unit_price"]].drop_duplicates("product_id").itertuples():
            meta[r.product_id] = {
                "sku": r.product_id,
                "name": r.product_id,
                "category_code_idx": cats.index(r.cat_id),
                "category_name": r.cat_id,
                "selling_price": float(r.unit_price),
                "is_perishable": r.cat_id == "FOODS",
            }
        holidays = set(df.loc[df["is_holiday"], "sales_date"].unique().tolist())
        profile = "m5_official_subset"
        is_synthetic = False
    else:
        df, meta, holidays = _build_synthetic_m5_schema_panel(seed=42)
        profile = "m5_schema_synthetic_verification_official_files_absent"
        is_synthetic = True

    res = run_rolling_origin_experiment(
        sales_df=df[["store_id", "product_id", "sales_date", "quantity", "unit_price", "on_promotion", "was_stockout"]],
        products_meta=meta,
        holiday_dates=holidays,
        promo_windows=[],
        horizon_days=28,
        random_seed=42,
        run_ablation=False,
        run_secondary_model=True,
    )

    payload = {
        "generated_at_utc": datetime.now(UTC).isoformat(),
        "m5_official_files_present": official_present,
        "m5_files_checked": avail,
        "dataset_profile": profile,
        "is_synthetic": is_synthetic,
        "rows": len(df),
        "horizon_days": 28,
        "metrics": res["metrics"],
        "wrmsse_breakdown": res["wrmsse_breakdown"],
        "cqr_offsets": res["cqr_offsets"],
        "passes_validation_gate": res["passes_validation_gate"],
        "note": (
            "Executed on official M5 Walmart CSV files."
            if official_present
            else "Official Kaggle M5 CSV files were not present in datasets/m5/; executed on synthetic M5-schema panel solely to verify hierarchical WRMSSE and multi-store backtesting."
        ),
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print(f"Saved M5 benchmark to {args.output} (official_present={official_present})")
    print(f"  LGB WRMSSE={res['wrmsse_breakdown']['wrmsse']} MAE={res['metrics']['lightgbm_quantile']['mae']} Cov80={res['metrics']['lightgbm_quantile']['coverage_80']}")


if __name__ == "__main__":
    main()
