import time
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from typing import Any

from ortools.linear_solver import pywraplp


@dataclass
class OptimizationItemInput:
    store_id: str
    store_code: str
    product_id: str
    sku: str
    product_name: str
    supplier_id: str | None
    supplier_name: str | None
    on_hand_qty: int
    reserved_qty: int
    incoming_qty: int
    unit_cost: Decimal
    selling_price: Decimal
    lead_time_days: int
    min_order_qty: int
    order_pack_size: int
    expected_demand_p10: float
    expected_demand_p50: float
    expected_demand_p90: float
    is_perishable: bool = False
    shelf_life_days: int | None = None
    unit_volume: float = 1.0
    supplier_min_order_value: Decimal = Decimal("0.00")


@dataclass
class OptimizationRequestConfig:
    budget_limit: Decimal
    warehouse_capacity_units: int
    horizon_days: int = 14
    service_level_target: float = 0.95
    holding_cost_rate_annual: float = 0.20
    mode: str = "deterministic"  # "deterministic" | "stochastic"
    solver_time_limit_ms: int = 4000
    fixed_order_cost: float = 15000.0
    reference_date: date = field(default_factory=date.today)


def solve_purchasing_plan(
    items: list[OptimizationItemInput],
    config: OptimizationRequestConfig,
) -> dict[str, Any]:
    """Solves constrained purchasing optimization using Google OR-Tools CBC MILP.

    Never relaxes hard constraints silently; returns explicit infeasibility diagnostics if unsolvable.
    """
    t0 = time.perf_counter()
    from packages.optimization.validator import validate_optimization_inputs

    validate_optimization_inputs(items, config)

    def validated_result(result: dict[str, Any]) -> dict[str, Any]:
        # Local import keeps the independent validator separate without an import cycle.
        from packages.optimization.validator import validate_solution

        validation = validate_solution(items, config, result["orders"])
        result["validation"] = validation
        if not validation["passed"]:
            result.update(
                status="validation_failed",
                orders={},
                objective_value=None,
                total_allocated_cost=Decimal("0.00"),
                total_post_order_volume=round(
                    sum((it.on_hand_qty + it.incoming_qty) * it.unit_volume for it in items), 2
                ),
                diagnostics=validation["violations"],
                explanation="Independent hard-constraint validation failed; no orders were released.",
            )
        return result

    if not items:
        return validated_result({
            "status": "optimal",
            "mode": config.mode,
            "solve_time_ms": 0.0,
            "objective_value": 0.0,
            "total_allocated_cost": Decimal("0.00"),
            "total_post_order_volume": 0.0,
            "orders": {},
            "diagnostics": [],
            "explanation": "No active SKU-store records available to optimize.",
        })

    baseline_volume = sum((it.on_hand_qty + it.incoming_qty) * it.unit_volume for it in items)
    if baseline_volume > config.warehouse_capacity_units + 1e-6:
        return {
            "status": "infeasible",
            "mode": config.mode,
            "solve_time_ms": round((time.perf_counter() - t0) * 1000, 2),
            "objective_value": None,
            "total_allocated_cost": Decimal("0.00"),
            "total_post_order_volume": round(baseline_volume, 2),
            "orders": {},
            "diagnostics": [
                f"Existing + incoming inventory volume ({baseline_volume:.1f}) already exceeds warehouse capacity ({config.warehouse_capacity_units})."
            ],
            "explanation": (
                "Warehouse capacity constraint is violated by existing stock before placing any new orders. "
                "Increase warehouse capacity or clear excess/slow-moving inventory before ordering."
            ),
        }

    solver = pywraplp.Solver.CreateSolver("CBC")
    if solver is None:
        raise RuntimeError("Google OR-Tools CBC solver is unavailable in this environment.")
    solver.SetTimeLimit(config.solver_time_limit_ms)

    # Scenario definitions
    if config.mode == "stochastic":
        scenarios = [("p10", 0.20), ("p50", 0.60), ("p90", 0.20)]
    else:
        scenarios = [("p50", 1.00)]

    # Service-level penalty multiplier: higher target service level increases shortage penalty
    sl_multiplier = 1.0 + max(0.0, (config.service_level_target - 0.85) * 20.0)
    horizon_holding_frac = config.holding_cost_rate_annual * (config.horizon_days / 365.0)

    k_vars: dict[int, Any] = {}
    y_vars: dict[int, Any] = {}
    q_exprs: dict[int, Any] = {}

    budget_terms = []
    capacity_terms = []
    objective_terms = []
    remaining_volume = max(
        Decimal("0"), Decimal(config.warehouse_capacity_units) - sum(
            (Decimal(it.on_hand_qty + it.incoming_qty) * Decimal(str(it.unit_volume)) for it in items),
            Decimal("0"),
        )
    )

    for idx, it in enumerate(items):
        pack = max(1, it.order_pack_size)
        moq = max(1, it.min_order_qty)
        inv_pos = it.on_hand_qty + it.incoming_qty - it.reserved_qty
        unit_cost_f = float(it.unit_cost)
        unit_price_f = float(it.selling_price)
        margin_f = max(unit_price_f - unit_cost_f, unit_cost_f * 0.30, 1.0)
        shortage_penalty = margin_f * sl_multiplier
        holding_penalty = max(0.01, unit_cost_f * horizon_holding_frac)

        # Only hard resources bound quantity. Demand-based bounds can exclude
        # beneficial orders needed to meet a supplier minimum, including a
        # zero-demand filler line. Positive volume supplies a finite bound even
        # for free items; Decimal arithmetic avoids understating budget bounds.
        cap_packs = int(remaining_volume / (Decimal(str(it.unit_volume)) * pack))
        max_packs = cap_packs
        if it.unit_cost > 0:
            max_packs = min(max_packs, int(config.budget_limit / (it.unit_cost * pack)))

        k_i = solver.IntVar(0, max(0, max_packs), f"k_{idx}")
        y_i = solver.BoolVar(f"y_{idx}")
        q_i = pack * k_i

        # MOQ constraint: if y_i == 1 -> q_i >= moq; if y_i == 0 -> q_i == 0
        solver.Add(q_i >= moq * y_i)
        solver.Add(q_i <= (max(max_packs, 0) * pack) * y_i)

        k_vars[idx] = k_i
        y_vars[idx] = y_i
        q_exprs[idx] = q_i

        budget_terms.append(unit_cost_f * q_i)
        capacity_terms.append((it.on_hand_qty + it.incoming_qty + q_i) * it.unit_volume)

        # Tiny tie-break cost for ordering when unnecessary + fixed order friction
        objective_terms.append(config.fixed_order_cost * y_i)
        objective_terms.append(0.001 * unit_cost_f * q_i)

        for s_name, s_prob in scenarios:
            if s_name == "p10":
                demand_s = max(0.0, it.expected_demand_p10)
            elif s_name == "p90":
                demand_s = max(0.0, it.expected_demand_p90)
            else:
                demand_s = max(0.0, it.expected_demand_p50)

            shortage_s = solver.NumVar(0.0, solver.infinity(), f"short_{idx}_{s_name}")
            end_inv_s = solver.NumVar(0.0, solver.infinity(), f"end_{idx}_{s_name}")
            solver.Add(end_inv_s - shortage_s == inv_pos + q_i - demand_s)

            objective_terms.append(s_prob * (shortage_penalty * shortage_s + holding_penalty * end_inv_s))

            if it.is_perishable and it.shelf_life_days and it.shelf_life_days < config.horizon_days * 2:
                daily_d = demand_s / max(config.horizon_days, 1)
                sellable_cap = daily_d * it.shelf_life_days
                waste_s = solver.NumVar(0.0, solver.infinity(), f"waste_{idx}_{s_name}")
                solver.Add(waste_s >= inv_pos + q_i - sellable_cap)
                waste_penalty = max(1.0, unit_cost_f * 0.90)
                objective_terms.append(s_prob * waste_penalty * waste_s)

    # POs are grouped by store and supplier. An active supplier order must meet
    # its minimum across all its SKU lines; separate stores cannot subsidize it.
    supplier_groups: dict[tuple[str, str], list[int]] = {}
    for idx, it in enumerate(items):
        if it.supplier_id is not None:
            supplier_groups.setdefault((it.store_id, it.supplier_id), []).append(idx)
    for group_idx, indices in enumerate(supplier_groups.values()):
        minimum = max(items[idx].supplier_min_order_value for idx in indices)
        if minimum <= 0:
            continue
        active = solver.BoolVar(f"supplier_active_{group_idx}")
        for idx in indices:
            solver.Add(y_vars[idx] <= active)
        solver.Add(active <= solver.Sum([y_vars[idx] for idx in indices]))
        spend = solver.Sum([float(items[idx].unit_cost) * q_exprs[idx] for idx in indices])
        solver.Add(spend >= float(minimum) * active)

    # Hard Budget Constraint
    solver.Add(solver.Sum(budget_terms) <= float(config.budget_limit) + 1e-6)
    # Hard Warehouse Capacity Constraint
    solver.Add(solver.Sum(capacity_terms) <= float(config.warehouse_capacity_units) + 1e-6)

    solver.Minimize(solver.Sum(objective_terms))
    status_code = solver.Solve()
    solve_ms = round((time.perf_counter() - t0) * 1000.0, 2)

    if status_code not in (pywraplp.Solver.OPTIMAL, pywraplp.Solver.FEASIBLE):
        outcomes = {
            pywraplp.Solver.INFEASIBLE: (
                "infeasible", "Solver proved that no purchasing plan satisfies the hard constraints."
            ),
            pywraplp.Solver.NOT_SOLVED: (
                "unknown", "Solver stopped without a feasible incumbent; feasibility is undetermined."
            ),
            pywraplp.Solver.ABNORMAL: (
                "solver_error", "Solver reported an abnormal termination; no purchasing plan was released."
            ),
            pywraplp.Solver.UNBOUNDED: (
                "unbounded", "Solver reported an unbounded model; no purchasing plan was released."
            ),
            pywraplp.Solver.MODEL_INVALID: (
                "model_invalid", "Solver rejected the model; no purchasing plan was released."
            ),
        }
        status_label, explanation = outcomes.get(
            status_code, ("unknown", "Solver returned an unknown status; no purchasing plan was released.")
        )
        return {
            "status": status_label,
            "mode": config.mode,
            "solve_time_ms": solve_ms,
            "objective_value": None,
            "total_allocated_cost": Decimal("0.00"),
            "total_post_order_volume": round(baseline_volume, 2),
            "orders": {},
            "diagnostics": [
                f"OR-Tools CBC returned status={status_code} ({status_label})."
            ],
            "explanation": explanation,
        }

    orders: dict[tuple[str, str], int] = {}
    total_cost_dec = Decimal("0.00")
    total_vol = 0.0
    for idx, it in enumerate(items):
        k_val = int(round(k_vars[idx].solution_value()))
        q_val = k_val * max(1, it.order_pack_size)
        orders[(it.store_id, it.product_id)] = q_val
        total_cost_dec += (it.unit_cost * Decimal(q_val)).quantize(Decimal("0.01"))
        total_vol += (it.on_hand_qty + it.incoming_qty + q_val) * it.unit_volume

    status_label = "optimal" if status_code == pywraplp.Solver.OPTIMAL else "feasible"
    # Reject floating-point boundary violations instead of trimming the solution
    # while retaining an objective and optimal status for different quantities.
    return validated_result({
        "status": status_label,
        "mode": config.mode,
        "solve_time_ms": solve_ms,
        "objective_value": round(float(solver.Objective().Value()), 2),
        "total_allocated_cost": total_cost_dec.quantize(Decimal("0.01")),
        "total_post_order_volume": round(total_vol, 2),
        "orders": orders,
        "diagnostics": [],
        "explanation": (
            f"Solved {len(items)} SKU-store items in {solve_ms:.1f} ms ({status_label}, mode={config.mode}). "
            f"Total spend: {total_cost_dec:,.0f} / budget {config.budget_limit:,.0f}."
        ),
    })
