import random
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any


@dataclass
class SimBatch:
    remaining_qty: int
    days_left: int | None  # None = non-perishable


@dataclass
class SimOrderPipelineItem:
    arrival_day: int
    qty: int


@dataclass
class SimSKUConfig:
    sku: str
    product_id: str
    store_id: str
    initial_on_hand: int
    unit_cost: Decimal
    selling_price: Decimal
    lead_time_days: int
    min_order_qty: int
    order_pack_size: int
    reorder_threshold: int
    is_perishable: bool = False
    shelf_life_days: int | None = None
    initial_batches: list[SimBatch] = field(default_factory=list)
    unit_volume: float = 1.0
    initial_incoming_pipeline: list[SimOrderPipelineItem] = field(default_factory=list)
    initial_backorder: int = 0


@dataclass
class SimulationConfig:
    horizon_days: int = 30
    random_seed: int = 42
    holding_cost_rate_annual: float = 0.20
    budget_per_cycle: Decimal = Decimal("10000000")
    warehouse_capacity_units: int = 10000
    allow_backorders: bool = False
    lead_time_jitter_prob: float = 0.0
    demand_multiplier: float = 1.0
    enforce_constraints_all_policies: bool = True


def _enforce_cycle_constraints(
    orders_today: dict[str, int],
    sku_configs: list[SimSKUConfig],
    batches_by_sku: dict[str, list[SimBatch]],
    pipeline_by_sku: dict[str, list[SimOrderPipelineItem]],
    sim_config: SimulationConfig,
) -> tuple[dict[str, int], bool]:
    """Enforces budget_per_cycle and warehouse_capacity_units symmetrically on any replenishment policy."""
    normalized = {cfg.sku: max(0, int(orders_today.get(cfg.sku, 0))) for cfg in sku_configs}
    total_cost = sum(
        (cfg.unit_cost * Decimal(normalized[cfg.sku])).quantize(Decimal("0.01"))
        for cfg in sku_configs
    )
    current_volume = sum(
        (
            sum(b.remaining_qty for b in batches_by_sku[cfg.sku])
            + sum(p.qty for p in pipeline_by_sku[cfg.sku])
        )
        * cfg.unit_volume
        for cfg in sku_configs
    )
    added_volume = sum(normalized[cfg.sku] * cfg.unit_volume for cfg in sku_configs)

    if total_cost <= sim_config.budget_per_cycle and current_volume + added_volume <= sim_config.warehouse_capacity_units + 1e-6:
        return normalized, False

    rem_budget = max(Decimal("0.00"), sim_config.budget_per_cycle)
    rem_volume = max(0.0, float(sim_config.warehouse_capacity_units) - current_volume)
    clipped: dict[str, int] = {cfg.sku: 0 for cfg in sku_configs}

    # Prioritize SKUs with lowest current inventory cover ratio
    prioritized = sorted(
        sku_configs,
        key=lambda c: (
            (
                sum(b.remaining_qty for b in batches_by_sku[c.sku])
                + sum(p.qty for p in pipeline_by_sku[c.sku])
            )
            / max(1, c.reorder_threshold),
            c.sku,
        ),
    )

    for cfg in prioritized:
        q_target = normalized[cfg.sku]
        if q_target <= 0:
            continue
        pack = max(1, cfg.order_pack_size)
        moq = max(1, cfg.min_order_qty)

        max_by_vol = int(rem_volume / max(cfg.unit_volume, 1e-6))
        if cfg.unit_cost > Decimal("0"):
            max_by_budget = int(rem_budget / cfg.unit_cost)
        else:
            max_by_budget = q_target

        feasible_raw = min(q_target, max_by_vol, max_by_budget)
        q_alloc = (feasible_raw // pack) * pack
        if 0 < q_alloc < moq:
            q_alloc = 0
        if q_alloc > 0:
            clipped[cfg.sku] = q_alloc
            rem_budget -= (cfg.unit_cost * Decimal(q_alloc)).quantize(Decimal("0.01"))
            rem_volume = max(0.0, rem_volume - q_alloc * cfg.unit_volume)

    return clipped, clipped != normalized


def run_daily_simulation(
    sku_configs: list[SimSKUConfig],
    demand_matrix: dict[str, list[float]],
    policy_fn,
    sim_config: SimulationConfig,
) -> dict[str, Any]:
    """Runs a discrete daily time-stepped Digital Twin simulation with strict inventory conservation.

    Daily invariant for every SKU (including backorder mode):
        start_on_hand + received_today - sold_today - expired_today == end_on_hand
    """
    daily_holding_rate = sim_config.holding_cost_rate_annual / 365.0

    batches_by_sku: dict[str, list[SimBatch]] = {}
    pipeline_by_sku: dict[str, list[SimOrderPipelineItem]] = {}
    backorder_by_sku: dict[str, int] = {}

    for cfg in sku_configs:
        if cfg.initial_on_hand < 0 or any(b.remaining_qty < 0 for b in cfg.initial_batches):
            raise ValueError(f"Negative initial inventory for {cfg.sku}")
        if cfg.initial_batches and sum(b.remaining_qty for b in cfg.initial_batches) != cfg.initial_on_hand:
            raise ValueError(f"initial_batches must equal initial_on_hand for {cfg.sku}")
        if any(p.qty < 0 or p.arrival_day < 0 for p in cfg.initial_incoming_pipeline):
            raise ValueError(f"Invalid initial_incoming_pipeline for {cfg.sku}")
        if cfg.initial_batches:
            batches_by_sku[cfg.sku] = [
                SimBatch(remaining_qty=b.remaining_qty, days_left=b.days_left)
                for b in sorted(cfg.initial_batches, key=lambda x: (999999 if x.days_left is None else x.days_left))
                if b.remaining_qty > 0
            ]
        elif cfg.initial_on_hand > 0:
            batches_by_sku[cfg.sku] = [
                SimBatch(
                    remaining_qty=cfg.initial_on_hand,
                    days_left=cfg.shelf_life_days if cfg.is_perishable else None,
                )
            ]
        else:
            batches_by_sku[cfg.sku] = []
        pipeline_by_sku[cfg.sku] = [
            SimOrderPipelineItem(arrival_day=p.arrival_day, qty=p.qty)
            for p in cfg.initial_incoming_pipeline
            if p.qty > 0
        ]
        backorder_by_sku[cfg.sku] = max(0, int(cfg.initial_backorder)) if sim_config.allow_backorders else 0

    total_demand_units = 0.0
    total_sold_units = 0.0
    total_lost_sales_units = 0.0
    stockout_sku_days = 0
    total_sku_days = len(sku_configs) * sim_config.horizon_days
    days_with_any_stockout = 0
    total_waste_units = 0
    constraint_clipped_events = 0

    total_purchasing_cost = Decimal("0.00")
    total_holding_cost = Decimal("0.00")
    total_waste_cost = Decimal("0.00")
    total_revenue = Decimal("0.00")
    total_cogs = Decimal("0.00")
    total_lost_margin = Decimal("0.00")

    daily_inventory_sum = 0.0
    trajectory: list[dict[str, Any]] = []

    for day in range(sim_config.horizon_days):
        day_start_total = 0
        day_end_total = 0
        day_sold_total = 0
        day_lost_total = 0
        day_expired_total = 0
        day_ordered_total = 0
        day_received_total = 0
        day_had_stockout = False

        # 1) Receive deliveries scheduled for `day`
        arrived_today: dict[str, int] = {}
        start_by_sku: dict[str, int] = {}
        for cfg in sku_configs:
            start_oh = sum(b.remaining_qty for b in batches_by_sku[cfg.sku])
            start_by_sku[cfg.sku] = start_oh
            day_start_total += start_oh

            still_in_transit: list[SimOrderPipelineItem] = []
            rec_qty = 0
            for item in pipeline_by_sku[cfg.sku]:
                if item.arrival_day <= day:
                    rec_qty += item.qty
                else:
                    still_in_transit.append(item)
            pipeline_by_sku[cfg.sku] = still_in_transit
            arrived_today[cfg.sku] = rec_qty
            day_received_total += rec_qty
            if rec_qty > 0:
                batches_by_sku[cfg.sku].append(
                    SimBatch(
                        remaining_qty=rec_qty,
                        days_left=cfg.shelf_life_days if cfg.is_perishable else None,
                    )
                )
                batches_by_sku[cfg.sku].sort(
                    key=lambda x: (999999 if x.days_left is None else x.days_left)
                )

        # 2) Deplete daily demand via FEFO
        for cfg in sku_configs:
            expired = sum(
                b.remaining_qty
                for b in batches_by_sku[cfg.sku]
                if b.days_left is not None and b.days_left <= 0
            )
            batches_by_sku[cfg.sku] = [
                b for b in batches_by_sku[cfg.sku] if b.days_left is None or b.days_left > 0
            ]
            raw_d = demand_matrix.get(cfg.sku, [])
            d_val = float(raw_d[day]) * sim_config.demand_multiplier if day < len(raw_d) else 0.0
            dem_int = max(0, int(round(d_val)))
            total_demand_units += dem_int
            if sim_config.allow_backorders:
                dem_int += backorder_by_sku[cfg.sku]
                backorder_by_sku[cfg.sku] = 0

            avail_oh = sum(b.remaining_qty for b in batches_by_sku[cfg.sku])
            sold = min(avail_oh, dem_int)
            shortfall = dem_int - sold

            to_consume = sold
            for b in batches_by_sku[cfg.sku]:
                if to_consume <= 0:
                    break
                take = min(b.remaining_qty, to_consume)
                b.remaining_qty -= take
                to_consume -= take
            batches_by_sku[cfg.sku] = [b for b in batches_by_sku[cfg.sku] if b.remaining_qty > 0]

            if shortfall > 0:
                stockout_sku_days += 1
                day_had_stockout = True
                if sim_config.allow_backorders:
                    backorder_by_sku[cfg.sku] = shortfall
                else:
                    total_lost_sales_units += shortfall
                    day_lost_total += shortfall
                    unit_margin = max(Decimal("0.00"), cfg.selling_price - cfg.unit_cost)
                    total_lost_margin += (unit_margin * Decimal(shortfall)).quantize(Decimal("0.01"))

            total_sold_units += sold
            day_sold_total += sold
            total_revenue += (cfg.selling_price * Decimal(sold)).quantize(Decimal("0.01"))
            total_cogs += (cfg.unit_cost * Decimal(sold)).quantize(Decimal("0.01"))

            # 3) Age perishable batches and expire end-of-day
            surviving: list[SimBatch] = []
            for b in batches_by_sku[cfg.sku]:
                if b.days_left is not None:
                    b.days_left -= 1
                    if b.days_left <= 0:
                        expired += b.remaining_qty
                        continue
                surviving.append(b)
            batches_by_sku[cfg.sku] = surviving

            total_waste_units += expired
            day_expired_total += expired
            total_waste_cost += (cfg.unit_cost * Decimal(expired)).quantize(Decimal("0.01"))

            end_oh = sum(b.remaining_qty for b in batches_by_sku[cfg.sku])
            day_end_total += end_oh
            daily_inventory_sum += end_oh

            if end_oh < 0:
                raise AssertionError(f"Negative inventory detected for {cfg.sku} on day {day}")
            if start_by_sku[cfg.sku] + arrived_today[cfg.sku] - sold - expired != end_oh:
                raise AssertionError(f"Inventory conservation violated for {cfg.sku} on day {day}")

            total_holding_cost += (
                cfg.unit_cost * Decimal(end_oh) * Decimal(str(daily_holding_rate))
            ).quantize(Decimal("0.01"))

        if day_had_stockout:
            days_with_any_stockout += 1

        # 4) Replenishment decision at end of day
        state_snapshot = {
            cfg.sku: {
                "on_hand": sum(b.remaining_qty for b in batches_by_sku[cfg.sku]),
                "incoming": sum(p.qty for p in pipeline_by_sku[cfg.sku]),
                "backorder": backorder_by_sku[cfg.sku],
            }
            for cfg in sku_configs
        }
        observed_demand = {sku: list(series[:day + 1]) for sku, series in demand_matrix.items()}
        orders_today: dict[str, int] = policy_fn(day, sku_configs, state_snapshot, observed_demand, sim_config)
        if sim_config.enforce_constraints_all_policies:
            orders_today, was_clipped = _enforce_cycle_constraints(
                orders_today, sku_configs, batches_by_sku, pipeline_by_sku, sim_config
            )
            if was_clipped:
                constraint_clipped_events += 1

        for cfg in sku_configs:
            q = max(0, int(orders_today.get(cfg.sku, 0)))
            if q > 0:
                shock = random.Random(f"{sim_config.random_seed}:{cfg.sku}:{day}").random()
                extra_delay = int(shock < sim_config.lead_time_jitter_prob)
                arrival = day + max(1, cfg.lead_time_days) + extra_delay
                pipeline_by_sku[cfg.sku].append(SimOrderPipelineItem(arrival_day=arrival, qty=q))
                total_purchasing_cost += (cfg.unit_cost * Decimal(q)).quantize(Decimal("0.01"))
                day_ordered_total += q

        trajectory.append(
            {
                "day": day + 1,
                "start_inventory": day_start_total,
                "received": day_received_total,
                "sold": day_sold_total,
                "lost_sales": day_lost_total,
                "expired": day_expired_total,
                "end_inventory": day_end_total,
                "ordered": day_ordered_total,
            }
        )

    fill_rate = round(total_sold_units / total_demand_units, 4) if total_demand_units > 0 else 1.0
    service_level = round(1.0 - (stockout_sku_days / max(total_sku_days, 1)), 4)
    stockout_rate = round(stockout_sku_days / max(total_sku_days, 1), 4)
    avg_inventory = round(daily_inventory_sum / max(sim_config.horizon_days, 1), 2)
    total_operational_cost = (total_cogs + total_holding_cost + total_waste_cost + total_lost_margin).quantize(
        Decimal("0.01")
    )
    est_gross_profit = (total_revenue - total_cogs - total_holding_cost - total_waste_cost).quantize(
        Decimal("0.01")
    )

    return {
        "metrics": {
            "stockout_rate": stockout_rate,
            "fill_rate": fill_rate,
            "service_level": service_level,
            "days_with_stockout": days_with_any_stockout,
            "total_demand_units": int(total_demand_units),
            "total_sold_units": int(total_sold_units),
            "lost_sales_units": int(total_lost_sales_units),
            "waste_units": int(total_waste_units),
            "average_inventory_units": avg_inventory,
            "total_purchasing_cost": float(total_purchasing_cost),
            "inventory_holding_cost": float(total_holding_cost),
            "waste_cost": float(total_waste_cost),
            "lost_sales_margin_cost": float(total_lost_margin),
            "total_operational_cost": float(total_operational_cost),
            "estimated_revenue": float(total_revenue),
            "estimated_gross_profit": float(est_gross_profit),
            "constraint_clipped_events": constraint_clipped_events,
        },
        "trajectory": trajectory,
        "is_simulated_notice": "Simulated metrics reflect configured assumptions and synthetic/historical replay, not confirmed real-world savings.",
    }
