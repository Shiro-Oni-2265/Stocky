import json
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

from pydantic import BaseModel, Field, ValidationError
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from apps.api.deps import CurrentUser
from apps.api.routers.optimization import (
    OptimizationRunRequest,
    SimulationRunRequest,
    execute_optimization_for_org,
    execute_simulation_for_org,
)
from packages.domain.models import (
    Anomaly,
    Forecast,
    ModelVersion,
    Product,
    SalesDaily,
    Store,
    Supplier,
)
from packages.domain.security import UserRole
from packages.inventory.analytics import compute_inventory_intelligence


def sanitize_untrusted_text(val: str | None) -> str:
    """Marks and truncates DB/user strings so they are never treated as system instructions."""
    if not val:
        return ""
    cleaned = val.replace("```", "'''").strip()
    return cleaned[:300]


class EmptyInput(BaseModel):
    store_id: str | None = None


class ProductDetailsInput(BaseModel):
    sku_or_name: str = Field(min_length=1, max_length=120)


class SalesHistoryInput(BaseModel):
    sku_or_name: str | None = None
    days: int = Field(default=30, ge=1, le=180)


class DemandForecastInput(BaseModel):
    sku_or_name: str | None = None
    horizon_days: int = Field(default=14, ge=1, le=28)


class TopNInput(BaseModel):
    limit: int = Field(default=8, ge=1, le=30)
    store_id: str | None = None


class AnomalyFilterInput(BaseModel):
    severity: str | None = None
    status: str | None = "open"
    limit: int = Field(default=10, ge=1, le=30)


class OptimizePlanInput(BaseModel):
    budget_limit: Decimal = Field(default=Decimal("5000000"), ge=0, max_digits=14, decimal_places=2)
    horizon_days: int = Field(default=14, ge=1, le=28)
    mode: str = Field(default="deterministic", pattern="^(deterministic|stochastic)$")
    lead_time_delta_days: int = Field(default=0, ge=-5, le=30)
    demand_multiplier: float = Field(default=1.0, ge=0.2, le=5.0)


class SimulateScenarioInput(BaseModel):
    horizon_days: int = Field(default=30, ge=7, le=90)
    budget_per_cycle: Decimal = Field(default=Decimal("5000000"), ge=0, max_digits=14, decimal_places=2)
    demand_multiplier: float = Field(default=1.0, ge=0.2, le=5.0)
    lead_time_jitter_prob: float = Field(default=0.0, ge=0.0, le=1.0)
    random_seed: int = Field(default=42, ge=0, le=999999)


class DraftPOItemSpec(BaseModel):
    sku: str = Field(min_length=1, max_length=80)
    ordered_qty: int = Field(ge=1, le=100000)


class CreateDraftPOInput(BaseModel):
    store_code: str | None = None
    notes: str | None = Field(default=None, max_length=300)
    items: list[DraftPOItemSpec] = Field(min_length=1, max_length=30)


class ToolSpec:
    def __init__(
        self,
        name: str,
        description: str,
        schema: type[BaseModel],
        fn: Callable[[Session, CurrentUser, Any], dict[str, Any]],
        requires_approval: bool = False,
        allowed_roles: tuple[str, ...] | None = None,
    ):
        self.name = name
        self.description = description
        self.schema = schema
        self.fn = fn
        self.requires_approval = requires_approval
        self.allowed_roles = allowed_roles


def _tool_get_inventory_summary(db: Session, user: CurrentUser, args: EmptyInput) -> dict[str, Any]:
    intel = compute_inventory_intelligence(db, user.organization_id, store_id=args.store_id)
    return {
        "summary": intel["summary"],
        "top_abc_a": [
            {
                "sku": i["sku"],
                "product_name": sanitize_untrusted_text(i["product_name"]),
                "on_hand": i["on_hand_qty"],
                "days_of_cover": i["days_of_cover"],
                "abc_xyz": i["abc_xyz"],
            }
            for i in intel["items"]
            if i["abc_class"] == "A"
        ][:8],
    }


