# Feature Engineering Specification

All features in `packages/forecasting/features.py` (`FEATURE_COLUMNS`) are computed for `(store_id, product_id, origin_date, horizon)` where `target_date = origin_date + horizon`.

| Feature | Window / Source | Leakage Safety |
|---|---|---|
| `horizon` | $h \in \{1..28\}$ | Known at prediction time |
| `lag_1`, `lag_7`, `lag_14`, `lag_28` | Observed $y$ at $t_0, t_0-6, t_0-13, t_0-27$ | Strictly $\le t_0$ |
| `roll_mean_7`, `roll_mean_14`, `roll_mean_28` | Trailing mean ending at $t_0$ | Strictly $\le t_0$ |
| `uncensored_roll_mean_28` | Trailing mean excluding `was_stockout=True` | Strictly $\le t_0$ |
| `roll_std_7`, `roll_std_28` | Trailing std ending at $t_0$ | Strictly $\le t_0$ |
| `roll_zero_rate_28` | Fraction of zero-sale days in last 28d | Strictly $\le t_0$ |
| `stockout_rate_28` | Fraction of stockout-flagged days in last 28d | Strictly $\le t_0$ |
| `trend_7_vs_28` | $(rm_7 + 0.1) / (rm_{28} + 0.1)$ | Strictly $\le t_0$ |
| `obs_count_28`, `total_obs_count` | History length up to $t_0$ | Strictly $\le t_0$ |
| `dow`, `dow_sin`, `dow_cos`, `month`, `is_weekend` | Target calendar date $t_0 + h$ | Deterministic calendar |
| `is_holiday`, `on_promo` | Known calendar/promotion schedule at $t_0 + h$ | Known scheduled metadata |
| `price`, `price_ratio_to_28d` | Last observed price at origin vs 28d mean | Future realized prices excluded; no assumed discount |
| `category_code_idx`, `store_code_idx`, `is_perishable` | Static entity metadata | Static attributes |

Training and inference now share these source rules, including zero observed prices. Store encodings come from store metadata rather than product metadata. Mutation regression covers all future sales fields (quantity, price, promotion and stockout), with full feature parity between training and inference.

Calendar and promotion schedules supplied to builders must be known at origin. The DB has no historical versions of these schedules or product attributes; this remains an explicit assumption for real imports. Observations missing from the history are not automatically evidence of zero demand.
