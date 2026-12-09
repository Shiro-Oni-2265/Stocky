# Dataset Provenance & Synthetic Data Assumptions

## 1. Provenance Separation
Stocky enforces explicit separation between:
1. **Observed / Historical Data (`is_synthetic=False`)**: Uploaded retail CSV/XLSX records or authentic M5 historical sales (`data_source="m5_official"`).
2. **Synthetic Operational Data (`is_synthetic=True`)**: Generated deterministically for demo execution (`data_source="synthetic_demo_v1"`) or overlaid onto M5 where ERP operational fields are absent (`packages/data_pipeline/synthetic_ops.py`).
3. **Model Predictions & Estimates**: Probabilistic forecasts (`p10`, `p50`, `p90`), estimated holding costs, estimated lost sales opportunity, and simulated policy outcomes.

## 2. Public Benchmark Dataset (M5 Forecasting)
- **Source:** https://www.kaggle.com/competitions/m5-forecasting-accuracy/data
- **Reference:** https://github.com/Mcompetitions/M5-methods
- Raw M5 CSV files are **not** bundled or redistributed in this repository. Users may place `sales_train_validation.csv`, `calendar.csv`, and `sell_prices.csv` under `datasets/m5/` and load subsets via `packages/data_pipeline/m5_loader.py`.

## 3. Demo Dataset Assumptions (`seed=42`)
- **Scale:** 2 stores (`HCM-Q1`, `HCM-Q7`), 5 categories, 4 suppliers, 36 SKUs, 180 days of daily history.
- **Demand Regimes Covered:** Steady movers, weekend-seasonal items, promotional items, intermittent/slow-moving SKUs (>70% zero days), cold-start SKUs (7 days of history), dead stock, and perishable FEFO SKUs with expiring batches.
- **Censoring & Anomalies:** ~2.5% of steady-item days simulate stockout censoring (`was_stockout=True`); 8 explicit demand spikes/drops are injected in the recent window for anomaly detection evaluation.
