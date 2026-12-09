import time
from dataclasses import replace
from decimal import Decimal

import pytest

from packages.optimization.formulation import (
    OptimizationItemInput,
    OptimizationRequestConfig,
    solve_purchasing_plan,
)
from packages.optimization.validator import validate_solution


def _make_item(
    idx: int,
    on_hand: int = 5,
    incoming: int = 0,
    reserved: int = 0,
    cost: str = "10000",
    price: str = "16000",
    moq: int = 12,
    pack: int = 12,
    demand_p50: float = 40.0,
    supplier_id: str = "SUP-1",
    lt: int = 2,
) -> OptimizationItemInput:
    return OptimizationItemInput(
        store_id="S1",
        store_code="HCM-Q1",
        product_id=f"P-{idx}",
        sku=f"SKU-{idx:03d}",
        product_name=f"Item {idx}",
        supplier_id=supplier_id,
        supplier_name=supplier_id,
        on_hand_qty=on_hand,
        reserved_qty=reserved,
        incoming_qty=incoming,
        unit_cost=Decimal(cost),
        selling_price=Decimal(price),
        lead_time_days=lt,
        min_order_qty=moq,
        order_pack_size=pack,
        expected_demand_p10=demand_p50 * 0.7,
        expected_demand_p50=demand_p50,
        expected_demand_p90=demand_p50 * 1.4,
    )


def test_zero_budget_and_insufficient_budget():
    items = [_make_item(1, on_hand=0, cost="10000", moq=10, pack=10, demand_p50=30.0)]
    cfg_zero = OptimizationRequestConfig(budget_limit=Decimal("0"), warehouse_capacity_units=1000)
    res_zero = solve_purchasing_plan(items, cfg_zero)
    assert res_zero["status"] in ("optimal", "feasible")
    val_zero = validate_solution(items, cfg_zero, res_zero["orders"])
    assert val_zero["passed"] is True
    assert res_zero["orders"][("S1", "P-1")] == 0

    # Budget too small for even 1 MOQ (10 * 10,000 = 100,000) -> orders 0 cleanly
    cfg_tight = OptimizationRequestConfig(budget_limit=Decimal("50000"), warehouse_capacity_units=1000)
    res_tight = solve_purchasing_plan(items, cfg_tight)
    val_tight = validate_solution(items, cfg_tight, res_tight["orders"])
    assert val_tight["passed"] is True
    assert res_tight["orders"][("S1", "P-1")] == 0


def test_impossible_warehouse_capacity_returns_infeasible_cleanly():
    items = [_make_item(1, on_hand=500)]
    cfg = OptimizationRequestConfig(budget_limit=Decimal("5000000"), warehouse_capacity_units=200)
    res = solve_purchasing_plan(items, cfg)
    assert res["status"] == "infeasible"
    assert len(res["diagnostics"]) >= 1


def test_moq_pack_size_zero_demand_excess_and_stochastic():
    items = [
        _make_item(1, on_hand=0, cost="10000", moq=24, pack=12, demand_p50=30.0, supplier_id="SUP-A", lt=2),
        _make_item(2, on_hand=0, cost="12000", moq=10, pack=10, demand_p50=0.0, supplier_id="SUP-B", lt=5),
        _make_item(3, on_hand=200, cost="10000", moq=12, pack=12, demand_p50=15.0, supplier_id="SUP-A", lt=2),
    ]
    for mode in ("deterministic", "stochastic"):
        cfg = OptimizationRequestConfig(
            budget_limit=Decimal("2000000"),
            warehouse_capacity_units=1000,
            mode=mode,
        )
        res = solve_purchasing_plan(items, cfg)
        assert res["status"] in ("optimal", "feasible")
        val = validate_solution(items, cfg, res["orders"])
        assert val["passed"] is True
        q1 = res["orders"][("S1", "P-1")]
        assert q1 >= 24 and q1 % 12 == 0
        assert res["orders"][("S1", "P-2")] == 0
        assert res["orders"][("S1", "P-3")] == 0


def test_100_sku_solve_performance_and_constraints():
    items = [
        _make_item(
            i,
            on_hand=i % 15,
            cost=str(8000 + (i % 10) * 1500),
            price=str(14000 + (i % 10) * 2000),
            moq=12,
            pack=6,
            demand_p50=25.0 + (i % 8) * 5.0,
            supplier_id=f"SUP-{i % 4}",
            lt=2 + (i % 4),
        )
        for i in range(100)
    ]
    cfg = OptimizationRequestConfig(
        budget_limit=Decimal("15000000"),
        warehouse_capacity_units=15000,
        mode="deterministic",
        solver_time_limit_ms=4500,
    )
    t0 = time.perf_counter()
    res = solve_purchasing_plan(items, cfg)
    elapsed = time.perf_counter() - t0
    assert res["status"] in ("optimal", "feasible")
    assert elapsed < 5.0
    val = validate_solution(items, cfg, res["orders"])
    assert val["passed"] is True
    assert val["violations"] == []


