import math
from decimal import Decimal
from typing import Any

from packages.optimization.formulation import OptimizationItemInput, OptimizationRequestConfig


def validate_optimization_inputs(
    items: list[OptimizationItemInput], config: OptimizationRequestConfig,
) -> None:
    """Reject malformed model inputs before solver or independent validation arithmetic."""

    def nonnegative_finite(name: str, value: Any, *, money: bool = False) -> None:
        try:
            valid = (
                not isinstance(value, bool)
                and (not money or isinstance(value, Decimal))
                and math.isfinite(value)
                and value >= 0
            )
        except (TypeError, ValueError, OverflowError):
            valid = False
        if not valid:
            raise ValueError(f"Invalid optimization input: {name} must be finite and nonnegative.")

    def integer_at_least(name: str, value: Any, minimum: int) -> None:
        if type(value) is not int or value < minimum:
            raise ValueError(f"Invalid optimization input: {name} must be an integer >= {minimum}.")

    nonnegative_finite("budget_limit", config.budget_limit, money=True)
    integer_at_least("warehouse_capacity_units", config.warehouse_capacity_units, 0)
    integer_at_least("horizon_days", config.horizon_days, 1)
    integer_at_least("solver_time_limit_ms", config.solver_time_limit_ms, 1)
    for name in ("service_level_target", "holding_cost_rate_annual", "fixed_order_cost"):
        nonnegative_finite(name, getattr(config, name))
    if config.service_level_target > 1 or config.mode not in ("deterministic", "stochastic") or not isinstance(config.time_indexed, bool):
        raise ValueError("Invalid optimization input: service level or optimization mode.")

    seen = set()
    for it in items:
        key = (it.store_id, it.product_id)
        if key in seen:
            raise ValueError(f"Invalid optimization input: Duplicate store-product key {key!r}.")
        seen.add(key)
        for name in ("unit_cost", "selling_price", "supplier_min_order_value"):
            nonnegative_finite(f"{it.sku}.{name}", getattr(it, name), money=True)
        for name in ("expected_demand_p10", "expected_demand_p50", "expected_demand_p90", "unit_volume"):
            nonnegative_finite(f"{it.sku}.{name}", getattr(it, name))
        if it.unit_volume == 0:
            raise ValueError(f"Invalid optimization input: {it.sku}.unit_volume must be positive.")
        for name in ("on_hand_qty", "reserved_qty", "incoming_qty", "lead_time_days"):
            integer_at_least(f"{it.sku}.{name}", getattr(it, name), 0)
        for name in ("min_order_qty", "order_pack_size"):
            integer_at_least(f"{it.sku}.{name}", getattr(it, name), 1)
        for series_name in ("daily_demand_p10", "daily_demand_p50", "daily_demand_p90"):
            series = getattr(it, series_name, None)
            if series is not None:
                for step_idx, val in enumerate(series):
                    nonnegative_finite(f"{it.sku}.{series_name}[{step_idx}]", val)
        if it.scheduled_receipts_by_day is not None:
            sched_total = 0
            for d_idx, qty in it.scheduled_receipts_by_day.items():
                integer_at_least(f"{it.sku}.scheduled_receipts_day", d_idx, 0)
                integer_at_least(f"{it.sku}.scheduled_receipts_qty[{d_idx}]", qty, 0)
                sched_total += qty
            if sched_total > it.incoming_qty:
                raise ValueError(
                    f"Invalid optimization input: {it.sku} scheduled receipts ({sched_total}) exceed incoming_qty ({it.incoming_qty})."
                )


def validate_solution(
    items: list[OptimizationItemInput],
    config: OptimizationRequestConfig,
    orders: dict[tuple[str, str], int],
) -> dict[str, Any]:
    """Independently verifies every hard constraint outside OR-Tools using exact Decimal arithmetic."""
    validate_optimization_inputs(items, config)
    violations: list[str] = []
    total_cost = Decimal("0.00")
    total_volume = 0.0
    known_keys = {(it.store_id, it.product_id) for it in items}
    for key in orders.keys() - known_keys:
        violations.append(f"Unknown order key: {key!r}.")
    supplier_costs: dict[tuple[str, str], Decimal] = {}
    supplier_minimums: dict[tuple[str, str], Decimal] = {}
    ordered_suppliers: set[tuple[str, str]] = set()

    for it in items:
        key = (it.store_id, it.product_id)
        q = orders.get(key, 0)
        if type(q) is not int or q < 0:
            violations.append(f"{it.sku}: non-integer or negative quantity ({q}).")
            continue

        pack = max(1, it.order_pack_size)
        moq = max(1, it.min_order_qty)
        if q % pack != 0:
            violations.append(f"{it.sku}: quantity {q} is not a multiple of pack_size={pack}.")
        if 0 < q < moq:
            violations.append(f"{it.sku}: non-zero quantity {q} is below MOQ={moq}.")

        line_cost = (it.unit_cost * Decimal(q)).quantize(Decimal("0.01"))
        total_cost += line_cost
        total_volume += (it.on_hand_qty + it.incoming_qty + q) * it.unit_volume
        if it.supplier_id is not None:
            supplier_key = (it.store_id, it.supplier_id)
            supplier_costs[supplier_key] = supplier_costs.get(supplier_key, Decimal("0")) + line_cost
            supplier_minimums[supplier_key] = max(
                supplier_minimums.get(supplier_key, Decimal("0")), it.supplier_min_order_value
            )
            if q > 0:
                ordered_suppliers.add(supplier_key)

    for key in ordered_suppliers:
        if supplier_costs[key] < supplier_minimums[key]:
            violations.append(
                f"Supplier order {key}: value {supplier_costs[key]} is below "
                f"minimum order value {supplier_minimums[key]}."
            )

    if total_cost > config.budget_limit:
        violations.append(
            f"Total cost {total_cost} exceeds hard budget limit {config.budget_limit}."
        )
    if total_volume > float(config.warehouse_capacity_units) + 1e-6:
        violations.append(
            f"Post-order warehouse volume {total_volume:.2f} exceeds capacity {config.warehouse_capacity_units}."
        )

    return {
        "passed": len(violations) == 0,
        "violations": violations,
        "checked_budget_spent": float(total_cost),
        "checked_budget_limit": float(config.budget_limit),
        "checked_warehouse_volume": round(total_volume, 2),
        "checked_warehouse_capacity": config.warehouse_capacity_units,
        "items_ordered": sum(1 for v in orders.values() if type(v) is int and v > 0),
    }
