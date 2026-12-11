from decimal import Decimal

import pytest

from packages.simulation.comparator import compare_all_policies
from packages.simulation.simulator import (
    SimBatch,
    SimOrderPipelineItem,
    SimSKUConfig,
    SimulationConfig,
    run_daily_simulation,
)


def test_simulator_conservation_lead_time_lost_sales_and_fefo_expiry():
    # Perishable item with initial batch of 10 expiring in 3 days, demand = 2/day -> 4 sold before day 3, 6 expire!
    cfg = SimSKUConfig(
        sku="MILK-1",
        product_id="P1",
        store_id="S1",
        initial_on_hand=10,
        unit_cost=Decimal("20000"),
        selling_price=Decimal("30000"),
        lead_time_days=2,
        min_order_qty=6,
        order_pack_size=6,
        reorder_threshold=4,
        is_perishable=True,
        shelf_life_days=10,
        initial_batches=[SimBatch(remaining_qty=10, days_left=3)],
    )
    demand = {"MILK-1": [2.0] * 10}

    def _order_day_0_only(day, _cfgs, _state, _dem, _sc):
        return {"MILK-1": 12 if day == 0 else 0}

    res = run_daily_simulation(
        [cfg],
        demand,
        _order_day_0_only,
        SimulationConfig(horizon_days=10, random_seed=42),
    )
    traj = res["trajectory"]
    # Order placed end of day 0 with lead_time=2 arrives on day 2
    assert traj[2]["received"] == 12
    assert sum(d["received"] for d in traj) == 12  # No duplicate deliveries
    assert res["metrics"]["waste_units"] == 4  # Day 0: 2 sold (8 left, 2d); Day 1: 2 sold (6 left, 1d); Day 2: arrival +12 (10d), 2 sold from oldest (4 left), expires end of day 2!
    # Reproducibility check
    res2 = run_daily_simulation(
        [cfg],
        demand,
        _order_day_0_only,
        SimulationConfig(horizon_days=10, random_seed=42),
    )
    assert res["metrics"] == res2["metrics"]


def test_compare_all_five_policies():
    cfgs = [
        SimSKUConfig(
            sku=f"SKU-{i}",
            product_id=f"P{i}",
            store_id="S1",
            initial_on_hand=12,
            unit_cost=Decimal("10000"),
            selling_price=Decimal("16000"),
            lead_time_days=2,
            min_order_qty=12,
            order_pack_size=12,
            reorder_threshold=20,
        )
        for i in range(4)
    ]
    demand = {f"SKU-{i}": [6.0 + i] * 21 for i in range(4)}
    stats = {f"SKU-{i}": {"mean_daily": 6.0 + i, "std_daily": 1.5, "seasonal_mean": 6.0 + i} for i in range(4)}
    ml_fc = {f"SKU-{i}": [6.0 + i] * 21 for i in range(4)}
    ml_p90 = {f"SKU-{i}": [8.5 + i] * 21 for i in range(4)}

    comp = compare_all_policies(
        cfgs,
        demand,
        stats,
        SimulationConfig(horizon_days=21, random_seed=42, budget_per_cycle=Decimal("5000000")),
        ml_forecasts_daily=ml_fc,
        ml_p90_daily=ml_p90,
    )
    policies = [r["policy"] for r in comp["summary_table"]]
    assert policies == [
        "fixed_threshold",
        "historical_avg",
        "seasonal_naive_rop",
        "stocky_ml_rop",
        "stocky_ml_opt",
    ]


def _sku(**overrides):
    values = dict(sku="A", product_id="P", store_id="S", initial_on_hand=0,
                  unit_cost=Decimal("2"), selling_price=Decimal("3"), lead_time_days=1,
                  min_order_qty=1, order_pack_size=1, reorder_threshold=0)
    return SimSKUConfig(**(values | overrides))


