import time
from decimal import Decimal

from packages.optimization.formulation import (
    OptimizationItemInput,
    OptimizationRequestConfig,
    solve_purchasing_plan,
)
from packages.optimization.validator import validate_solution


def test_time_indexed_milp_recognizes_lead_time_arrival_delay():
    # Two products with identical total demand (30 units over 10 days), 0 on-hand stock.
    # Product 1 arrives on day 1 (lt=1 -> covers 9 days of sales).
    # Product 2 has lead_time=12 (>= horizon 10 -> cannot arrive within [0, 9]).
    p_fast = OptimizationItemInput(
        store_id="S1",
        store_code="HCM-Q1",
        product_id="P-FAST",
        sku="SKU-FAST",
        product_name="Fast Item",
        supplier_id="SUP-1",
        supplier_name="Supplier 1",
        on_hand_qty=0,
        reserved_qty=0,
        incoming_qty=0,
        unit_cost=Decimal("10000"),
        selling_price=Decimal("20000"),
        lead_time_days=1,
        min_order_qty=5,
        order_pack_size=5,
        expected_demand_p10=20.0,
        expected_demand_p50=30.0,
        expected_demand_p90=40.0,
        daily_demand_p50=[3.0] * 10,
    )
    p_late = OptimizationItemInput(
        store_id="S1",
        store_code="HCM-Q1",
        product_id="P-LATE",
        sku="SKU-LATE",
        product_name="Late Item",
        supplier_id="SUP-2",
        supplier_name="Supplier 2",
        on_hand_qty=0,
        reserved_qty=0,
        incoming_qty=0,
        unit_cost=Decimal("10000"),
        selling_price=Decimal("20000"),
        lead_time_days=12,
        min_order_qty=5,
        order_pack_size=5,
        expected_demand_p10=20.0,
        expected_demand_p50=30.0,
        expected_demand_p90=40.0,
        daily_demand_p50=[3.0] * 10,
    )

    cfg = OptimizationRequestConfig(
        budget_limit=Decimal("5000000"),
        warehouse_capacity_units=5000,
        horizon_days=10,
        time_indexed=True,
    )
    res = solve_purchasing_plan([p_fast, p_late], cfg)
    assert res["status"] in ("optimal", "feasible")
    assert res["formulation_type"] == "time_indexed_milp"
    assert res["validation"]["passed"] is True
    assert res["orders"][("S1", "P-FAST")] >= 25
    assert res["orders"][("S1", "P-LATE")] == 0
    # Unavoidable pre-lead-time shortage: 1 day for fast (3 units) + 10 days for late (30 units)
    assert res["pre_lead_time_shortage_units"] == 33.0


def test_time_indexed_milp_limits_perishable_order_by_arrival_shelf_life():
    # Perishable SKU with shelf_life_days=3, daily demand=4, lead_time=2.
    # Starting from arrival day 2, max sellable before expiration is 3 * 4 = 12 units.
    item = OptimizationItemInput(
        store_id="S1",
        store_code="HCM-Q1",
        product_id="P-MILK",
        sku="MILK-TI",
        product_name="Fresh Milk",
        supplier_id="SUP-1",
        supplier_name="Dairy Co",
        on_hand_qty=8,
        reserved_qty=0,
        incoming_qty=0,
        unit_cost=Decimal("20000"),
        selling_price=Decimal("30000"),
        lead_time_days=2,
        min_order_qty=4,
        order_pack_size=4,
        expected_demand_p10=32.0,
        expected_demand_p50=40.0,
        expected_demand_p90=48.0,
        is_perishable=True,
        shelf_life_days=3,
        daily_demand_p50=[4.0] * 10,
    )
    cfg = OptimizationRequestConfig(
        budget_limit=Decimal("5000000"),
        warehouse_capacity_units=1000,
        horizon_days=10,
        time_indexed=True,
        fixed_order_cost=0.0,
    )
    res = solve_purchasing_plan([item], cfg)
    assert res["status"] == "optimal"
    assert res["orders"][("S1", "P-MILK")] <= 12


def test_100_sku_time_indexed_solve_performance_and_constraints():
    items = [
        OptimizationItemInput(
            store_id="S1",
            store_code="HCM-Q1",
            product_id=f"P-{i}",
            sku=f"SKU-{i:03d}",
            product_name=f"Item {i}",
            supplier_id=f"SUP-{i % 4}",
            supplier_name=f"Supplier {i % 4}",
            on_hand_qty=i % 12,
            reserved_qty=0,
            incoming_qty=0,
            unit_cost=Decimal(str(8000 + (i % 10) * 1500)),
            selling_price=Decimal(str(15000 + (i % 10) * 2000)),
            lead_time_days=1 + (i % 4),
            min_order_qty=6,
            order_pack_size=6,
            expected_demand_p10=20.0 + (i % 6) * 3.0,
            expected_demand_p50=30.0 + (i % 6) * 4.0,
            expected_demand_p90=42.0 + (i % 6) * 5.0,
            daily_demand_p50=[(30.0 + (i % 6) * 4.0) / 14.0] * 14,
        )
        for i in range(100)
    ]
    cfg = OptimizationRequestConfig(
        budget_limit=Decimal("15000000"),
        warehouse_capacity_units=15000,
        horizon_days=14,
        mode="deterministic",
        solver_time_limit_ms=3500,
        time_indexed=True,
    )
    t0 = time.perf_counter()
    res = solve_purchasing_plan(items, cfg)
    elapsed = time.perf_counter() - t0
    assert res["status"] in ("optimal", "feasible")
    assert elapsed < 5.0
    val = validate_solution(items, cfg, res["orders"])
    assert val["passed"] is True
