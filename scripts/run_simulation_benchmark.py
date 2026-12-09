"""Runs multi-seed Digital Twin policy comparison across all 5 replenishment policies."""

import json
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

import numpy as np

from apps.api.routers.optimization import SimulationRunRequest, execute_simulation_for_org
from packages.data_pipeline.demo_generator import ensure_demo_organization_seeded
from packages.domain.db import Base, SessionLocal, engine


def _run_regime(db, org_id: str, budget_per_cycle: int, seeds: list[int]) -> dict:
    runs = []
    for sd in seeds:
        res = execute_simulation_for_org(
            db,
            org_id,
            SimulationRunRequest(
                name=f"Benchmark budget={budget_per_cycle} seed={sd}",
                horizon_days=30,
                random_seed=sd,
                budget_per_cycle=Decimal(str(budget_per_cycle)),
                lead_time_jitter_prob=0.15,
            ),
            persist=False,
        )
        runs.append(
            {
                "seed": sd,
                "summary_table": res["summary_table"],
                "comparison_summary": res["comparison_summary"],
            }
        )

    agg: dict[str, dict[str, float]] = {}
    policies = [r["policy"] for r in runs[0]["summary_table"]]
    for p in policies:
        rows = [next(x for x in run["summary_table"] if x["policy"] == p) for run in runs]
        agg[p] = {
            "mean_stockout_rate": round(float(np.mean([r["stockout_rate"] for r in rows])), 4),
            "mean_fill_rate": round(float(np.mean([r["fill_rate"] for r in rows])), 4),
            "mean_holding_cost": round(float(np.mean([r["inventory_holding_cost"] for r in rows])), 2),
            "mean_waste_units": round(float(np.mean([r["waste_units"] for r in rows])), 2),
            "mean_total_operational_cost": round(float(np.mean([r["total_operational_cost"] for r in rows])), 2),
            "mean_estimated_gross_profit": round(float(np.mean([r["estimated_gross_profit"] for r in rows])), 2),
        }
    return {
        "budget_per_cycle": budget_per_cycle,
        "aggregated_by_policy": agg,
        "runs": runs,
    }


def main() -> None:
    Base.metadata.create_all(bind=engine)
    Path("experiments").mkdir(parents=True, exist_ok=True)
    seeds = [42, 101, 202]

    with SessionLocal() as db:
        seed_info = ensure_demo_organization_seeded(db, seed=42, history_days=180)
        org_id = seed_info["organization_id"]
        matched_regime = _run_regime(db, org_id, 45000000, seeds)
        tight_regime = _run_regime(db, org_id, 5000000, seeds)

    payload = {
        "generated_at_utc": datetime.now(UTC).isoformat(),
        "horizon_days": 30,
        "seeds": seeds,
        "lead_time_jitter_prob": 0.15,
        "budget_per_cycle": 45000000,
        "aggregated_by_policy": matched_regime["aggregated_by_policy"],
        "tight_budget_regime_5m_vnd": tight_regime["aggregated_by_policy"],
        "runs": matched_regime["runs"],
        "disclaimer": (
            "Results come from discrete daily simulation on synthetic demo data under stated assumptions. "
            "In matched_regime (45M VND/3d cycle), OR-Tools has realistic working capital for 72 SKU-stores; "
            "tight_budget_regime (5M VND/3d cycle) illustrates behavior under severe capital starvation."
        ),
    }
    out_path = Path("experiments/simulation_benchmark_results.json")
    out_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print(f"Saved simulation benchmark to {out_path}")
    for p, m in matched_regime["aggregated_by_policy"].items():
        print(f"  [45M] {p}: stockout={m['mean_stockout_rate']} fill={m['mean_fill_rate']} waste={m['mean_waste_units']} hold={m['mean_holding_cost']} profit={m['mean_estimated_gross_profit']}")


if __name__ == "__main__":
    main()
