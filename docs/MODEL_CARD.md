# Model Card: Stocky LightGBM Quantile Forecaster

## Model Details
- **Model Name:** `stocky_lgbm_quantile`
- **Algorithm:** Three independent `lightgbm.LGBMRegressor(objective="quantile")` models trained for $\alpha \in \{0.10, 0.50, 0.90\}$.
- **Intended Use:** SKU-store daily demand forecasting (1–28 days ahead) to drive safety stock, reorder points, and constrained purchasing optimization.
- **Training Data:** Chronological SKU-store daily sales histories (`SalesDaily`), calendar events, promotions, and selling prices.

## Out-of-Scope & Limitations
- Does not model cross-SKU substitution or cannibalization effects.
- Feature importance (gain / SHAP) measures predictive contribution, **not** causal effect.
- When `was_stockout` flags are missing in uploaded datasets, observed sales underestimate true unconstrained demand during stockouts.
- Cold-start (<14 observations) and intermittent (>70% zero days) SKUs are routed to explicit fallback estimators (`packages/forecasting/fallbacks.py`).