@pytest.mark.parametrize("days_left", [0, -2])
def test_already_expired_initial_stock_cannot_be_sold(days_left):
    result = run_daily_simulation(
        [_sku(initial_on_hand=5, initial_batches=[SimBatch(5, days_left)])],
        {"A": [5]}, lambda *_: {}, SimulationConfig(horizon_days=1),
    )
    assert result["metrics"]["total_sold_units"] == 0
    assert result["metrics"]["waste_units"] == 5
    assert result["trajectory"][0]["start_inventory"] == 5


def test_initial_batch_total_must_match_snapshot():
    with pytest.raises(ValueError, match="initial_batches.*initial_on_hand"):
        run_daily_simulation([_sku(initial_on_hand=10, initial_batches=[SimBatch(3, None)])],
                             {}, lambda *_: {}, SimulationConfig(horizon_days=1))


def test_backorders_are_not_recounted_as_new_demand():
    result = run_daily_simulation(
        [_sku()], {"A": [5, 0, 0]}, lambda day, *_: {"A": 5 if day == 1 else 0},
        SimulationConfig(horizon_days=3, allow_backorders=True),
    )
    assert result["metrics"]["total_demand_units"] == 5
    assert result["metrics"]["total_sold_units"] == 5
    assert result["metrics"]["fill_rate"] == 1


def test_policy_only_sees_observed_demand_and_cannot_mutate_future():
    seen = []
    demand = {"A": [1, 100, 1000]}

    def policy(day, configs, state, observed, config):
        seen.append(list(observed["A"]))
        observed["A"].append(-999)
        return {}

    run_daily_simulation([_sku()], demand, policy, SimulationConfig(horizon_days=3))
    assert seen == [[1], [1, 100], [1, 100, 1000]]
    assert demand == {"A": [1, 100, 1000]}


def test_lead_time_jitter_is_shared_by_sku_day_across_policy_order_patterns():
    def run(order_extra):
        return run_daily_simulation(
            [_sku(sku="B"), _sku(sku="A")], {},
            lambda day, *_: {"B": int(order_extra and day == 0), "A": 10 if day == 1 else 0},
            SimulationConfig(horizon_days=5, random_seed=42, lead_time_jitter_prob=0.5),
        )["trajectory"]

    def a_arrival(trajectory):
        return next(row["day"] for row in trajectory if row["received"] >= 10)

    assert a_arrival(run(False)) == a_arrival(run(True))


class _CorruptingBatch(SimBatch):
    def __setattr__(self, name, value):
        if name == "remaining_qty" and "remaining_qty" in self.__dict__:
            value -= 1
        super().__setattr__(name, value)


def test_conservation_guard_detects_corrupted_batch_transition(monkeypatch):
    import packages.simulation.simulator as simulator

    monkeypatch.setattr(simulator, "SimBatch", _CorruptingBatch)
    with pytest.raises(AssertionError, match="conservation"):
        run_daily_simulation([_sku(initial_on_hand=10)], {"A": [2]}, lambda *_: {},
                             SimulationConfig(horizon_days=1))


def test_conservation_guard_remains_active_with_python_optimized_mode():
    import subprocess
    import sys
    from pathlib import Path

    probe = """
import packages.simulation.simulator as simulator
from tests.simulation.test_simulator import _CorruptingBatch, _sku
if __debug__:
    raise SystemExit("Probe must run with Python optimization enabled")
simulator.SimBatch = _CorruptingBatch
try:
    simulator.run_daily_simulation(
        [_sku(initial_on_hand=10)], {"A": [2]}, lambda *_: {},
        simulator.SimulationConfig(horizon_days=1),
    )
except AssertionError as exc:
    if "conservation" not in str(exc):
        raise
    print("Conservation guard active under -O")
else:
    raise SystemExit("Quantity loss was silently accepted under -O")
"""
    completed = subprocess.run(
        [sys.executable, "-O", "-c", probe],
        cwd=Path(__file__).resolve().parents[2], capture_output=True, text=True, check=False,
        timeout=30,
    )
    assert completed.returncode == 0, completed.stdout + completed.stderr
    assert "Conservation guard active under -O" in completed.stdout


