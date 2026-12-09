from datetime import timedelta
from decimal import Decimal
from typing import Any

from packages.optimization.formulation import OptimizationItemInput, OptimizationRequestConfig


def build_recommendations(
    items: list[OptimizationItemInput],
    config: OptimizationRequestConfig,
    orders: dict[tuple[str, str], int],
    total_allocated_cost: Decimal,
) -> list[dict[str, Any]]:
    """Builds transparent business explanations and priority scores for every SKU-store."""
    recs: list[dict[str, Any]] = []
    budget_near_cap = (
        config.budget_limit > Decimal("0")
        and total_allocated_cost >= config.budget_limit * Decimal("0.92")
    )

    for it in items:
        key = (it.store_id, it.product_id)
        qty = orders.get(key, 0)
        inv_pos = it.on_hand_qty + it.incoming_qty - it.reserved_qty
        est_cost = (it.unit_cost * Decimal(qty)).quantize(Decimal("0.01"))
        delivery_date = config.reference_date + timedelta(days=max(1, it.lead_time_days))

        expected_d = it.expected_demand_p50
        shortage_unfulfilled = max(0.0, expected_d - (inv_pos + qty))
        margin = max(float(it.selling_price - it.unit_cost), float(it.unit_cost) * 0.25)

        if qty > 0:
            action = "reorder"
            priority = round(min(100.0, 50.0 + (expected_d - inv_pos) * margin / 50000.0), 2)
            risk_if_ignored = (
                f"Projected shortage of ~{max(0.0, expected_d - inv_pos):.1f} units over {config.horizon_days}d "
                f"(est. lost margin ~{max(0.0, expected_d - inv_pos) * margin:,.0f} VND)."
            )
        elif expected_d > 0 and inv_pos > expected_d * 2.5 and it.on_hand_qty >= 10:
            action = "discount"
            priority = 35.0
            risk_if_ignored = (
                f"Inventory position ({inv_pos} units) covers >2.5x {config.horizon_days}d demand; "
                "consider promotional discounting to free capital and prevent obsolescence/waste."
            )
        else:
            action = "do_not_reorder"
            priority = 10.0
            if expected_d <= 0.01:
                risk_if_ignored = "Near-zero expected demand; no replenishment needed."
            elif shortage_unfulfilled > 1.0 and budget_near_cap:
                risk_if_ignored = (
                    f"Constrained by purchasing budget cap; ~{shortage_unfulfilled:.1f} units demand shortfall remains."
                )
            else:
                risk_if_ignored = "Current stock + incoming supply covers expected demand."

        constraints_used = [
            f"MOQ>={it.min_order_qty}",
            f"PackSize={it.order_pack_size}",
            f"LeadTime={it.lead_time_days}d",
        ]
        if budget_near_cap:
            constraints_used.append("BudgetConstrained")
        if it.is_perishable:
            constraints_used.append(f"ShelfLife={it.shelf_life_days}d")

        recs.append(
            {
                "store_id": it.store_id,
                "store_code": it.store_code,
                "product_id": it.product_id,
                "sku": it.sku,
                "product_name": it.product_name,
                "supplier_id": it.supplier_id,
                "supplier_name": it.supplier_name,
                "action": action,
                "recommended_qty": qty,
                "expected_demand": round(expected_d, 2),
                "current_stock": it.on_hand_qty,
                "incoming_stock": it.incoming_qty,
                "reserved_stock": it.reserved_qty,
                "unit_cost": float(it.unit_cost),
                "estimated_cost": est_cost,
                "expected_delivery_date": delivery_date,
                "priority_score": priority,
                "constraints": constraints_used,
                "risk_if_ignored": risk_if_ignored,
            }
        )

    recs.sort(key=lambda r: (0 if r["action"] == "reorder" else 1, -r["priority_score"]))
    return recs