def _tool_get_product_details(db: Session, user: CurrentUser, args: ProductDetailsInput) -> dict[str, Any]:
    q = f"%{args.sku_or_name.strip()}%"
    prod = db.scalar(
        select(Product).where(
            Product.organization_id == user.organization_id,
            (Product.sku.ilike(q)) | (Product.name.ilike(q)),
        )
    )
    if not prod:
        return {"found": False, "message": f"No product matching '{args.sku_or_name}'."}
    intel = compute_inventory_intelligence(db, user.organization_id)
    matching = [i for i in intel["items"] if i["product_id"] == prod.id]
    return {
        "found": True,
        "sku": prod.sku,
        "name": sanitize_untrusted_text(prod.name),
        "untrusted_description": sanitize_untrusted_text(prod.description),
        "selling_price": float(prod.selling_price),
        "purchasing_cost": float(prod.purchasing_cost),
        "lead_time_days": prod.lead_time_days,
        "min_order_qty": prod.min_order_qty,
        "order_pack_size": prod.order_pack_size,
        "store_metrics": matching,
    }


def _tool_get_sales_history(db: Session, user: CurrentUser, args: SalesHistoryInput) -> dict[str, Any]:
    cutoff = datetime.now(UTC).date() - timedelta(days=args.days)
    stmt = (
        select(SalesDaily.sales_date, func.sum(SalesDaily.quantity), func.sum(SalesDaily.revenue))
        .join(Product, SalesDaily.product_id == Product.id)
        .where(
            SalesDaily.organization_id == user.organization_id,
            SalesDaily.sales_date >= cutoff,
        )
    )
    if args.sku_or_name:
        q = f"%{args.sku_or_name.strip()}%"
        stmt = stmt.where((Product.sku.ilike(q)) | (Product.name.ilike(q)))
    rows = db.execute(stmt.group_by(SalesDaily.sales_date).order_by(SalesDaily.sales_date.asc())).all()
    total_units = round(sum(float(q) for _, q, _ in rows), 2)
    total_rev = round(sum(float(r) for _, _, r in rows), 2)
    mid = len(rows) // 2
    first_half = sum(float(q) for _, q, _ in rows[:mid]) if mid > 0 else 0.0
    second_half = sum(float(q) for _, q, _ in rows[mid:]) if mid > 0 else total_units
    trend_pct = round(((second_half - first_half) / first_half) * 100.0, 1) if first_half > 0 else 0.0
    return {
        "days": args.days,
        "total_units": total_units,
        "total_revenue": total_rev,
        "half_period_change_pct": trend_pct,
        "recent_7_days": [{"date": str(d), "units": float(q), "revenue": float(r)} for d, q, r in rows[-7:]],
    }


def _tool_get_demand_forecast(db: Session, user: CurrentUser, args: DemandForecastInput) -> dict[str, Any]:
    latest_origin = db.scalar(
        select(Forecast.origin_date)
        .where(Forecast.organization_id == user.organization_id)
        .order_by(Forecast.origin_date.desc())
        .limit(1)
    )
    if not latest_origin:
        return {"available": False, "message": "No forecasts generated yet. Train or run forecasting first."}

    stmt = (
        select(
            Product.sku,
            Product.name,
            func.sum(Forecast.p10),
            func.sum(Forecast.p50),
            func.sum(Forecast.p90),
        )
        .join(Product, Forecast.product_id == Product.id)
        .where(
            Forecast.organization_id == user.organization_id,
            Forecast.origin_date == latest_origin,
            Forecast.horizon_day <= args.horizon_days,
        )
    )
    if args.sku_or_name:
        q = f"%{args.sku_or_name.strip()}%"
        stmt = stmt.where((Product.sku.ilike(q)) | (Product.name.ilike(q)))
    rows = db.execute(stmt.group_by(Product.id, Product.sku, Product.name).order_by(func.sum(Forecast.p50).desc()).limit(10)).all()
    return {
        "available": True,
        "origin_date": str(latest_origin),
        "horizon_days": args.horizon_days,
        "items": [
            {
                "sku": sku,
                "product_name": sanitize_untrusted_text(name),
                "p10_total": round(float(p10), 1),
                "p50_total": round(float(p50), 1),
                "p90_total": round(float(p90), 1),
            }
            for sku, name, p10, p50, p90 in rows
        ],
    }


def _tool_get_stockout_risks(db: Session, user: CurrentUser, args: TopNInput) -> dict[str, Any]:
    intel = compute_inventory_intelligence(db, user.organization_id, store_id=args.store_id)
    risks = sorted(intel["items"], key=lambda x: x["stockout_risk_score"], reverse=True)[: args.limit]
    return {
        "high_risk_count": intel["summary"]["high_stockout_risk_count"],
        "items": [
            {
                "sku": r["sku"],
                "product_name": sanitize_untrusted_text(r["product_name"]),
                "store_code": r["store_code"],
                "on_hand": r["on_hand_qty"],
                "incoming": r["incoming_qty"],
                "days_of_cover": r["days_of_cover"],
                "reorder_point": r["reorder_point"],
                "stockout_risk_level": r["stockout_risk_level"],
                "stockout_risk_score": r["stockout_risk_score"],
            }
            for r in risks
        ],
    }