@pytest.mark.parametrize("origin", ["2026-02-01", "2026-01-07"])
def test_api_replay_excludes_later_forecasts_and_discloses_current_stock(db_session, origin):
    from datetime import UTC, date, datetime, timedelta

    from apps.api.routers.optimization import SimulationRunRequest, execute_simulation_for_org
    from packages.domain.models import (
        Forecast,
        InventorySnapshot,
        Organization,
        Product,
        SalesDaily,
        Store,
    )

    db = db_session
    org = Organization(name="Simulation", slug="simulation")
    db.add(org)
    db.flush()
    store = Store(organization_id=org.id, code="S", name="Store")
    product = Product(organization_id=org.id, sku="A", name="A",
                      purchasing_cost=Decimal("2"), selling_price=Decimal("3"))
    db.add_all([store, product])
    db.flush()
    db.add(InventorySnapshot(organization_id=org.id, store_id=store.id,
                             product_id=product.id, on_hand_qty=0))
    for offset in range(14):
        db.add(SalesDaily(organization_id=org.id, store_id=store.id, product_id=product.id,
                          sales_date=date(2026, 1, 1) + timedelta(days=offset),
                          quantity=1, unit_price=Decimal("3"), revenue=Decimal("3")))
    db.flush()
    req = SimulationRunRequest(horizon_days=7)
    before = execute_simulation_for_org(db, org.id, req, persist=False)
    # This forecast was made after the replay window and must not improve its policies.
    db.add(Forecast(organization_id=org.id, store_id=store.id, product_id=product.id,
                    origin_date=date.fromisoformat(origin), target_date=date(2026, 1, 8),
                    created_at=datetime(2026, 2, 1, tzinfo=UTC), horizon_day=1,
                    p10=500, p50=1000, p90=2000))
    db.flush()
    after = execute_simulation_for_org(db, org.id, req, persist=False)
    assert before["summary_table"] == after["summary_table"]
    assert after["scenario_assumptions"]["initial_inventory"] == "current_snapshot"
    assert after["scenario_assumptions"]["historical_backtest"] is False
    # A forecast demonstrably available before replay is still used for its target date.
    db.add(Forecast(organization_id=org.id, store_id=store.id, product_id=product.id,
                    origin_date=date(2026, 1, 7), target_date=date(2026, 1, 8),
                    created_at=datetime(2026, 1, 7, tzinfo=UTC), horizon_day=1,
                    p10=500, p50=1000, p90=2000))
    db.flush()
    eligible = execute_simulation_for_org(db, org.id, req, persist=False)
    assert eligible["summary_table"] != after["summary_table"]


def test_symmetric_budget_and_pipeline_enforcement_across_all_policies():
    # Tight cycle budget = 100,000 VND: no heuristic policy may exceed budget_per_cycle per cycle.
    cfgs = [
        SimSKUConfig(
            sku=f"SKU-{i}",
            product_id=f"P{i}",
            store_id="S1",
            initial_on_hand=2,
            unit_cost=Decimal("10000"),
            selling_price=Decimal("18000"),
            lead_time_days=2,
            min_order_qty=5,
            order_pack_size=5,
            reorder_threshold=20,
            initial_incoming_pipeline=[SimOrderPipelineItem(arrival_day=1, qty=10)] if i == 0 else [],
        )
        for i in range(4)
    ]
    demand = {f"SKU-{i}": [5.0] * 10 for i in range(4)}
    stats = {f"SKU-{i}": {"mean_daily": 5.0, "std_daily": 1.0, "seasonal_mean": 5.0} for i in range(4)}

    comp = compare_all_policies(
        cfgs,
        demand,
        stats,
        SimulationConfig(
            horizon_days=10,
            random_seed=42,
            budget_per_cycle=Decimal("100000"),
            enforce_constraints_all_policies=True,
        ),
    )
    # Initial pipeline delivery of 10 on day 1 must appear in every policy trajectory[1]["received"].
    for pname, traj in comp["trajectories"].items():
        assert traj[1]["received"] >= 10, f"Policy {pname} lost initial incoming pipeline"
    # With 10 days x 100,000 max per day, max purchasing spend <= 1,000,000
    for row in comp["summary_table"]:
        assert row["total_purchasing_cost"] <= 1_000_000.0

