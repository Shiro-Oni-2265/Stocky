from typing import Any

from packages.simulation.policies import make_policy_fn
from packages.simulation.simulator import SimSKUConfig, SimulationConfig, run_daily_simulation

POLICY_ORDER = [
    "fixed_threshold",
    "historical_avg",
    "seasonal_naive_rop",
    "stocky_ml_rop",
    "stocky_ml_opt",
]


def compare_all_policies(
    sku_configs: list[SimSKUConfig],
    demand_matrix: dict[str, list[float]],
    historical_stats: dict[str, dict[str, float]],
    sim_config: SimulationConfig,
    ml_forecasts_daily: dict[str, list[float]] | None = None,
    ml_p90_daily: dict[str, list[float]] | None = None,
    policies: list[str] | None = None,
) -> dict[str, Any]:
    """Evaluates all selected inventory replenishment policies on identical initial conditions and demand traces."""
    target_policies = policies or POLICY_ORDER
    results_by_policy: dict[str, Any] = {}
    summary_table: list[dict[str, Any]] = []

    for pname in target_policies:
        pfn = make_policy_fn(pname, historical_stats, ml_forecasts_daily, ml_p90_daily)
        res = run_daily_simulation(sku_configs, demand_matrix, pfn, sim_config)
        results_by_policy[pname] = res
        summary_table.append({"policy": pname, **res["metrics"]})

    # Honest relative comparison vs fixed_threshold baseline
    baseline = next((r for r in summary_table if r["policy"] == "fixed_threshold"), summary_table[0])
    opt_row = next((r for r in summary_table if r["policy"] == "stocky_ml_opt"), summary_table[-1])

    def _pct_reduction(base_val: float, new_val: float) -> float:
        if base_val <= 1e-9:
            return 0.0
        return round(((base_val - new_val) / base_val) * 100.0, 2)

    comparison_summary = {
        "baseline_policy": baseline["policy"],
        "candidate_policy": opt_row["policy"],
        "stockout_rate_reduction_pct": _pct_reduction(baseline["stockout_rate"], opt_row["stockout_rate"]),
        "holding_cost_reduction_pct": _pct_reduction(
            baseline["inventory_holding_cost"], opt_row["inventory_holding_cost"]
        ),
        "waste_units_reduction_pct": _pct_reduction(baseline["waste_units"], opt_row["waste_units"]),
        "total_cost_reduction_pct": _pct_reduction(
            baseline["total_operational_cost"], opt_row["total_operational_cost"]
        ),
        "simulation_disclaimer": "Results reflect controlled simulation assumptions and synthetic/historical demand replay, not guaranteed real-world savings.",
    }

    return {
        "horizon_days": sim_config.horizon_days,
        "random_seed": sim_config.random_seed,
        "sku_count": len(sku_configs),
        "summary_table": summary_table,
        "comparison_summary": comparison_summary,
        "trajectories": {pname: res["trajectory"] for pname, res in results_by_policy.items()},
    }