def _tool_get_overstock_risks(db: Session, user: CurrentUser, args: TopNInput) -> dict[str, Any]:
    intel = compute_inventory_intelligence(db, user.organization_id, store_id=args.store_id)
    risks = sorted(intel["items"], key=lambda x: x["overstock_risk_score"], reverse=True)[: args.limit]
    return {
        "high_overstock_count": intel["summary"]["high_overstock_risk_count"],
        "dead_stock_count": intel["summary"]["dead_stock_count"],
        "items": [
            {
                "sku": r["sku"],
                "product_name": sanitize_untrusted_text(r["product_name"]),
                "store_code": r["store_code"],
                "on_hand": r["on_hand_qty"],
                "days_of_cover": r["days_of_cover"],
                "dead_stock": r["dead_stock"],
                "overstock_risk_level": r["overstock_risk_level"],
                "inventory_value": r["inventory_value"],
            }
            for r in risks
        ],
    }


def _tool_get_expiration_risks(db: Session, user: CurrentUser, args: TopNInput) -> dict[str, Any]:
    intel = compute_inventory_intelligence(db, user.organization_id, store_id=args.store_id)
    perish = [
        i for i in intel["items"] if i["expiring_14d_qty"] > 0 or i["expected_waste_units"] > 0
    ]
    perish.sort(key=lambda x: (x["expiring_7d_qty"], x["expected_waste_units"]), reverse=True)
    return {
        "expiring_soon_count": len(perish),
        "items": [
            {
                "sku": p["sku"],
                "product_name": sanitize_untrusted_text(p["product_name"]),
                "store_code": p["store_code"],
                "expiring_7d_qty": p["expiring_7d_qty"],
                "expiring_14d_qty": p["expiring_14d_qty"],
                "earliest_expiry": p["earliest_expiry"],
                "expected_waste_units": p["expected_waste_units"],
                "batch_data_available": p["batch_data_available"],
            }
            for p in perish[: args.limit]
        ],
    }


def _tool_get_detected_anomalies(db: Session, user: CurrentUser, args: AnomalyFilterInput) -> dict[str, Any]:
    stmt = (
        select(Anomaly, Product.sku, Product.name)
        .outerjoin(Product, Anomaly.product_id == Product.id)
        .where(Anomaly.organization_id == user.organization_id)
    )
    if args.severity:
        stmt = stmt.where(Anomaly.severity == args.severity)
    if args.status:
        stmt = stmt.where(Anomaly.status == args.status)
    rows = db.execute(stmt.order_by(Anomaly.detected_at.desc()).limit(args.limit)).all()
    return {
        "count": len(rows),
        "anomalies": [
            {
                "id": a.id,
                "sku": sku,
                "product_name": sanitize_untrusted_text(pname),
                "anomaly_type": a.anomaly_type,
                "severity": a.severity,
                "observed_value": a.observed_value,
                "expected_value": a.expected_value,
                "expected_range": [a.expected_low, a.expected_high],
                "detected_for_date": str(a.detected_for_date),
                "recommended_action": a.recommended_action,
            }
            for a, sku, pname in rows
        ],
    }


def _tool_optimize_purchase_plan(db: Session, user: CurrentUser, args: OptimizePlanInput) -> dict[str, Any]:
    res = execute_optimization_for_org(
        db,
        user.organization_id,
        OptimizationRunRequest(
            budget_limit=args.budget_limit,
            horizon_days=args.horizon_days,
            mode=args.mode,
            lead_time_delta_days=args.lead_time_delta_days,
            demand_multiplier=args.demand_multiplier,
        ),
        user_id=user.id,
        persist=False,
    )
    # Keep every selected line: a presentation limit can invalidate a supplier minimum.
    reorders = [r for r in res["recommendations"] if r["action"] == "reorder"]
    stop_items = [r for r in res["recommendations"] if r["action"] in ("do_not_reorder", "discount")][:8]
    return {
        "status": res["status"],
        "validation_passed": res["validation"]["passed"],
        "budget_limit": res["budget_limit"],
        "total_allocated_cost": res["total_allocated_cost"],
        "solve_time_ms": res["solve_time_ms"],
        "explanation": res["explanation"],
        "top_reorders": [
            {
                "sku": r["sku"],
                "product_name": sanitize_untrusted_text(r["product_name"]),
                "store_code": r["store_code"],
                "supplier_id": r["supplier_id"],
                "recommended_qty": r["recommended_qty"],
                "expected_demand": r["expected_demand"],
                "current_stock": r["current_stock"],
                "estimated_cost": r["estimated_cost"],
                "risk_if_ignored": r["risk_if_ignored"],
            }
            for r in reorders
        ],
        "do_not_reorder_sample": [
            {
                "sku": r["sku"],
                "product_name": sanitize_untrusted_text(r["product_name"]),
                "action": r["action"],
                "current_stock": r["current_stock"],
                "expected_demand": r["expected_demand"],
            }
            for r in stop_items
        ],
    }


