"""Runs reproducible rolling-origin ML forecasting benchmark on the seeded demo dataset."""

import argparse
import hashlib
import json
import platform
from datetime import UTC, date, datetime
from importlib.metadata import version
from pathlib import Path
from tempfile import TemporaryDirectory

from sqlalchemy.orm import Session

from apps.api.routers.forecasting import _load_forecasting_inputs
from packages.data_pipeline.demo_generator import ensure_demo_organization_seeded
from packages.domain.db import Base, create_db_engine
from packages.forecasting.backtest import run_rolling_origin_experiment


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--end-date", type=date.fromisoformat, default=date(2026, 12, 8))
    parser.add_argument("--output", type=Path, default=Path("experiments/ml_remediation_results.json"))
    parser.add_argument("--tune", action="store_true", help="Enable Optuna validation hyperparameter tuning for 28d.")
    args = parser.parse_args()
    # Never reuse a mutable app DB or already-seeded profile for evaluation.
    with TemporaryDirectory(prefix="stocky-ml-") as directory:
        benchmark_engine = create_db_engine(f"sqlite:///{Path(directory) / 'benchmark.db'}")
        try:
            Base.metadata.create_all(bind=benchmark_engine)
            with Session(benchmark_engine) as db:
                seed_info = ensure_demo_organization_seeded(
                    db, seed=42, history_days=180, end_date=args.end_date,
                )
                sales_df, meta, holidays, promos, stores, prods = _load_forecasting_inputs(db, seed_info["organization_id"])
        finally:
            benchmark_engine.dispose()

    # Stable business keys remove generated UUIDs from row order and fingerprint.
    store_codes = {sid: values[1] for sid, values in stores.items()}
    product_codes = {p.id: p.sku for p in prods}
    sales_df["store_id"] = sales_df["store_id"].map(store_codes)
    sales_df["product_id"] = sales_df["product_id"].map(product_codes)
    meta = {product_codes.get(key, store_codes.get(key, key)): value for key, value in meta.items()}
    promos = [(start, end, product_codes.get(pid), store_codes.get(sid)) for start, end, pid, sid in promos]
    sales_df = sales_df.sort_values(["store_id", "product_id", "sales_date"]).reset_index(drop=True)
    # Assign deterministic categorical encodings independent of DB insertion order.
    categories = sorted({meta[sku]["category_name"] for sku in product_codes.values()})
    for sku in product_codes.values():
        meta[sku]["category_code_idx"] = categories.index(meta[sku]["category_name"])
    for index, code in enumerate(sorted(store_codes.values())):
        meta[code]["store_code_idx"] = index
    data_hash = hashlib.sha256(sales_df.to_csv(index=False).encode("utf-8")).hexdigest()

    horizon_results = {}
    for h in (7, 14, 28):
        res = run_rolling_origin_experiment(
            sales_df=sales_df,
            products_meta=meta,
            holiday_dates=holidays,
            promo_windows=promos,
            horizon_days=h,
            random_seed=42,
            run_ablation=(h == 28),
            run_secondary_model=(h == 28),
            tune_hyperparameters=(args.tune and h == 28),
            n_tuning_trials=8,
        )
        horizon_results[f"{h}d"] = {
            "metrics": res["metrics"],
            "cqr_offsets": res.get("cqr_offsets", {}),
            "wrmsse_breakdown": res.get("wrmsse_breakdown", {}),
            "tuning": res.get("tuning"),
            "mae_vs_seasonal_naive_pct": res["mae_vs_seasonal_naive_pct"],
            "passes_validation_gate": res["passes_validation_gate"],
            "promotion_gate_source": res["promotion_gate_source"],
            "validation_metrics": res["validation_metrics"],
            "training_duration_sec": res["training_duration_sec"],
            "splits": res["splits"],
            "segmented_metrics": res["segmented_metrics"] if h == 28 else {},
            "ablation": res["ablation"] if h == 28 else {},
            "feature_importance": res["feature_importance"][:12] if h == 28 else [],
            "error_analysis_worst_skus": res["error_analysis_worst_skus"] if h == 28 else [],
        }

    payload = {
        "generated_at_utc": datetime.now(UTC).isoformat(),
        "dataset_profile": "demo_synthetic_36_skus_2_stores_180_days",
        "random_seed": 42,
        "data_end_date": args.end_date.isoformat(),
        "data_sha256": data_hash,
        "data_rows": len(sales_df),
        "environment": {"python": platform.python_version(), "platform": platform.platform(),
                        "packages": {name: version(name) for name in ("numpy", "pandas", "lightgbm", "scikit-learn", "ortools")}},
        "limitations": ["Synthetic recorded sales, not uncensored real demand.",
                        "Promotion/calendar schedules are assumed known at origin; historical schedule versions are unavailable.",
                        "Test origins remain 14 days apart; 28-day windows overlap and are not independent samples."],
        "horizons": horizon_results,
    }
    out_path = args.output
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print(f"Saved ML benchmark to {out_path}")
    for hkey, hval in horizon_results.items():
        print(
            f"  {hkey}: LGB MAE={hval['metrics']['lightgbm_quantile']['mae']} "
            f"vs SeasonalNaive MAE={hval['metrics']['seasonal_naive']['mae']} "
            f"(improvement={hval['mae_vs_seasonal_naive_pct']}%)"
        )


if __name__ == "__main__":
    main()
