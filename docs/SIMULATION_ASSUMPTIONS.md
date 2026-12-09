# Digital Twin Simulation Assumptions

## 1. Discrete Daily Time-Step Mechanics
Each simulated day $t \in \{0, \dots, H-1\}$ executes in strict order:
1. **Arrivals:** Pipeline orders with `arrival_day <= t` arrive and enter FEFO batches (`days_left = shelf_life_days` if perishable).
2. **Demand Depletion (FEFO):** Already-expired opening batches are discarded before serving demand. Daily demand $D_{i,t}$ is served from batches sorted by lowest `days_left`. Shortfall is recorded as lost sales (`allow_backorders=False`) or backordered (`allow_backorders=True`). Carried backorders are not counted again as new demand.
3. **Aging & Expiration:** Remaining perishable batches decrement `days_left`; batches with `days_left <= 0` expire and are logged as `waste_units`.
4. **Conservation Invariant:** Every SKU-day checks $\text{Start} + \text{Received} - \text{Sold} - \text{Expired} = \text{End} \ge 0$ against independently captured opening stock. Provided batch totals must match the snapshot; inconsistent inputs are rejected.
5. **Replenishment Decision:** Policy inspects end-of-day `(on_hand, incoming)` and schedules new arrivals at $t + \text{lead\_time} + \text{jitter}$.

## 2. Evaluated Policies
1. `fixed_threshold`: Reorder to $2 \times \text{threshold}$ when inventory position $\le \text{threshold}$.
2. `historical_avg`: Statistical ROP using trailing mean/std demand.
3. `seasonal_naive_rop`: ROP using trailing 7-day seasonal mean.
4. `stocky_ml_rop`: ROP using ML P50 mean and $(P90 - P50)$ uncertainty buffer.
5. `stocky_ml_opt`: Periodic OR-Tools MILP constrained by cycle budget and warehouse capacity.

## 3. Disclaimer
Simulated operational metrics depend on configured holding rates, cycle budgets, and demand replay traces and do **not** represent guaranteed real-world savings.

The API replays dated recorded sales from a historical window against **current** inventory and batch ages. This is a controlled scenario, not reconstruction of historical inventory or a causal savings estimate. Forecasts are eligible only if both their origin and creation time precede the replay window, with exact target-date matching. Missing forecasts use prior-history baselines; policies bearing `ml` in their names may therefore use a baseline. Missing prior history uses zero, explicitly disclosed in returned `scenario_assumptions`; missing calendar observations are assumed zero recorded sales.

Policies receive a copied observed demand prefix only. Lead-time jitter is keyed by seed/SKU/day so a common shock does not change merely because another policy orders different items. Only the optimization policy enforces purchasing budget and capacity; other policies remain unconstrained comparators. Current pre-existing incoming/reserved stock is not modeled in the scenario kernel. Initial backorders default to zero. Filled-later demand contributes eventual fulfillment; fill rate with backorders is not immediate same-day service rate.

Historical simulation benchmark artifacts predate these fixes and are retained for traceability. Their savings figures are withdrawn pending a new benchmark with reconciled opening inventory and disclosed assumptions.