def test_supplier_minimum_can_require_orders_far_above_demand():
    item = replace(_make_item(1, on_hand=0, cost="1", price="100000", moq=1,
                              pack=1, demand_p50=1), supplier_min_order_value=Decimal("100"))
    cfg = OptimizationRequestConfig(Decimal("1000"), 1000, fixed_order_cost=0)
    # This feasible order beats the zero-order objective by several orders of magnitude.
    assert validate_solution([item], cfg, {("S1", "P-1"): 100})["passed"]
    result = solve_purchasing_plan([item], cfg)
    assert result["status"] == "optimal"
    assert result["orders"][("S1", "P-1")] == 100
    assert result["objective_value"] == pytest.approx(1.09)


def test_zero_demand_line_may_economically_complete_supplier_minimum():
    first = replace(_make_item(1, on_hand=0, cost="1", price="100000", moq=1,
                               pack=1, demand_p50=1), supplier_min_order_value=Decimal("100"))
    filler = replace(first, product_id="P-2", sku="SKU-002", unit_cost=Decimal("99"),
                     selling_price=Decimal("99"), expected_demand_p10=0,
                     expected_demand_p50=0, expected_demand_p90=0)
    cfg = OptimizationRequestConfig(Decimal("1000"), 1000, fixed_order_cost=0)
    result = solve_purchasing_plan([first, filler], cfg)
    assert result["status"] == "optimal"
    assert result["orders"] == {("S1", "P-1"): 1, ("S1", "P-2"): 1}
    assert result["validation"]["passed"]


@pytest.mark.parametrize("status_name, expected", [
    ("INFEASIBLE", "infeasible"), ("NOT_SOLVED", "unknown"),
    ("ABNORMAL", "solver_error"), ("UNBOUNDED", "unbounded"),
    ("MODEL_INVALID", "model_invalid"),
])
def test_unsuccessful_solver_status_preserves_what_was_proven(monkeypatch, status_name, expected):
    from ortools.linear_solver import pywraplp

    monkeypatch.setattr(pywraplp.Solver, "Solve", lambda self: getattr(pywraplp.Solver, status_name))
    result = solve_purchasing_plan([_make_item(1)], OptimizationRequestConfig(Decimal("1000000"), 1000))
    assert result["status"] == expected
    assert result["orders"] == {}
    assert result["objective_value"] is None
    if status_name != "INFEASIBLE":
        assert "infeasib" not in result["explanation"].lower()


@pytest.mark.parametrize("orders", [{("S1", "P-1"): True}, {("other", "product"): 1}])
def test_validator_rejects_bool_quantities_and_unknown_order_keys(orders):
    item = _make_item(1, on_hand=0, moq=1, pack=1)
    cfg = OptimizationRequestConfig(Decimal("1000000"), 1000)
    assert validate_solution([item], cfg, orders)["passed"] is False


def test_supplier_minimum_is_aggregated_per_store_supplier_order():
    first = replace(_make_item(1, on_hand=0, cost="10", moq=1, pack=1),
                    supplier_min_order_value=Decimal("100"))
    second = replace(first, product_id="P-2", sku="SKU-002")
    cfg = OptimizationRequestConfig(Decimal("1000"), 1000)
    assert validate_solution([first, second], cfg, {("S1", "P-1"): 5})["passed"] is False
    assert validate_solution([first, second], cfg,
                             {("S1", "P-1"): 5, ("S1", "P-2"): 5})["passed"] is True
    other_store = replace(second, store_id="S2")
    assert validate_solution([first, other_store], cfg,
                             {("S1", "P-1"): 5, ("S2", "P-2"): 5})["passed"] is False


@pytest.mark.parametrize("mode", ["deterministic", "stochastic"])
def test_solver_does_not_place_orders_below_supplier_minimum(mode):
    item = replace(_make_item(1, on_hand=0, cost="10", price="100", moq=1, pack=1,
                              demand_p50=5), supplier_min_order_value=Decimal("100"))
    cfg = OptimizationRequestConfig(Decimal("90"), 1000, mode=mode, fixed_order_cost=0)
    solved = solve_purchasing_plan([item], cfg)
    assert solved["status"] in ("optimal", "feasible")
    assert solved["orders"][("S1", "P-1")] == 0


