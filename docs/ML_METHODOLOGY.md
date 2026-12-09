# Machine Learning Methodology

## 1. Problem Formulation
Predict daily unit demand $y_{i, s, t+h}$ at the SKU-store level $(i, s)$ for forecast horizons $h \in \{1, \dots, 28\}$ days ahead, generating non-negative, monotonically ordered conditional quantiles $(\hat{q}_{0.10}, \hat{q}_{0.50}, \hat{q}_{0.90})$.

## 2. Training & Inference Pipelines

```mermaid
flowchart LR
    Sales["SalesDaily <= origin_date"] --> Feat["Causal Feature Builder"]
    Meta["Known Future Calendar / Promo / Price"] --> Feat
    Feat --> Split["Chronological Train / Val / Test Split"]
    Split --> LGBM["LightGBM Quantile (alpha=0.10, 0.50, 0.90)"]
    LGBM --> ValGate["Baseline Validation Gate (vs Naive / Seasonal / MA)"]
    ValGate -->|Pass| MLflow["MLflow + Joblib Artifact + ModelVersion"]
```

```mermaid
flowchart LR
    Latest["Latest Sales <= today"] --> InfFeat["Inference Feature Frame (h=1..28)"]
    Artifact["Active ModelVersion Artifact"] --> Predict["Quantile Prediction"]
    InfFeat --> Predict
    Predict --> Fallbacks["Cold-Start / Intermittent / OOD Fallbacks"]
    Fallbacks --> Clamp["Enforce 0 <= P10 <= P50 <= P90"]
    Clamp --> DB[("Forecasts Table")]
```

## 3. Multi-Horizon Strategy & Temporal Leakage Prevention
Stocky uses a **direct, horizon-conditioned global model** rather than recursive one-step-ahead forecasting. Horizon $h$ is an explicit input feature, eliminating recursive error compounding across 28 days. All lag and rolling window features are computed strictly from `sales_date <= origin_date` (`tests/ml/test_forecasting.py::test_zero_temporal_leakage_mutation`).

After remediation, training also excludes future realized sale price and promotion flags. Both builders carry forward the last origin-observed price; promotion features use explicitly supplied schedules only. Schedule/product metadata versions are not recorded, so their origin-time availability remains a caller/data-provenance assumption.

Training labels end by validation origin, and validation labels end by first test origin. Insufficient history raises an error instead of inventing a training split. The unchanged promotion tolerance (LightGBM MAE <= 1.05 times best baseline MAE) is computed on validation, with validation metrics retained in the model registry. Test metrics do not select or promote models; rejected models do not generate operational forecasts. The two test origins remain 14 days apart; 28-day target windows overlap. See `MODEL_EVALUATION.md` for actual results and cohort limitations.

## 4. Fallback Policies & Stockout Censoring
- **Cold-start (`total_obs_count < 14`)**: Blends available observations with category-level median prior and widens P10/P90 uncertainty (`fallback_reason="cold_start"`).
- **Intermittent demand (`roll_zero_rate_28 >= 0.70`)**: Applies Syntetos-Boylan style smoothed mean with zero P10 and widened P90 (`fallback_reason="intermittent_demand"`).
- **Out-of-distribution (`price_ratio` outside `[0.3, 3.0]` or NaN)**: Reverts to 28-day rolling mean center with widened interval (`fallback_reason="out_of_distribution"`).
- **Stockout censoring**: When `was_stockout=True` is recorded, `uncensored_roll_mean_28` excludes censored days so depressed observed sales do not permanently drag down demand estimates. When stockout flags are absent, observed sales remain a lower bound on true unconstrained demand.
