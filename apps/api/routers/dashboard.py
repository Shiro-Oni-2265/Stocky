from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from apps.api.deps import CurrentUser, get_current_user
from packages.domain.db import get_db
from packages.domain.models import (
    Anomaly,
    Forecast,
    InventoryRecommendation,
    OptimizationRun,
    Product,
    SalesDaily,
)
from packages.inventory.analytics import compute_inventory_intelligence

router = APIRouter(prefix="/dashboard", tags=["dashboard"])


@router.get("/executive")
def get_executive_dashboard(
    store_id: str | None = None,
    days: int = Query(default=30, ge=7, le=180),
    current_user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Computes real executive KPIs, demand trends, risks, anomalies, and recommendations from DB."""
    intel = compute_inventory_intelligence(db, current_user.organization_id, store_id=store_id, lookback_days=days)
    items = intel["items"]
    summary = intel["summary"]

    today = datetime.now(UTC).date()
    start_d = today - timedelta(days=days)

    sales_stmt = select(SalesDaily).where(
        SalesDaily.organization_id == current_user.organization_id,
        SalesDaily.sales_date >= start_d,
    )
    if store_id:
        sales_stmt = sales_stmt.where(SalesDaily.store_id == store_id)
    sales_rows = db.scalars(sales_stmt).all()

    prod_costs = {
        p.id: float(p.purchasing_cost)
        for p in db.scalars(select(Product).where(Product.organization_id == current_user.organization_id))
    }

    daily_rev: dict[str, dict[str, float]] = {}
    total_revenue = 0.0
    total_cogs = 0.0
    for s in sales_rows:
        rev = float(s.revenue)
        cogs = float(s.quantity) * prod_costs.get(s.product_id, 0.0)
        total_revenue += rev
        total_cogs += cogs
        dkey = str(s.sales_date)
        bucket = daily_rev.setdefault(dkey, {"date": dkey, "revenue": 0.0, "units": 0.0})
        bucket["revenue"] = round(bucket["revenue"] + rev, 2)
        bucket["units"] = round(bucket["units"] + float(s.quantity), 2)

    est_gross_margin_amount = round(total_revenue - total_cogs, 2)
    est_gross_margin_pct = round((est_gross_margin_amount / total_revenue) * 100.0, 2) if total_revenue > 0 else 0.0

    # Forecasted demand over next 14 days
    latest_origin = db.scalar(
        select(Forecast.origin_date)
        .where(Forecast.organization_id == current_user.organization_id)
        .order_by(Forecast.origin_date.desc())
        .limit(1)
    )
    forecast_next_14d_units = 0.0
    forecast_series: list[dict] = []
    if latest_origin:
        fc_stmt = select(Forecast).where(
            Forecast.organization_id == current_user.organization_id,
            Forecast.origin_date == latest_origin,
            Forecast.horizon_day <= 14,
        )
        if store_id:
            fc_stmt = fc_stmt.where(Forecast.store_id == store_id)
        fc_rows = db.scalars(fc_stmt).all()
        by_tdate: dict[str, dict[str, float]] = {}
        for f in fc_rows:
            forecast_next_14d_units += f.p50
            dk = str(f.target_date)
            b = by_tdate.setdefault(dk, {"date": dk, "p10": 0.0, "p50": 0.0, "p90": 0.0})
            b["p10"] = round(b["p10"] + f.p10, 2)
            b["p50"] = round(b["p50"] + f.p50, 2)
            b["p90"] = round(b["p90"] + f.p90, 2)
        forecast_series = [by_tdate[k] for k in sorted(by_tdate)]

    # Latest optimization budget & top recommendations
    latest_opt = db.scalar(
        select(OptimizationRun)
        .where(OptimizationRun.organization_id == current_user.organization_id)
        .order_by(OptimizationRun.created_at.desc())
        .limit(1)
    )
    recommended_budget = float(latest_opt.total_allocated_cost) if latest_opt else 0.0
    top_recs = []
    if latest_opt:
        recs = db.scalars(
            select(InventoryRecommendation)
            .where(
                InventoryRecommendation.organization_id == current_user.organization_id,
                InventoryRecommendation.optimization_run_id == latest_opt.id,
                InventoryRecommendation.action == "reorder",
            )
            .order_by(InventoryRecommendation.priority_score.desc())
            .limit(6)
        ).all()
        prod_names = {
            p.id: (p.sku, p.name)
            for p in db.scalars(select(Product).where(Product.organization_id == current_user.organization_id))
        }
        top_recs = [
            {
                "product_id": r.product_id,
                "sku": prod_names.get(r.product_id, ("", ""))[0],
                "product_name": prod_names.get(r.product_id, ("", ""))[1],
                "action": r.action,
                "recommended_qty": r.recommended_qty,
                "estimated_cost": float(r.estimated_cost),
                "risk_if_ignored": r.risk_if_ignored,
            }
            for r in recs
        ]

    recent_anomalies = db.scalars(
        select(Anomaly)
        .where(Anomaly.organization_id == current_user.organization_id)
        .order_by(Anomaly.detected_at.desc())
        .limit(6)
    ).all()

    return {
        "kpis": {
            "total_inventory_value": summary["total_inventory_value"],
            "revenue_period": round(total_revenue, 2),
            "estimated_gross_margin_amount": est_gross_margin_amount,
            "estimated_gross_margin_pct": est_gross_margin_pct,
            "stockout_risk_count": summary["high_stockout_risk_count"],
            "overstock_risk_count": summary["high_overstock_risk_count"],
            "expiring_inventory_count": summary["expiring_soon_count"],
            "forecasted_demand_14d_units": round(forecast_next_14d_units, 1),
            "recommended_purchasing_budget": recommended_budget,
            "total_sku_stores": summary["total_sku_stores"],
        },
        "sales_trend": [daily_rev[k] for k in sorted(daily_rev)],
        "forecast_trend": forecast_series,
        "stockout_risks": [i for i in items if i["stockout_risk_level"] in ("high", "medium")][:8],
        "overstock_risks": [i for i in items if i["overstock_risk_level"] in ("high", "medium")][:8],
        "recent_anomalies": [
            {
                "id": a.id,
                "anomaly_type": a.anomaly_type,
                "severity": a.severity,
                "status": a.status,
                "observed_value": a.observed_value,
                "expected_value": a.expected_value,
                "detected_for_date": str(a.detected_for_date),
                "recommended_action": a.recommended_action,
            }
            for a in recent_anomalies
        ],
        "top_recommendations": top_recs,
        "data_provenance": {
            "contains_synthetic_data": any(i["is_synthetic"] for i in items),
            "note": "Observed sales and inventory are separated from ML forecasts and estimated holding/margin metrics.",
        },
    }