@pytest.mark.parametrize("mode", ["deterministic", "stochastic"])
def test_solver_can_meet_supplier_minimum_across_multiple_sku_lines(mode):
    first = replace(_make_item(1, on_hand=0, cost="10", price="1000", moq=1, pack=1,
                              demand_p50=5), supplier_min_order_value=Decimal("100"))
    second = replace(first, product_id="P-2", sku="SKU-002")
    cfg = OptimizationRequestConfig(Decimal("100"), 1000, mode=mode, fixed_order_cost=0)
    result = solve_purchasing_plan([first, second], cfg)
    assert result["status"] in ("optimal", "feasible")
    assert result["orders"][("S1", "P-1")] == 5
    assert result["orders"][("S1", "P-2")] == 5
    assert result["total_allocated_cost"] == Decimal("100")
    assert result["validation"]["passed"] is True


def test_solver_boundary_violation_never_retains_stale_optimal_objective():
    first = _make_item(1, on_hand=0, cost="10", price="1000", moq=1, pack=1, demand_p50=1)
    second = replace(first, product_id="P-2", sku="SKU-002")
    cfg = OptimizationRequestConfig(Decimal("19.9999999"), 100, fixed_order_cost=0)
    result = solve_purchasing_plan([first, second], cfg)
    if result["status"] == "validation_failed":
        assert result["objective_value"] is None
        assert result["orders"] == {}
    else:
        # If CBC tolerances change, a released plan must still have its own
        # independently checked cost and objective, rather than a trimmed plan's
        # former optimal objective (0.02 for ordering both units).
        assert result["total_allocated_cost"] <= cfg.budget_limit
        assert result["objective_value"] > 1


@pytest.mark.parametrize("empty", [False, True])
def test_direct_solver_fails_closed_when_independent_validator_rejects(monkeypatch, empty):
    import packages.optimization.validator as validator

    calls = []

    def reject(items, config, orders):
        calls.append(orders)
        return {"passed": False, "violations": ["Injected independent rejection"]}

    monkeypatch.setattr(validator, "validate_solution", reject)
    items = [] if empty else [_make_item(1)]
    solved = solve_purchasing_plan(items, OptimizationRequestConfig(Decimal("1000000"), 1000))
    assert len(calls) == 1
    assert solved["status"] == "validation_failed"
    assert solved["orders"] == {}
    assert solved["objective_value"] is None
    assert "Injected independent rejection" in solved["diagnostics"]


@pytest.fixture
def supplier_minimum_org(db_session):
    from datetime import date

    from packages.domain.models import (
        Forecast,
        InventorySnapshot,
        Organization,
        Product,
        Store,
        Supplier,
    )

    db = db_session
    org = Organization(name="Minimum Order Org", slug="minimum-order-org")
    db.add(org)
    db.flush()
    store = Store(organization_id=org.id, code="S1", name="Store")
    supplier = Supplier(organization_id=org.id, code="SUP1", name="Supplier",
                        min_order_value=Decimal("1000000"))
    db.add_all([store, supplier])
    db.flush()
    product = Product(organization_id=org.id, supplier_id=supplier.id, sku="P1", name="Item",
                      purchasing_cost=Decimal("10"), selling_price=Decimal("10000"))
    db.add(product)
    db.flush()
    db.add(InventorySnapshot(organization_id=org.id, store_id=store.id, product_id=product.id,
                             on_hand_qty=0, reserved_qty=0, incoming_qty=0))
    db.add(Forecast(organization_id=org.id, store_id=store.id, product_id=product.id,
                    origin_date=date.today(), horizon_day=1, target_date=date.today(),
                    p10=5, p50=10, p90=15))
    db.flush()
    return org


def test_api_passes_supplier_minimum_from_database(db_session, supplier_minimum_org):
    from apps.api.routers.optimization import OptimizationRunRequest, execute_optimization_for_org

    result = execute_optimization_for_org(db_session, supplier_minimum_org.id,
        OptimizationRunRequest(budget_limit=Decimal("1000")), persist=False)
    assert result["total_allocated_cost"] == 0


def test_api_preserves_failed_validation_and_issues_no_recommendations(
    db_session, supplier_minimum_org, monkeypatch,
):
    import packages.optimization.validator as validator
    from apps.api.routers.optimization import OptimizationRunRequest, execute_optimization_for_org

    monkeypatch.setattr(validator, "validate_solution", lambda *args: {
        "passed": False, "violations": ["Independent rejection"],
    })
    result = execute_optimization_for_org(db_session, supplier_minimum_org.id,
        OptimizationRunRequest(budget_limit=Decimal("1000")), persist=False)
    assert result["status"] == "validation_failed"
    assert result["validation"]["passed"] is False
    assert result["recommendations"] == []


