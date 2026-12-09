import csv
import io
from datetime import UTC, datetime, timedelta
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from apps.api.deps import CurrentUser, get_current_user
from apps.api.routers.optimization import list_latest_recommendations
from packages.domain.db import get_db
from packages.domain.models import Forecast, ModelVersion, Product, SalesDaily
from packages.inventory.analytics import compute_inventory_intelligence

router = APIRouter(prefix="/reports", tags=["reports"])

REPORT_TYPES = {
    "daily_inventory_summary",
    "weekly_business_performance",
    "demand_forecast",
    "stockout_risk",
    "overstock",
    "expiration_risk",
    "purchasing_recommendation",
    "model_performance",
}


def _to_csv_response(filename: str, rows: list[dict[str, Any]]) -> Response:
    buf = io.StringIO()
    if rows:
        headers = list(rows[0].keys())
        writer = csv.DictWriter(buf, fieldnames=headers)
        writer.writeheader()
        for r in rows:
            writer.writerow({k: ("" if v is None else v) for k, v in r.items()})
    else:
        buf.write("message\nNo records available\n")
    return Response(
        content=buf.getvalue(),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}.csv"'},
    )


@router.get("/{report_type}")
def get_report(
    report_type: str,
    format: Literal["json", "csv"] = Query(default="json"),
    current_user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if report_type not in REPORT_TYPES:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Unknown report type.")

    rows: list[dict[str, Any]] = []
    meta: dict[str, Any] = {"report_type": report_type, "generated_at": datetime.now(UTC).isoformat()}

    if report_type in ("daily_inventory_summary", "stockout_risk", "overstock", "expiration_risk"):
        intel = compute_inventory_intelligence(db, current_user.organization_id)
        items = intel["items"]
        if report_type == "stockout_risk":
            items = [i for i in items if i["stockout_risk_level"] in ("high", "medium")]
            items.sort(key=lambda x: x["stockout_risk_score"], reverse=True)
        elif report_type == "overstock":
            items = [i for i in items if i["overstock_risk_level"] in ("high", "medium") or i["dead_stock"]]
            items.sort(key=lambda x: x["overstock_risk_score"], reverse=True)
        elif report_type == "expiration_risk":
            items = [i for i in items if i["expiring_14d_qty"] > 0 or i["expected_waste_units"] > 0]
            items.sort(key=lambda x: x["expiring_7d_qty"], reverse=True)
        rows = [
            {
                "store_code": i["store_code"],
                "sku": i["sku"],
                "product_name": i["product_name"],
                "on_hand_qty": i["on_hand_qty"],
                "incoming_qty": i["incoming_qty"],
                "inventory_position": i["inventory_position"],
                "days_of_cover": i["days_of_cover"],
                "reorder_point": i["reorder_point"],
                "abc_xyz": i["abc_xyz"],
                "stockout_risk": i["stockout_risk_level"],
                "overstock_risk": i["overstock_risk_level"],
                "expiring_7d_qty": i["expiring_7d_qty"],
                "inventory_value": i["inventory_value"],
            }
            for i in items
        ]
        meta["summary"] = intel["summary"]

    elif report_type == "weekly_business_performance":
        today = datetime.now(UTC).date()
        start_14 = today - timedelta(days=14)
        sales = db.scalars(
            select(SalesDaily).where(
                SalesDaily.organization_id == current_user.organization_id,
                SalesDaily.sales_date >= start_14,
            )
        ).all()
        by_day: dict[str, dict[str, Any]] = {}
        for s in sales:
            dk = str(s.sales_date)
            b = by_day.setdefault(dk, {"date": dk, "units_sold": 0.0, "revenue": 0.0, "promo_units": 0.0})
            b["units_sold"] += float(s.quantity)
            b["revenue"] += float(s.revenue)
            if s.on_promotion:
                b["promo_units"] += float(s.quantity)
        rows = [by_day[k] for k in sorted(by_day)]

    elif report_type == "demand_forecast":
        latest_origin = db.scalar(
            select(Forecast.origin_date)
            .where(Forecast.organization_id == current_user.organization_id)
            .order_by(Forecast.origin_date.desc())
            .limit(1)
        )
        if latest_origin:
            prods = {
                p.id: (p.sku, p.name)
                for p in db.scalars(select(Product).where(Product.organization_id == current_user.organization_id))
            }
            fcs = db.scalars(
                select(Forecast).where(
                    Forecast.organization_id == current_user.organization_id,
                    Forecast.origin_date == latest_origin,
                )
            ).all()
            rows = [
                {
                    "origin_date": str(f.origin_date),
                    "target_date": str(f.target_date),
                    "horizon_day": f.horizon_day,
                    "sku": prods.get(f.product_id, ("", ""))[0],
                    "product_name": prods.get(f.product_id, ("", ""))[1],
                    "p10": f.p10,
                    "p50": f.p50,
                    "p90": f.p90,
                    "is_fallback": f.is_fallback,
                }
                for f in fcs
            ]

    elif report_type == "purchasing_recommendation":
        rec_data = list_latest_recommendations(current_user=current_user, db=db)
        rows = [
            {
                "store_code": r["store_code"],
                "sku": r["sku"],
                "product_name": r["product_name"],
                "action": r["action"],
                "recommended_qty": r["recommended_qty"],
                "expected_demand": r["expected_demand"],
                "current_stock": r["current_stock"],
                "estimated_cost": r["estimated_cost"],
                "expected_delivery_date": r["expected_delivery_date"],
                "risk_if_ignored": r["risk_if_ignored"],
            }
            for r in rec_data.get("recommendations", [])
        ]

    elif report_type == "model_performance":
        mvs = db.scalars(
            select(ModelVersion)
            .where(ModelVersion.organization_id == current_user.organization_id)
            .order_by(ModelVersion.created_at.desc())
        ).all()
        rows = [
            {
                "version": m.version,
                "algorithm": m.algorithm,
                "status": m.status,
                "is_active": m.is_active,
                "mae": m.metrics_json.get("mae"),
                "rmse": m.metrics_json.get("rmse"),
                "wape": m.metrics_json.get("wape"),
                "coverage_80": m.metrics_json.get("coverage_80"),
                "training_duration_sec": m.training_duration_sec,
                "created_at": m.created_at.isoformat(),
            }
            for m in mvs
        ]

    if format == "csv":
        return _to_csv_response(report_type, rows)
    return {**meta, "row_count": len(rows), "rows": rows}
