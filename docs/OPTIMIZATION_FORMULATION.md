# Optimization Formulation: Constrained Purchasing MILP

## 1. Decision Flow

```mermaid
flowchart LR
    FC["Forecasts (P10/P50/P90)"] --> Input["Build OptimizationItemInput"]
    INV["On-Hand / Reserved / Incoming"] --> Input
    Input --> MILP["Google OR-Tools CBC MILP"]
    MILP --> Val["Independent Validator (Decimal + MOQ + Pack + Cap + Supplier Minimum)"]
    Val -->|Passed| Rec["InventoryRecommendation + Explanations"]
    Val -->|Infeasible| Diag["Explicit Infeasibility Diagnostics"]
```

## 2. Mathematical Formulation
For each SKU-store $i \in \mathcal{I}$ with pack size $p_i$, MOQ $m_i$, unit cost $c_i$, selling price $r_i$, and inventory position $\text{IP}_i = \text{OnHand}_i + \text{Incoming}_i - \text{Reserved}_i$:

- **Decision variables:**
  - $k_i \in \mathbb{Z}_{\ge 0}$: number of packs ordered ($q_i = p_i k_i$).
  - $y_i \in \{0, 1\}$: binary order indicator.
  - $s_{i,\omega} \ge 0, e_{i,\omega} \ge 0$: shortage and ending inventory under demand scenario $\omega \in \Omega$ ($\Omega = \{P50\}$ in deterministic mode; $\Omega = \{(P10, 0.2), (P50, 0.6), (P90, 0.2)\}$ in stochastic mode).

- **Hard Constraints:**
  1. **MOQ & Linking:** $q_i \ge m_i y_i$ and $q_i \le M_i y_i$.
  2. **Pack Size Integrality:** $q_i = p_i k_i, k_i \in \mathbb{Z}_{\ge 0}$.
  3. **Purchasing Budget:** $\sum_{i \in \mathcal{I}} c_i q_i \le B$.
  4. **Warehouse Capacity:** $\sum_{i \in \mathcal{I}} (\text{OnHand}_i + \text{Incoming}_i + q_i) v_i \le C$.
  5. **Inventory Balance:** $e_{i,\omega} - s_{i,\omega} = \text{IP}_i + q_i - D_{i,\omega}$.
  6. **Supplier PO Minimum:** For each `(store_id, supplier_id)`, either no lines are ordered or their combined exact cost is at least the supplier minimum order value. Lines across stores do not share a PO minimum.

The linking bound $M_i$ comes from available budget and warehouse capacity, not a demand heuristic. A supplier minimum can make orders above forecast demand economically preferable; zero-demand lines are not arbitrarily excluded from the feasible set.

- **Objective (No Double Counting):**
  Minimize expected shortage margin penalty + horizon holding cost + perishable waste penalty + fixed ordering friction:
  $$\min \sum_{i \in \mathcal{I}} \left[ \sum_{\omega} \pi_\omega \left( \lambda_{\text{SL}} \max(r_i - c_i, 0.3 c_i) s_{i,\omega} + h_i e_{i,\omega} + w_i \text{waste}_{i,\omega} \right) + F_{\text{order}} y_i \right]$$

## 3. Independent Validation
Every feasible solver candidate passes `packages/optimization/validator.py` using Python `Decimal` arithmetic before persisting or returning to clients, including direct solver calls from simulation. Invalid candidates release no orders, objective or recommendations. There is no post-solver budget trimming that could misreport the objective or violate a supplier minimum. Invalid keys, boolean quantities, duplicate inputs and malformed/nonfinite input values are rejected.

Only CBC `INFEASIBLE` proves infeasibility. A stopped search with no feasible incumbent is `unknown`; solver errors have distinct non-actionable statuses. A feasible incumbent retains its feasible/optimal status only after independent validation. Financial API budgets are bounded to 14 digits and 2 decimal places; invalid persisted optimizer inputs produce an actionable HTTP409.

Lead time and service-level target remain modeling inputs/penalty parameters; this aggregate horizon MILP is not a time-indexed receipt model or a hard probabilistic service-level guarantee. P10/P50/P90 scenario weights are a declared heuristic, not fitted joint demand probabilities. Summed daily quantiles are not exact quantiles of total demand.
