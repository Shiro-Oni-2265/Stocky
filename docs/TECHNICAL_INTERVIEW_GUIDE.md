# Technical Interview Guide: Stocky

## 1. Why Modular Monolith?
Retail intelligence shares transactional state (inventory snapshots, POs, forecasts, audit logs). A modular monolith avoids distributed RPC complexity and lets PO receiving run inside a single ACID transaction while preserving strict package boundaries (`packages/*`) and offloading heavy training via `workers/`.

## 2. Preventing Temporal Data Leakage in Forecasting
- **Trap:** Computing global scaling, centered rolling means, or lags across the full dataframe before splitting leaks future demand into past training origins.
- **Stocky's Solution:** `build_training_frame` explicitly subsets `sales_date <= origin_date` for every origin $t_0$ before computing lags (`lag_1..28`) and rolling statistics (`roll_mean_7..28`), while target features (`dow`, `is_holiday`, `on_promo`, `price`) come strictly from known schedule metadata at $t_0 + h$. Verified by `test_zero_temporal_leakage_mutation`.

## 3. Why Quantile LightGBM + Fallbacks?
Point forecasts (MAE/RMSE) ignore asymmetric stockout vs holding costs. Training $\alpha \in \{0.10, 0.50, 0.90\}$ provides empirical uncertainty for safety stock and stochastic optimization. Cold-start (<14 obs) and intermittent (>70% zeros) SKUs are handled explicitly via category priors and SBA-style smoothing rather than trusting overfit tree splits.

## 4. MILP Formulation & Independent Validation
OR-Tools `CBC` solves integer pack multiples ($q_i = p_i k_i$), MOQ ($q_i \ge m_i y_i$), supplier minimum spend, budget ($\sum c_i q_i \le B$), and capacity ($\sum v_i (\text{stock}_i + q_i) \le C$) simultaneously. Because floating-point solver tolerances can cause boundary rounding issues on currency, an independent `Decimal` validator (`packages/optimization/validator.py`) checks each feasible candidate. Invalid plans are rejected; orders are not trimmed while retaining a stale objective or optimal status.

## 5. AI Copilot Safety & Zero-API Resilience
LLMs never invent forecasts or order quantities and never see SQL/shell tools. All 13 tools validate arguments with Pydantic, scope by `organization_id`, enforce RBAC, wrap DB text as `<untrusted_data>`, and gate PO creation behind explicit HITL confirmation. When `LLM_PROVIDER=none`, `DeterministicFallbackProvider` routes queries to the same real tools.
