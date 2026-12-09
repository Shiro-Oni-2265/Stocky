# ADR-005: Discrete Daily Digital Twin Simulator

- **Status:** Accepted
- **Date:** 2026-12-09

## Context
Low forecast MAE does not automatically translate into lower stockouts or lower total cost under lead times, MOQs, and budget limits.

## Decision
Build a daily time-stepped discrete simulator (`packages/simulation`) enforcing strict daily inventory conservation, FEFO batch depletion/expiration, exact pipeline arrival at `t + lead_time`, and reproducible random seeds across 5 policies (`fixed_threshold`, `historical_avg`, `seasonal_naive_rop`, `stocky_ml_rop`, `stocky_ml_opt`).

## Consequences
- **Positive:** Fair apples-to-apples policy evaluation across identical demand traces; surfaces trade-offs between service level, holding cost, and waste.
- **Negative:** Simulated results depend on operational assumptions (holding rate, shortage penalty), which are exposed and documented transparently.
