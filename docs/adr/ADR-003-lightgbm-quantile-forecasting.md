# ADR-003: Leakage-Free Multi-Horizon LightGBM Quantile Forecasting

- **Status:** Accepted
- **Date:** 2026-12-09

## Context
Retailers need 7-, 14-, and 28-day demand forecasts with uncertainty bounds (P10, P50, P90) on CPU hardware, including cold-start and intermittent SKUs.

## Decision
Use a **direct/horizon-conditioned global LightGBM Quantile Regressor** (`alpha=0.10, 0.50, 0.90`) trained on `(store_id, product_id, origin_date, horizon)` rows where all lag and rolling features are strictly computed from sales `<= origin_date`, paired with explicit cold-start and intermittent-demand fallbacks and monotonic quantile clamping (`0 <= P10 <= P50 <= P90`). Compare against Last-Value Naive, Seasonal Naive (7d), and Moving Average (14d).

## Consequences
- **Positive:** Fast CPU training and inference, handles cross-SKU patterns, avoids recursive error accumulation across 28 days, provides empirical uncertainty intervals for optimization safety stock.
- **Negative:** Requires careful origin-date feature alignment; verified with an automated future-mutation leakage test.
