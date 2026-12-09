from pathlib import Path
from typing import Any

import pandas as pd


def check_m5_files_available(m5_dir: str | Path = "datasets/m5") -> dict[str, bool]:
    base = Path(m5_dir)
    return {
        "sales_train_validation.csv": (base / "sales_train_validation.csv").exists(),
        "calendar.csv": (base / "calendar.csv").exists(),
        "sell_prices.csv": (base / "sell_prices.csv").exists(),
    }


def load_m5_subset(
    m5_dir: str | Path = "datasets/m5",
    store_ids: tuple[str, ...] = ("CA_1",),
    max_items: int = 50,
    max_days: int = 180,
) -> dict[str, Any]:
    """Loads a representative subset of official M5 CSVs into long-format daily sales.

    Preserves authentic historical sales, prices, and calendar events without modifying them.
    """
    base = Path(m5_dir)
    avail = check_m5_files_available(base)
    missing = [k for k, v in avail.items() if not v]
    if missing:
        raise FileNotFoundError(
            f"Missing official M5 dataset files in {base}: {missing}. "
            "See datasets/README.md for Kaggle download instructions."
        )

    cal = pd.read_csv(base / "calendar.csv")
    sales = pd.read_csv(base / "sales_train_validation.csv")
    prices = pd.read_csv(base / "sell_prices.csv")

    sales = sales[sales["store_id"].isin(store_ids)].head(max_items).copy()
    day_cols = [c for c in sales.columns if c.startswith("d_")]
    if max_days and len(day_cols) > max_days:
        day_cols = day_cols[-max_days:]

    id_cols = ["id", "item_id", "dept_id", "cat_id", "store_id", "state_id"]
    melted = sales[id_cols + day_cols].melt(
        id_vars=id_cols,
        value_vars=day_cols,
        var_name="d",
        value_name="quantity",
    )
    merged = melted.merge(
        cal[["d", "date", "wm_yr_wk", "event_name_1", "event_type_1"]],
        on="d",
        how="left",
    )
    merged = merged.merge(
        prices[["store_id", "item_id", "wm_yr_wk", "sell_price"]],
        on=["store_id", "item_id", "wm_yr_wk"],
        how="left",
    )
    merged["sales_date"] = pd.to_datetime(merged["date"]).dt.date
    merged["is_holiday"] = merged["event_name_1"].notna()
    merged["unit_price"] = merged["sell_price"].fillna(merged["sell_price"].median())
    merged["is_synthetic"] = False
    merged["data_source"] = "m5_official"

    return {
        "rows": len(merged),
        "items": merged["item_id"].nunique(),
        "stores": merged["store_id"].unique().tolist(),
        "frame": merged,
    }