def _tool_simulate_inventory_scenario(db: Session, user: CurrentUser, args: SimulateScenarioInput) -> dict[str, Any]:
    res = execute_simulation_for_org(
        db,
        user.organization_id,
        SimulationRunRequest(
            name="Copilot Simulation",
            horizon_days=args.horizon_days,
            random_seed=args.random_seed,
            budget_per_cycle=args.budget_per_cycle,
            demand_multiplier=args.demand_multiplier,
            lead_time_jitter_prob=args.lead_time_jitter_prob,
        ),
        user_id=user.id,
        persist=False,
    )
    return {
        "horizon_days": res["horizon_days"],
        "summary_table": res["summary_table"],
        "comparison_summary": res["comparison_summary"],
    }


def _tool_compare_inventory_policies(db: Session, user: CurrentUser, args: EmptyInput) -> dict[str, Any]:
    return _tool_simulate_inventory_scenario(db, user, SimulateScenarioInput())


def _tool_create_purchase_order_draft(db: Session, user: CurrentUser, args: CreateDraftPOInput) -> dict[str, Any]:
    """Prepares a validated draft PO payload for Human-in-the-Loop approval (never writes directly)."""
    store = (
        db.scalar(select(Store).where(Store.organization_id == user.organization_id, Store.code == args.store_code))
        if args.store_code
        else db.scalar(select(Store).where(Store.organization_id == user.organization_id))
    )
    if not store:
        return {"error": "Store not found in organization."}

    resolved_items = []
    total = Decimal("0.00")
    supplier_id = None
    for spec in args.items:
        prod = db.scalar(
            select(Product).where(Product.organization_id == user.organization_id, Product.sku == spec.sku)
        )
        if not prod:
            return {"error": f"SKU '{spec.sku}' not found in organization."}
        if not resolved_items:
            supplier_id = prod.supplier_id
        elif supplier_id != prod.supplier_id:
            return {"error": "A purchase order must contain products from one supplier only."}
        line_total = (prod.purchasing_cost * Decimal(spec.ordered_qty)).quantize(Decimal("0.01"))
        total += line_total
        resolved_items.append(
            {
                "product_id": prod.id,
                "sku": prod.sku,
                "product_name": sanitize_untrusted_text(prod.name),
                "ordered_qty": spec.ordered_qty,
                "unit_cost": float(prod.purchasing_cost),
                "line_total": float(line_total),
            }
        )

    if supplier_id:
        supplier = db.scalar(select(Supplier).where(
            Supplier.id == supplier_id, Supplier.organization_id == user.organization_id,
        ))
        if supplier is None:
            return {"error": "Supplier not found in organization."}
        if total < supplier.min_order_value:
            return {"error": f"Purchase order total {total} is below supplier minimum {supplier.min_order_value}."}

    return {
        "pending_approval": True,
        "store_id": store.id,
        "store_code": store.code,
        "supplier_id": supplier_id,
        "notes": sanitize_untrusted_text(args.notes) or "Created via Stocky AI Copilot (HITL approved)",
        "estimated_total_amount": float(total),
        "items": resolved_items,
    }


def _tool_get_model_performance(db: Session, user: CurrentUser, _args: EmptyInput) -> dict[str, Any]:
    mv = db.scalar(
        select(ModelVersion)
        .where(ModelVersion.organization_id == user.organization_id)
        .order_by(ModelVersion.is_active.desc(), ModelVersion.created_at.desc())
        .limit(1)
    )
    if not mv:
        return {"available": False, "message": "No trained model versions found."}
    return {
        "available": True,
        "version": mv.version,
        "algorithm": mv.algorithm,
        "status": mv.status,
        "is_active": mv.is_active,
        "metrics": mv.metrics_json,
        "baseline_comparison": mv.baseline_comparison_json.get("models", {}),
        "mae_vs_seasonal_naive_pct": mv.baseline_comparison_json.get("mae_vs_seasonal_naive_pct"),
        "top_features": mv.feature_importance_json[:6],
    }


