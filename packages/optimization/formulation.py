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
    daily_demand_p10: tuple[float, ...] | list[float] | None = None
    daily_demand_p50: tuple[float, ...] | list[float] | None = None
    daily_demand_p90: tuple[float, ...] | list[float] | None = None
    scheduled_receipts_by_day: dict[int, int] | None = None
    initial_batch_expiry_days: list[tuple[int, int]] | None = None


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
    time_indexed: bool = False


def _build_daily_demand_series(it: OptimizationItemInput, scenario: str, horizon_days: int) -> list[float]:
    raw_series = getattr(it, f"daily_demand_{scenario}", None)
    if raw_series:
        vals = [max(0.0, float(v)) for v in raw_series[:horizon_days]]
        if len(vals) < horizon_days:
            pad_val = sum(vals) / len(vals) if vals else 0.0
            vals.extend([pad_val] * (horizon_days - len(vals)))
        return vals
    scalar = getattr(it, f"expected_demand_{scenario}", 0.0)
    daily_avg = max(0.0, float(scalar)) / max(1, horizon_days)
    return [daily_avg] * horizon_days


def _build_daily_receipts(it: OptimizationItemInput, horizon_days: int) -> list[int]:
    receipts = [0] * horizon_days
    sched_sum = 0
    if it.scheduled_receipts_by_day:
        for d_idx, qty in it.scheduled_receipts_by_day.items():
            sched_sum += qty
            if 0 <= d_idx < horizon_days:
                receipts[d_idx] += qty
    unallocated = max(0, it.incoming_qty - sched_sum)
    if unallocated > 0:
        default_day = min(horizon_days - 1, max(0, it.lead_time_days // 2))
        receipts[default_day] += unallocated
    return receipts


def solve_purchasing_plan(
    items: list[OptimizationItemInput],
    config: OptimizationRequestConfig,
) -> dict[str, Any]:
    """Solves constrained purchasing optimization using Google OR-Tools CBC MILP.

    Supports both aggregate horizon MILP (`time_indexed=False`) and daily time-indexed
    multi-period MILP (`time_indexed=True`) respecting exact lead-time arrival timing.
    Never relaxes hard constraints silently; returns explicit infeasibility diagnostics if unsolvable.
    """
    t0 = time.perf_counter()
    from packages.optimization.validator import validate_optimization_inputs

    validate_optimization_inputs(items, config)
    formulation_type = "time_indexed_milp" if config.time_indexed else "aggregate_milp"

    def validated_result(result: dict[str, Any]) -> dict[str, Any]:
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
            "formulation_type": formulation_type,
            "pre_lead_time_shortage_units": 0.0,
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
            "formulation_type": formulation_type,
            "pre_lead_time_shortage_units": 0.0,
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

    if config.mode == "stochastic":
        scenarios = [("p10", 0.20), ("p50", 0.60), ("p90", 0.20)]
    else:
        scenarios = [("p50", 1.00)]

    sl_multiplier = 1.0 + max(0.0, (config.service_level_target - 0.85) * 20.0)
    horizon_holding_frac = config.holding_cost_rate_annual * (config.horizon_days / 365.0)
    daily_holding_frac = config.holding_cost_rate_annual / 365.0

    k_vars: dict[int, Any] = {}
    y_vars: dict[int, Any] = {}
    q_exprs: dict[int, Any] = {}

    budget_terms = []
    capacity_terms = []
    objective_terms = []
    remaining_volume = max(
        Decimal("0"),
        Decimal(config.warehouse_capacity_units)
        - sum(
            (Decimal(it.on_hand_qty + it.incoming_qty) * Decimal(str(it.unit_volume)) for it in items),
            Decimal("0"),
        ),
    )

    pre_lt_shortage_total = 0.0
    horizon_h = config.horizon_days

    for idx, it in enumerate(items):
        pack = max(1, it.order_pack_size)
        moq = max(1, it.min_order_qty)
        inv_pos = it.on_hand_qty + it.incoming_qty - it.reserved_qty
        unit_cost_f = float(it.unit_cost)
        unit_price_f = float(it.selling_price)
        margin_f = max(unit_price_f - unit_cost_f, unit_cost_f * 0.30, 1.0)
        shortage_penalty = margin_f * sl_multiplier
        holding_penalty = max(0.01, unit_cost_f * horizon_holding_frac)
        daily_holding_penalty = max(0.001, unit_cost_f * daily_holding_frac)

        cap_packs = int(remaining_volume / (Decimal(str(it.unit_volume)) * pack))
        max_packs = cap_packs
        if it.unit_cost > 0:
            max_packs = min(max_packs, int(config.budget_limit / (it.unit_cost * pack)))

        k_i = solver.IntVar(0, max(0, max_packs), f"k_{idx}")
        y_i = solver.BoolVar(f"y_{idx}")
        q_i = pack * k_i

        solver.Add(q_i >= moq * y_i)
        solver.Add(q_i <= (max(max_packs, 0) * pack) * y_i)

        k_vars[idx] = k_i
        y_vars[idx] = y_i
        q_exprs[idx] = q_i

        budget_terms.append(unit_cost_f * q_i)
        capacity_terms.append((it.on_hand_qty + it.incoming_qty + q_i) * it.unit_volume)

        objective_terms.append(config.fixed_order_cost * y_i)
        objective_terms.append(0.001 * unit_cost_f * q_i)

        if not config.time_indexed:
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

                if it.is_perishable and it.shelf_life_days and it.shelf_life_days < horizon_h * 2:
                    daily_d = demand_s / max(horizon_h, 1)
                    sellable_cap = daily_d * it.shelf_life_days
                    waste_s = solver.NumVar(0.0, solver.infinity(), f"waste_{idx}_{s_name}")
                    solver.Add(waste_s >= inv_pos + q_i - sellable_cap)
                    waste_penalty = max(1.0, unit_cost_f * 0.90)
                    objective_terms.append(s_prob * waste_penalty * waste_s)
        else:
            tau = max(1, it.lead_time_days)
            sched_receipts = _build_daily_receipts(it, horizon_h)
            opening_oh = max(0, it.on_hand_qty - it.reserved_qty)
            initial_backlog = max(0, it.reserved_qty - it.on_hand_qty)

            p50_series = _build_daily_demand_series(it, "p50", horizon_h)
            pre_days = min(horizon_h, tau)
            pre_demand = initial_backlog + sum(p50_series[:pre_days])
            pre_supply = opening_oh + sum(sched_receipts[:pre_days])
            pre_lt_shortage_total += max(0.0, pre_demand - pre_supply)

            for s_name, s_prob in scenarios:
                d_series = _build_daily_demand_series(it, s_name, horizon_h)
                prev_inv_f = float(opening_oh)
                const_obj = 0.0
                start_lp_day = min(horizon_h, tau)

                # Days t < tau cannot receive q_i, so daily balances are exact constants.
                for t in range(start_lp_day):
                    d_t = d_series[t] + (float(initial_backlog) if t == 0 else 0.0)
                    avail_t = prev_inv_f + float(sched_receipts[t])
                    inv_val = max(0.0, avail_t - d_t)
                    short_val = max(0.0, d_t - avail_t)
                    const_obj += s_prob * (shortage_penalty * short_val + daily_holding_penalty * inv_val)
                    prev_inv_f = inv_val
                if const_obj > 0.0:
                    objective_terms.append(const_obj)

                prev_inv: Any = prev_inv_f
                waste_s = None
                t_exp = tau + it.shelf_life_days if (it.is_perishable and it.shelf_life_days and it.shelf_life_days < horizon_h * 2 and tau < horizon_h) else None
                if t_exp is not None and it.shelf_life_days is not None:
                    avg_d = sum(d_series) / max(horizon_h, 1)
                    end_sell = min(horizon_h, tau + it.shelf_life_days)
                    in_h_sell = sum(d_series[tau:end_sell])
                    post_h_days = max(0, (tau + it.shelf_life_days) - horizon_h)
                    sellable_new = in_h_sell + post_h_days * avg_d
                    waste_s = solver.NumVar(0.0, solver.infinity(), f"waste_{idx}_{s_name}")
                    solver.Add(waste_s >= q_i - sellable_new)
                    solver.Add(waste_s <= q_i)
                    waste_penalty = max(1.0, unit_cost_f * 0.90)
                    objective_terms.append(s_prob * waste_penalty * waste_s)

                for t in range(start_lp_day, horizon_h):
                    d_t = d_series[t] + (float(initial_backlog) if t == 0 else 0.0)
                    inv_t = solver.NumVar(0.0, solver.infinity(), f"inv_{idx}_{s_name}_{t}")
                    short_t = solver.NumVar(0.0, solver.infinity(), f"short_{idx}_{s_name}_{t}")
                    arrival_expr = float(sched_receipts[t]) + (q_i if t == tau else 0.0)
                    exp_outflow = waste_s if (waste_s is not None and t == t_exp) else 0.0
                    solver.Add(inv_t - short_t == prev_inv + arrival_expr - exp_outflow - d_t)
                    objective_terms.append(
                        s_prob * (shortage_penalty * short_t + daily_holding_penalty * inv_t)
                    )
                    prev_inv = inv_t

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

    solver.Add(solver.Sum(budget_terms) <= float(config.budget_limit) + 1e-6)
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
            "formulation_type": formulation_type,
            "pre_lead_time_shortage_units": round(pre_lt_shortage_total, 2),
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
    return validated_result({
        "status": status_label,
        "mode": config.mode,
        "formulation_type": formulation_type,
        "pre_lead_time_shortage_units": round(pre_lt_shortage_total, 2),
        "solve_time_ms": solve_ms,
        "objective_value": round(float(solver.Objective().Value()), 2),
        "total_allocated_cost": total_cost_dec.quantize(Decimal("0.01")),
        "total_post_order_volume": round(total_vol, 2),
        "orders": orders,
        "diagnostics": [],
        "explanation": (
            f"Solved {len(items)} SKU-store items in {solve_ms:.1f} ms "
            f"({status_label}, mode={config.mode}, {formulation_type}). "
            f"Total spend: {total_cost_dec:,.0f} / budget {config.budget_limit:,.0f}."
        ),
    })
