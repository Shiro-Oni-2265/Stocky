# ADR-004: Constrained MILP Optimization with Independent Validation

- **Status:** Accepted
- **Date:** 2026-12-09

## Context
Heuristic reorder rules fail when retailers face simultaneous budget caps, warehouse capacity limits, Minimum Order Quantities (MOQ), integer pack sizes, and heterogeneous supplier lead times.

## Decision
Formulate purchasing decisions as a Mixed-Integer Linear Program (MILP) using **Google OR-Tools (`CBC`)**, supporting both deterministic (P50) and scenario-based stochastic (P10/P50/P90 weighted) modes. Run an independent post-solver verifier (`packages/optimization/validator.py`) using `Decimal` arithmetic on every solution before returning it. Never silently relax hard constraints; return structured infeasibility diagnostics if no feasible solution exists.

## Consequences
- **Positive:** Exact respect for MOQ, pack size multiples, budget, and capacity; mathematically auditable objective without double-counting holding vs purchasing costs.
- **Negative:** Worst-case MILP solve time grows with binary indicator variables; mitigated with a deterministic solver time limit and pre-filtering of non-orderable excess SKUs when needed.
