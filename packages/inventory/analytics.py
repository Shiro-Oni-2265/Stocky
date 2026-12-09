import math
from datetime import UTC, date, datetime, timedelta
from typing import Any

import numpy as np
from scipy import stats
from sqlalchemy import select
from sqlalchemy.orm import Session

from packages.domain.models import (
    Forecast,
    InventoryBatch,
    InventorySnapshot,
    Organization,
    Product,
    ProductCategory,
    SalesDaily,
    Store,
    Supplier,
)


def compute_inventory_intelligence(
    db: Session,
    organization_id: str,
    store_id: str | None = None,
    lookback_days: int = 30,
) -> dict[str, Any]:
    """Computes full SKU-store inventory KPIs, ABC-XYZ segmentation, FEFO expiry risk, and risks.

    Clearly separates observed inventory/sales metrics from estimated cost/opportunity metrics.
    """
    org = db.get(Organization, organization_id)
    annual_holding_rate = float(org.holding_cost_rate_annual) if org else 0.20
    service_level = float(org.default_service_level) if org else 0.95
    z_score = float(stats.norm.ppf(min(0.999, max(0.50, service_level))))

    today = datetime.now(UTC).date()
    start_window = today - timedelta(days=lookback_days)

    snap_stmt = (
        select(InventorySnapshot, Product, Store)
        .join(Product, InventorySnapshot.product_id == Product.id)
        .join(Store, InventorySnapshot.store_id == Store.id)
        .where(
            InventorySnapshot.organization_id == organization_id,
            Product.is_active == True,  # noqa: E712
        )
    )
    if store_id:
        snap_stmt = snap_stmt.where(InventorySnapshot.store_id == store_id)
    snap_rows = db.execute(snap_stmt).all()

    cats = {
        c.id: c.name
        for c in db.scalars(select(ProductCategory).where(ProductCategory.organization_id == organization_id))
    }
    sups = {
        s.id: s
        for s in db.scalars(select(Supplier).where(Supplier.organization_id == organization_id))
    }

    sales_rows = db.scalars(
        select(SalesDaily).where(
            SalesDaily.organization_id == organization_id,
            SalesDaily.sales_date >= start_window,
        )
    ).all()
    sales_by_key: dict[tuple[str, str], list[SalesDaily]] = {}
    for sr in sales_rows:
        sales_by_key.setdefault((sr.store_id, sr.product_id), []).append(sr)

    # Latest forecasts (next 14 days) if available
    latest_origin = db.scalar(
        select(Forecast.origin_date)
        .where(Forecast.organization_id == organization_id)
        .order_by(Forecast.origin_date.desc())
        .limit(1)
    )
    fc_by_key: dict[tuple[str, str], list[Forecast]] = {}
    if latest_origin:
        fc_rows = db.scalars(
            select(Forecast).where(
                Forecast.organization_id == organization_id,
                Forecast.origin_date == latest_origin,
                Forecast.horizon_day <= 14,
            )
        ).all()
        for f in fc_rows:
            fc_by_key.setdefault((f.store_id, f.product_id), []).append(f)

    # Batches sorted FEFO (earliest expiration first)
    batch_rows = db.scalars(
        select(InventoryBatch)
        .where(
            InventoryBatch.organization_id == organization_id,
            InventoryBatch.quantity_remaining > 0,
        )
        .order_by(InventoryBatch.expiration_date.asc())
    ).all()
    batches_by_key: dict[tuple[str, str], list[InventoryBatch]] = {}
    for b in batch_rows:
        batches_by_key.setdefault((b.store_id, b.product_id), []).append(b)

    items: list[dict[str, Any]] = []
    total_revenue_30d = 0.0

    for snap, prod, store in snap_rows:
        key = (store.id, prod.id)
        s_list = sales_by_key.get(key, [])
        fc_list = fc_by_key.get(key, [])
        b_list = batches_by_key.get(key, [])

        # Observed sales stats
        qty_series = [float(s.quantity) for s in s_list]
        rev_30d = sum(float(s.revenue) for s in s_list)
        total_revenue_30d += rev_30d
        sold_30d = sum(qty_series)

        # Account for stockout censoring when estimating demand rate
        uncensored_qtys = [float(s.quantity) for s in s_list if not s.was_stockout]
        hist_avg_daily = (
            float(np.mean(uncensored_qtys))
            if uncensored_qtys
            else (sold_30d / max(len(qty_series), 1) if qty_series else 0.0)
        )
        hist_std_daily = float(np.std(qty_series, ddof=0)) if len(qty_series) > 1 else (hist_avg_daily * 0.35)

        if fc_list:
            expected_avg_daily = float(np.mean([f.p50 for f in fc_list]))
            p90_avg_daily = float(np.mean([f.p90 for f in fc_list]))
            demand_source = "ml_forecast_p50"
        else:
            expected_avg_daily = hist_avg_daily
            p90_avg_daily = hist_avg_daily + 1.28 * hist_std_daily
            demand_source = "historical_uncensored_mean"

        sup = sups.get(prod.supplier_id) if prod.supplier_id else None
        lt_days = prod.lead_time_days or (sup.default_lead_time_days if sup else 3)
        lt_std = float(sup.lead_time_std_days) if sup else 0.5

        on_hand = int(snap.on_hand_qty)
        reserved = int(snap.reserved_qty)
        incoming = int(snap.incoming_qty)
        available = max(0, on_hand - reserved)
        inventory_position = on_hand + incoming - reserved

        zero_demand = expected_avg_daily <= 1e-6
        days_of_cover = None if zero_demand else round(available / expected_avg_daily, 2)

        # Safety stock incorporating demand & lead-time variability + P90 uncertainty cushion
        sigma_d = max(hist_std_daily, max(0.0, (p90_avg_daily - expected_avg_daily) / 1.28155))
        safety_stock = math.ceil(
            z_score * math.sqrt(max(lt_days, 1) * (sigma_d ** 2) + (expected_avg_daily ** 2) * (lt_std ** 2))
        )
        demand_during_lt = expected_avg_daily * lt_days
        reorder_point = math.ceil(demand_during_lt + safety_stock)

        # Turnover & sell-through (observed + annualized)
        avg_inv_units = max(1.0, (on_hand + max(0.0, on_hand - sold_30d * 0.5)) / 2.0)
        turnover_annual = round((sold_30d / avg_inv_units) * (365.0 / max(lookback_days, 1)), 2) if on_hand > 0 else 0.0
        sell_through_rate = round(sold_30d / (sold_30d + on_hand), 4) if (sold_30d + on_hand) > 0 else 0.0

        # Risks
        if zero_demand:
            stockout_score = 0.0
        elif inventory_position <= 0:
            stockout_score = 1.0
        elif inventory_position < demand_during_lt:
            stockout_score = min(1.0, 0.75 + 0.25 * (1.0 - inventory_position / max(demand_during_lt, 1.0)))
        elif inventory_position < reorder_point:
            stockout_score = round(0.45 + 0.30 * (1.0 - inventory_position / max(reorder_point, 1.0)), 3)
        else:
            stockout_score = max(0.0, round(0.20 * (reorder_point / max(inventory_position, 1.0)), 3))

        stockout_level = "high" if stockout_score >= 0.70 else ("medium" if stockout_score >= 0.40 else "low")

        # Overstock / slow-moving / dead-stock
        if zero_demand and on_hand > 0:
            overstock_score = 0.90
            slow_moving = True
            dead_stock = sold_30d <= 2.0
        elif days_of_cover is not None and days_of_cover > 60:
            overstock_score = min(1.0, round(0.55 + (days_of_cover - 60) / 120.0, 3))
            slow_moving = days_of_cover > 45
            dead_stock = sold_30d <= 2.0 and on_hand >= 10
        else:
            overstock_score = 0.15 if (days_of_cover or 0) > 35 else 0.0
            slow_moving = (days_of_cover or 0) > 45
            dead_stock = False
        overstock_level = "high" if overstock_score >= 0.70 else ("medium" if overstock_score >= 0.40 else "low")

        # FEFO Expiration Risk (strictly from recorded batches; never invented)
        batch_data_available = len(b_list) > 0
        expiring_7d_qty = 0
        expiring_14d_qty = 0
        earliest_expiry: date | None = None
        fefo_batches: list[dict[str, Any]] = []
        expected_waste_units = 0.0

        if batch_data_available:
            cum_days_needed = 0.0
            for b in b_list:
                if b.expiration_date and (earliest_expiry is None or b.expiration_date < earliest_expiry):
                    earliest_expiry = b.expiration_date
                days_to_exp = (b.expiration_date - today).days if b.expiration_date else None
                if days_to_exp is not None:
                    if days_to_exp <= 7:
                        expiring_7d_qty += b.quantity_remaining
                    if days_to_exp <= 14:
                        expiring_14d_qty += b.quantity_remaining
                    if expected_avg_daily > 0:
                        sellable_before_exp = max(0.0, (days_to_exp - cum_days_needed) * expected_avg_daily)
                        waste_b = max(0.0, b.quantity_remaining - sellable_before_exp)
                        expected_waste_units += waste_b
                        cum_days_needed += b.quantity_remaining / max(expected_avg_daily, 1e-6)
                    else:
                        if days_to_exp <= 14:
                            expected_waste_units += b.quantity_remaining

                fefo_batches.append(
                    {
                        "batch_code": b.batch_code,
                        "quantity_remaining": b.quantity_remaining,
                        "expiration_date": str(b.expiration_date) if b.expiration_date else None,
                        "days_to_expiry": days_to_exp,
                    }
                )

        expiry_risk_level = (
            "high"
            if (expiring_7d_qty > 0 or expected_waste_units >= 3)
            else ("medium" if expiring_14d_qty > 0 else "low")
        )

        # Financial estimates (explicitly labeled estimated)
        unit_cost = float(prod.purchasing_cost)
        unit_price = float(prod.selling_price)
        unit_margin = max(0.0, unit_price - unit_cost)
        inventory_value = round(on_hand * unit_cost, 2)
        est_holding_cost_30d = round(inventory_value * (annual_holding_rate / 12.0), 2)

        projected_shortage_14d = max(0.0, expected_avg_daily * 14.0 - inventory_position)
        est_lost_sales_14d = round(projected_shortage_14d * unit_margin, 2)

        cv = (hist_std_daily / hist_avg_daily) if hist_avg_daily > 1e-6 else 2.0
        xyz_class = "X" if cv < 0.50 else ("Y" if cv < 1.0 else "Z")

        items.append(
            {
                "store_id": store.id,
                "store_code": store.code,
                "store_name": store.name,
                "product_id": prod.id,
                "sku": prod.sku,
                "product_name": prod.name,
                "category_name": cats.get(prod.category_id, "General"),
                "supplier_id": prod.supplier_id,
                "supplier_name": sup.name if sup else None,
                "on_hand_qty": on_hand,
                "reserved_qty": reserved,
                "incoming_qty": incoming,
                "available_qty": available,
                "inventory_position": inventory_position,
                "unit_cost": unit_cost,
                "selling_price": unit_price,
                "inventory_value": inventory_value,
                "observed_sold_30d": round(sold_30d, 2),
                "observed_revenue_30d": round(rev_30d, 2),
                "expected_avg_daily_demand": round(expected_avg_daily, 3),
                "demand_source": demand_source,
                "zero_demand": zero_demand,
                "days_of_cover": days_of_cover,
                "lead_time_days": lt_days,
                "safety_stock": safety_stock,
                "reorder_point": reorder_point,
                "inventory_turnover_annual": turnover_annual,
                "sell_through_rate": sell_through_rate,
                "stockout_risk_score": round(stockout_score, 3),
                "stockout_risk_level": stockout_level,
                "overstock_risk_score": round(overstock_score, 3),
                "overstock_risk_level": overstock_level,
                "slow_moving": slow_moving,
                "dead_stock": dead_stock,
                "is_perishable": prod.is_perishable,
                "batch_data_available": batch_data_available,
                "expiring_7d_qty": expiring_7d_qty,
                "expiring_14d_qty": expiring_14d_qty,
                "earliest_expiry": str(earliest_expiry) if earliest_expiry else None,
                "expected_waste_units": round(expected_waste_units, 2),
                "expiration_risk_level": expiry_risk_level,
                "fefo_batches": fefo_batches,
                "estimated_holding_cost_30d": est_holding_cost_30d,
                "estimated_lost_sales_opportunity_14d": est_lost_sales_14d,
                "metrics_estimated_note": "Holding cost, lost sales opportunity, and waste are model estimates; on-hand and 30d sales are observed.",
                "abc_class": "C",
                "xyz_class": xyz_class,
                "abc_xyz": f"C{xyz_class}",
                "is_synthetic": snap.is_synthetic or prod.is_synthetic,
            }
        )

    # Compute Pareto ABC classification by 30d revenue
    items_sorted = sorted(items, key=lambda x: x["observed_revenue_30d"], reverse=True)
    cum_rev = 0.0
    for it in items_sorted:
        cum_rev += it["observed_revenue_30d"]
        share = (cum_rev / total_revenue_30d) if total_revenue_30d > 0 else 1.0
        abc = "A" if share <= 0.80 else ("B" if share <= 0.95 else "C")
        it["abc_class"] = abc
        it["abc_xyz"] = f"{abc}{it['xyz_class']}"

    summary = {
        "total_sku_stores": len(items),
        "total_inventory_value": round(sum(i["inventory_value"] for i in items), 2),
        "total_revenue_30d": round(total_revenue_30d, 2),
        "estimated_holding_cost_30d": round(sum(i["estimated_holding_cost_30d"] for i in items), 2),
        "estimated_lost_sales_opportunity_14d": round(sum(i["estimated_lost_sales_opportunity_14d"] for i in items), 2),
        "high_stockout_risk_count": sum(1 for i in items if i["stockout_risk_level"] == "high"),
        "high_overstock_risk_count": sum(1 for i in items if i["overstock_risk_level"] == "high"),
        "expiring_soon_count": sum(1 for i in items if i["expiring_7d_qty"] > 0 or i["expiring_14d_qty"] > 0),
        "dead_stock_count": sum(1 for i in items if i["dead_stock"]),
    }

    return {"summary": summary, "items": items}