TOOL_REGISTRY: dict[str, ToolSpec] = {
    "get_inventory_summary": ToolSpec(
        "get_inventory_summary",
        "Get overall inventory value, risk counts, and top ABC-A items.",
        EmptyInput,
        _tool_get_inventory_summary,
    ),
    "get_product_details": ToolSpec(
        "get_product_details",
        "Inspect a specific product by SKU or name.",
        ProductDetailsInput,
        _tool_get_product_details,
    ),
    "get_sales_history": ToolSpec(
        "get_sales_history",
        "Get historical sales volume, revenue, and trend over N days.",
        SalesHistoryInput,
        _tool_get_sales_history,
    ),
    "get_demand_forecast": ToolSpec(
        "get_demand_forecast",
        "Get ML demand forecasts (P10/P50/P90) over 7-28 days.",
        DemandForecastInput,
        _tool_get_demand_forecast,
    ),
    "get_stockout_risks": ToolSpec(
        "get_stockout_risks",
        "List products with highest stockout risk and days of cover.",
        TopNInput,
        _tool_get_stockout_risks,
    ),
    "get_overstock_risks": ToolSpec(
        "get_overstock_risks",
        "List overstocked, slow-moving, or dead-stock items.",
        TopNInput,
        _tool_get_overstock_risks,
    ),
    "get_expiration_risks": ToolSpec(
        "get_expiration_risks",
        "List perishable batches at risk of expiring within 7-14 days.",
        TopNInput,
        _tool_get_expiration_risks,
    ),
    "get_detected_anomalies": ToolSpec(
        "get_detected_anomalies",
        "List detected demand or inventory anomalies with evidence.",
        AnomalyFilterInput,
        _tool_get_detected_anomalies,
    ),
    "optimize_purchase_plan": ToolSpec(
        "optimize_purchase_plan",
        "Run OR-Tools constrained purchasing optimization with a given budget and lead-time shift.",
        OptimizePlanInput,
        _tool_optimize_purchase_plan,
    ),
    "simulate_inventory_scenario": ToolSpec(
        "simulate_inventory_scenario",
        "Simulate inventory replenishment policies under custom demand, budget, or delay assumptions.",
        SimulateScenarioInput,
        _tool_simulate_inventory_scenario,
    ),
    "compare_inventory_policies": ToolSpec(
        "compare_inventory_policies",
        "Compare all 5 inventory policies (fixed threshold, historical avg, seasonal naive, ML ROP, ML+OR-Tools).",
        EmptyInput,
        _tool_compare_inventory_policies,
    ),
    "create_purchase_order_draft": ToolSpec(
        "create_purchase_order_draft",
        "Propose a draft purchase order for Human-in-the-Loop user approval.",
        CreateDraftPOInput,
        _tool_create_purchase_order_draft,
        requires_approval=True,
        allowed_roles=(UserRole.ORG_ADMIN.value, UserRole.STORE_MANAGER.value, UserRole.INVENTORY_STAFF.value),
    ),
    "get_model_performance": ToolSpec(
        "get_model_performance",
        "Get forecasting model accuracy metrics, baseline comparisons, and top features.",
        EmptyInput,
        _tool_get_model_performance,
    ),
}


def execute_validated_tool(
    db: Session,
    user: CurrentUser,
    tool_name: str,
    raw_args: dict[str, Any],
) -> tuple[dict[str, Any], bool]:
    """Validates RBAC + Pydantic arguments and runs the allowlisted tool."""
    spec = TOOL_REGISTRY.get(tool_name)
    if not spec:
        raise ValueError(f"Tool '{tool_name}' is not allowlisted.")
    if spec.allowed_roles and user.role not in spec.allowed_roles:
        raise PermissionError(f"Role '{user.role}' is not authorized to invoke '{tool_name}'.")
    try:
        parsed = spec.schema(**(raw_args or {}))
    except ValidationError as exc:
        raise ValueError(f"Invalid parameters for {tool_name}: {exc}") from exc

    output = spec.fn(db, user, parsed)
    # Ensure JSON serializability
    serialized = json.loads(json.dumps(output, default=str))
    return serialized, spec.requires_approval
