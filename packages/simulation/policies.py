import math
from datetime import date

from packages.optimization.formulation import (
    OptimizationItemInput,
    OptimizationRequestConfig,
    solve_purchasing_plan,
)
from packages.simulation.simulator import SimSKUConfig, SimulationConfig


def _round_to_pack_and_moq(raw_qty: float, moq: int, pack: int) -> int:
    if raw_qty <= 0:
        return 0
    qty = max(int(math.ceil(raw_qty)), moq)
    return int(math.ceil(qty / max(1, pack)) * max(1, pack))


def make_policy_fn(
    policy_name: str,
    historical_stats: dict[str, dict[str, float]],
    ml_forecasts_daily: dict[str, list[float]] | None = None,
    ml_p90_daily: dict[str, list[float]] | None = None,
):
    """Creates a callable replenishment policy matching the 5 benchmark policies."""
    ml_fc = ml_forecasts_daily or {}
    ml_p90 = ml_p90_daily or {}

    def _policy(
        day: int,
        sku_configs: list[SimSKUConfig],
        state: dict[str, dict[str, int]],
        demand_matrix: dict[str, list[float]],
        sim_config: SimulationConfig,
    ) -> dict[str, int]:
        orders: dict[str, int] = {}

        if policy_name == "fixed_threshold":
            for cfg in sku_configs:
                inv_pos = state[cfg.sku]["on_hand"] + state[cfg.sku]["incoming"] - state[cfg.sku]["backorder"]
                if inv_pos <= cfg.reorder_threshold:
                    target = cfg.reorder_threshold * 2
                    orders[cfg.sku] = _round_to_pack_and_moq(target - inv_pos, cfg.min_order_qty, cfg.order_pack_size)
                else:
                    orders[cfg.sku] = 0
            return orders

        if policy_name == "historical_avg":
            for cfg in sku_configs:
                st = historical_stats.get(cfg.sku, {})
                mean_d = st.get("mean_daily", 2.0)
                std_d = st.get("std_daily", mean_d * 0.3)
                rop = mean_d * cfg.lead_time_days + 1.65 * std_d * math.sqrt(max(cfg.lead_time_days, 1))
                inv_pos = state[cfg.sku]["on_hand"] + state[cfg.sku]["incoming"] - state[cfg.sku]["backorder"]
                if inv_pos <= rop:
                    cover_target = mean_d * (cfg.lead_time_days + 7) + 1.65 * std_d * math.sqrt(max(cfg.lead_time_days, 1))
                    orders[cfg.sku] = _round_to_pack_and_moq(cover_target - inv_pos, cfg.min_order_qty, cfg.order_pack_size)
                else:
                    orders[cfg.sku] = 0
            return orders

        if policy_name == "seasonal_naive_rop":
            for cfg in sku_configs:
                st = historical_stats.get(cfg.sku, {})
                sn_d = st.get("seasonal_mean", st.get("mean_daily", 2.0))
                std_d = st.get("std_daily", sn_d * 0.3)
                rop = sn_d * cfg.lead_time_days + 1.65 * std_d * math.sqrt(max(cfg.lead_time_days, 1))
                inv_pos = state[cfg.sku]["on_hand"] + state[cfg.sku]["incoming"] - state[cfg.sku]["backorder"]
                if inv_pos <= rop:
                    target = sn_d * (cfg.lead_time_days + 7) + 1.65 * std_d * math.sqrt(max(cfg.lead_time_days, 1))
                    orders[cfg.sku] = _round_to_pack_and_moq(target - inv_pos, cfg.min_order_qty, cfg.order_pack_size)
                else:
                    orders[cfg.sku] = 0
            return orders

        if policy_name == "stocky_ml_rop":
            for cfg in sku_configs:
                fc_series = ml_fc.get(cfg.sku, [])
                p90_series = ml_p90.get(cfg.sku, [])
                mean_d = (
                    sum(fc_series[day : day + 7]) / max(len(fc_series[day : day + 7]), 1)
                    if day < len(fc_series)
                    else historical_stats.get(cfg.sku, {}).get("mean_daily", 2.0)
                )
                p90_d = (
                    sum(p90_series[day : day + 7]) / max(len(p90_series[day : day + 7]), 1)
                    if day < len(p90_series)
                    else mean_d * 1.35
                )
                safety = max(0.0, (p90_d - mean_d) * math.sqrt(max(cfg.lead_time_days, 1)))
                rop = mean_d * cfg.lead_time_days + safety
                inv_pos = state[cfg.sku]["on_hand"] + state[cfg.sku]["incoming"] - state[cfg.sku]["backorder"]
                if inv_pos <= rop:
                    target = mean_d * (cfg.lead_time_days + 7) + safety
                    orders[cfg.sku] = _round_to_pack_and_moq(target - inv_pos, cfg.min_order_qty, cfg.order_pack_size)
                else:
                    orders[cfg.sku] = 0
            return orders

        if policy_name == "stocky_ml_opt":
            # Review and run OR-Tools optimization every 3 days (or day 0) under budget & capacity
            if day % 3 != 0:
                return {cfg.sku: 0 for cfg in sku_configs}

            opt_items: list[OptimizationItemInput] = []
            review_h = 10
            for cfg in sku_configs:
                fc_series = ml_fc.get(cfg.sku, [])
                p90_series = ml_p90.get(cfg.sku, [])
                if day < len(fc_series):
                    slice_50 = [float(x) for x in fc_series[day : day + review_h]]
                    exp_50 = float(sum(slice_50)) * (review_h / max(len(slice_50), 1))
                    daily_50 = slice_50 + ([slice_50[-1]] * (review_h - len(slice_50)) if slice_50 else [0.0] * review_h)
                else:
                    mean_d = historical_stats.get(cfg.sku, {}).get("mean_daily", 2.0)
                    exp_50 = mean_d * review_h
                    daily_50 = [mean_d] * review_h

                if day < len(p90_series):
                    slice_90 = [float(x) for x in p90_series[day : day + review_h]]
                    exp_90 = float(sum(slice_90)) * (review_h / max(len(slice_90), 1))
                    daily_90 = slice_90 + ([slice_90[-1]] * (review_h - len(slice_90)) if slice_90 else [0.0] * review_h)
                else:
                    exp_90 = exp_50 * 1.3
                    daily_90 = [d * 1.3 for d in daily_50]

                daily_10 = [d * 0.7 for d in daily_50]

                opt_items.append(
                    OptimizationItemInput(
                        store_id=cfg.store_id,
                        store_code="SIM",
                        product_id=cfg.product_id,
                        sku=cfg.sku,
                        product_name=cfg.sku,
                        supplier_id=None,
                        supplier_name=None,
                        on_hand_qty=state[cfg.sku]["on_hand"],
                        reserved_qty=state[cfg.sku]["backorder"],
                        incoming_qty=state[cfg.sku]["incoming"],
                        unit_cost=cfg.unit_cost,
                        selling_price=cfg.selling_price,
                        lead_time_days=cfg.lead_time_days,
                        min_order_qty=cfg.min_order_qty,
                        order_pack_size=cfg.order_pack_size,
                        expected_demand_p10=exp_50 * 0.7,
                        expected_demand_p50=exp_50,
                        expected_demand_p90=exp_90,
                        is_perishable=cfg.is_perishable,
                        shelf_life_days=cfg.shelf_life_days,
                        unit_volume=cfg.unit_volume,
                        daily_demand_p10=daily_10,
                        daily_demand_p50=daily_50,
                        daily_demand_p90=daily_90,
                    )
                )

            req_cfg = OptimizationRequestConfig(
                budget_limit=sim_config.budget_per_cycle,
                warehouse_capacity_units=sim_config.warehouse_capacity_units,
                horizon_days=review_h,
                service_level_target=0.95,
                holding_cost_rate_annual=sim_config.holding_cost_rate_annual,
                mode="deterministic",
                solver_time_limit_ms=1500,
                reference_date=date.today(),
                time_indexed=True,
            )
            res = solve_purchasing_plan(opt_items, req_cfg)
            if res["status"] not in ("optimal", "feasible"):
                return {cfg.sku: 0 for cfg in sku_configs}
            return {
                cfg.sku: res["orders"].get((cfg.store_id, cfg.product_id), 0)
                for cfg in sku_configs
            }

        raise ValueError(f"Unknown simulation policy: {policy_name}")

    return _policy