@pytest.mark.parametrize("budget", ["1e1000", "1.001", "1000000000000.00"])
@pytest.mark.parametrize("schema_name, money_field", [
    ("OptimizationRunRequest", "budget_limit"),
    ("ScenarioCreateRequest", "budget_limit"),
    ("SimulationRunRequest", "budget_per_cycle"),
])
def test_optimization_request_rejects_money_outside_database_precision(budget, schema_name, money_field):
    from pydantic import ValidationError

    from apps.api.routers import optimization

    with pytest.raises(ValidationError):
        getattr(optimization, schema_name)(name="Money precision regression", **{money_field: budget})


@pytest.mark.parametrize("schema_name, money_field", [
    ("OptimizationRunRequest", "budget_limit"),
    ("ScenarioCreateRequest", "budget_limit"),
    ("SimulationRunRequest", "budget_per_cycle"),
])
def test_optimization_money_schemas_accept_database_precision_boundary(schema_name, money_field):
    from apps.api.routers import optimization

    value = Decimal("999999999999.99")
    parsed = getattr(optimization, schema_name)(name="Money precision regression", **{money_field: value})
    assert getattr(parsed, money_field) == value


def test_api_reports_invalid_persisted_optimizer_input_as_conflict(db_session, supplier_minimum_org):
    from fastapi import HTTPException
    from sqlalchemy import select

    from apps.api.routers.optimization import OptimizationRunRequest, execute_optimization_for_org
    from packages.domain.models import Product

    product = db_session.scalar(select(Product).where(Product.organization_id == supplier_minimum_org.id))
    product.order_pack_size = 0
    db_session.flush()
    with pytest.raises(HTTPException) as error:
        execute_optimization_for_org(db_session, supplier_minimum_org.id,
            OptimizationRunRequest(budget_limit=Decimal("1000")), persist=False)
    assert error.value.status_code == 409
    assert "order_pack_size" in error.value.detail


@pytest.mark.parametrize("change", [
    {"unit_cost": Decimal("-1")}, {"unit_cost": Decimal("NaN")},
    {"selling_price": Decimal("Infinity")}, {"supplier_min_order_value": Decimal("-1")},
    {"expected_demand_p50": float("nan")}, {"expected_demand_p90": float("inf")},
    {"expected_demand_p10": -1}, {"unit_volume": -1}, {"on_hand_qty": -1},
    {"order_pack_size": 0},
])
@pytest.mark.parametrize("entrypoint", ["solver", "validator"])
def test_rejects_invalid_optimization_input_before_arithmetic(change, entrypoint):
    item = replace(_make_item(1), **change)
    cfg = OptimizationRequestConfig(Decimal("1000000"), 1000)
    with pytest.raises(ValueError, match="Invalid optimization input"):
        if entrypoint == "solver":
            solve_purchasing_plan([item], cfg)
        else:
            validate_solution([item], cfg, {})


@pytest.mark.parametrize("entrypoint", ["solver", "validator"])
def test_rejects_duplicate_store_product_keys(entrypoint):
    items = [_make_item(1), _make_item(1)]
    cfg = OptimizationRequestConfig(Decimal("1000000"), 1000)
    with pytest.raises(ValueError, match="Duplicate"):
        if entrypoint == "solver":
            solve_purchasing_plan(items, cfg)
        else:
            validate_solution(items, cfg, {})


@pytest.mark.parametrize("change", [
    {"budget_limit": Decimal("NaN")}, {"budget_limit": Decimal("Infinity")},
    {"budget_limit": Decimal("-1")}, {"warehouse_capacity_units": -1},
    {"horizon_days": 0}, {"fixed_order_cost": float("nan")},
    {"holding_cost_rate_annual": -1}, {"service_level_target": float("inf")},
])
@pytest.mark.parametrize("entrypoint", ["solver", "validator"])
def test_rejects_invalid_optimization_config_before_arithmetic(change, entrypoint):
    cfg = replace(OptimizationRequestConfig(Decimal("1000000"), 1000), **change)
    with pytest.raises(ValueError, match="Invalid optimization input"):
        if entrypoint == "solver":
            solve_purchasing_plan([_make_item(1)], cfg)
        else:
            validate_solution([_make_item(1)], cfg, {})
