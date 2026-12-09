# Model evaluation after correctness remediation

Measured on 2026-12-09. Source: `experiments/ml_remediation_results.json`.

The earlier `ml_benchmark_results.json` is retained as a historical artifact; its training features included future realized price/promotion fields. It is superseded for current performance claims.

## Dataset and protocol

Fixed seed 42; data ends 2026-12-08; 11922 observed rows, 36 products and 2 stores over a 180-day calendar. The panel is not fully dense because of SKU launch/observation eligibility.

Input CSV SHA-256 (business keys, sorted): `537676f26073b1f331a14c4e9ca9466f80751faa3f40d7d2f195a07b621e1f92`.

Run `.venv\Scripts\python.exe scripts/run_ml_benchmark.py` from the repository root. It creates a fresh temporary SQLite DB, uses fixed dates, normalizes UUIDs to stable business keys, and records package versions. It does not train on the mutable development DB.

Training features use sales through origin only; observed future price/promotion/stockout fields are excluded. Price is carried forward from the last origin observation. Explicit calendar/promotion schedules are assumed known at origin. The schema has no historical metadata versions, so that assumption is not independently established for real imported data.

Training targets end by validation origin; validation targets end by first test origin. A 28-day minimum observation window precedes training. Insufficient histories fail before fitting. Early stopping and the unchanged 1.05 times best-baseline MAE promotion threshold use validation only. Test metrics do not promote models. Rejected models do not produce operational forecasts.

## Held-out forecast cases

| Horizon | Cases | LightGBM MAE | Seasonal naive MAE | MA14 MAE | WAPE | Coverage P10-P90 | MAE reduction vs seasonal |
|---|---:|---:|---:|---:|---:|---:|---:|
| 7d | 924 | 3.6222 | 4.3907 | 3.9164 | 0.2534 | 0.7857 | 17.5% |
| 14d | 1848 | 3.0314 | 4.4075 | 3.8354 | 0.2221 | 0.8128 | 31.22% |
| 28d | 3696 | 2.9918 | 4.3314 | 3.7367 | 0.2172 | 0.7787 | 30.93% |

## Validation decisions

| Horizon | Validation LightGBM MAE | Best validation baseline MAE | Gate passed | Test origins |
|---|---:|---:|---|---|
| 7d | 3.087 | 3.3831 | True | 2026-11-17, 2026-12-01 |
| 14d | 3.1546 | 4.0294 | True | 2026-11-10, 2026-11-24 |
| 28d | 2.5905 | 2.8843 | True | 2026-10-27, 2026-11-10 |

## Secondary model and ablation

28-day HistGradientBoosting MAE: 3.0229. LightGBM is not uniformly better across every quantile loss; compare the complete JSON.

| Ablation | MAE | WAPE |
|---|---:|---:|
| without_lag_rolling_features | 3.0214 | 0.2193 |
| without_calendar_promo_features | 3.2456 | 0.2356 |

## Limits

- Synthetic sales are not independent real-world validation or uncensored demand.
- Forecast cases are pooled equally; 28-day test windows overlap because origins remain 14 days apart. Case counts are not independent sample sizes and no statistical significance is claimed.
- Backtest rows require some history at origin and an observed target. Zero-history cold starts are excluded from these accuracy metrics; fallback behavior is covered separately by regression tests.
- MASE/RMSSE use pooled historical seasonal-difference scales, not official per-series M5 weighted RMSSE. Zero-denominator series require separate interpretation.
- Two test origins and one synthetic seed do not establish robustness across retailers or regime shifts.
- P10-P90 coverage remains below nominal 80% at 7 and 28 days. No coverage calibration or metric tuning was added to improve the reported result.
- The ablation removes named inputs; derived trend/count/stockout features and fallbacks remain. It is not a complete removal of all historical information.
- SHAP values describe associations, not causal effects.
