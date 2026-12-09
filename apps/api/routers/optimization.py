from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any, Literal

import numpy as np
from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from apps.api.deps import CurrentUser, get_current_user, require_roles
from packages.domain.audit import record_audit_log
from packages.domain.db import get_db
from packages.domain.models import (
    Forecast,
    InventoryBatch,
    InventoryRecommendation,
    InventorySnapshot,
    OptimizationRun,
    Organization,
    Product,
    SalesDaily,
    Scenario,
    SimulationRun,
    Store,
    Supplier,
)
from packages.domain.security import UserRole
from packages.optimization.explainer import build_recommendations
from packages.optimization.formulation import (
    OptimizationItemInput,
    OptimizationRequestConfig,
    solve_purchasing_plan,
)
from packages.optimization.validator import validate_solution
from packages.simulation.comparator import compare_all_policies
from packages.simulation.simulator import SimBatch, SimSKUConfig, SimulationConfig

router = APIRouter(tags=["optimization_simulation_scenarios"])


class OptimizationRunRequest(BaseModel):
    budget_limit: Decimal = Field(default=Decimal("5000000"), ge=0, max_digits=14, decimal_places=2)
    warehouse_capacity_units: int | None = Field(default=None, ge=1)
    horizon_days: int = Field(default=14, ge=1, le=28)
    service_level_target: float = Field(default=0.95, ge=0.50, le=0.999)
    mode: Literal["deterministic", "stochastic"] = "deterministic"
    store_id: str | None = None
    demand_multiplier: float = Field(default=1.0, ge=0.2, le=5.0)
    lead_time_delta_days: int = Field(default=0, ge=-5, le=30)
    cost_multiplier: float = Field(default=1.0, ge=0.2, le=5.0)
    price_multiplier: float = Field(default=1.0, ge=0.2, le=5.0)


class SimulationRunRequest(BaseModel):
    name: str = Field(default="Policy Benchmark Simulation", max_length=160)
    horizon_days: int = Field(default=30, ge=7, le=90)
    random_seed: int = Field(default=42, ge=0, le=999999)
    budget_per_cycle: Decimal = Field(default=Decimal("5000000"), ge=0, max_digits=14, decimal_places=2)
    warehouse_capacity_units: int | None = Field(default=None, ge=1)
    demand_multiplier: float = Field(default=1.0, ge=0.2, le=5.0)
    lead_time_jitter_prob: float = Field(default=0.0, ge=0.0, le=1.0)
    allow_backorders: bool = False
    store_id: str | None = None


class ScenarioCreateRequest(BaseModel):
    name: str = Field(min_length=2, max_length=180)
    description: str | None = None
    budget_limit: Decimal = Field(default=Decimal("5000000"), ge=0, max_digits=14, decimal_places=2)
    demand_growth_pct: float = Field(default=0.0, ge=-80.0, le=300.0)
    lead_time_delta_days: int = Field(default=0, ge=-5, le=30)
    supplier_reliability: float = Field(default=0.95, ge=0.1, le=1.0)
    cost_change_pct: float = Field(default=0.0, ge=-50.0, le=200.0)
    price_change_pct: float = Field(default=0.0, ge=-50.0, le=200.0)
    warehouse_capacity_units: int = Field(default=8500, ge=100)
    service_level_target: float = Field(default=0.95, ge=0.5, le=0.999)
    promo_boost_pct: float = Field(default=0.0, ge=0.0, le=200.0)
    store_id: str | None = None


def execute_optimization_for_org(
    db: Session,
    organization_id: str,
    req: OptimizationRunRequest,
    user_id: str | None = None,
    persist: bool = True,
) -> dict[str, Any]:
    org = db.get(Organization, organization_id)
    cap = req.warehouse_capacity_units or (org.warehouse_capacity_units if org else 10000)
    holding_rate = float(org.holding_cost_rate_annual) if org else 0.20

    snap_stmt = (
        select(InventorySnapshot, Product, Store)
        .join(Product, InventorySnapshot.product_id == Product.id)
        .join(Store, InventorySnapshot.store_id == Store.id)
        .where(
            InventorySnapshot.organization_id == organization_id,
            Product.is_active == True,  # noqa: E712
        )
    )
    if req.store_id:
        snap_stmt = snap_stmt.where(InventorySnapshot.store_id == req.store_id)
    snap_rows = db.execute(snap_stmt).all()

    sups = {
        s.id: s
        for s in db.scalars(select(Supplier).where(Supplier.organization_id == organization_id)).all()
    }

    # Forecasts over horizon_days
    latest_origin = db.scalar(
        select(Forecast.origin_date)
        .where(Forecast.organization_id == organization_id)
        .order_by(Forecast.origin_date.desc())
        .limit(1)
    )
    fc_sums: dict[tuple[str, str], tuple[float, float, float]] = {}
    if latest_origin:
        fc_rows = db.scalars(
            select(Forecast).where(
                Forecast.organization_id == organization_id,
                Forecast.origin_date == latest_origin,
                Forecast.horizon_day <= req.horizon_days,
            )
        ).all()
        tmp: dict[tuple[str, str], list[Forecast]] = {}
        for f in fc_rows:
            tmp.setdefault((f.store_id, f.product_id), []).append(f)
        for k, flist in tmp.items():
            fc_sums[k] = (
                sum(f.p10 for f in flist),
                sum(f.p50 for f in flist),
                sum(f.p90 for f in flist),
            )

    # Fallback historical mean when forecasts haven't been generated yet
    cutoff = datetime.now(UTC).date() - timedelta(days=30)
    sales_rows = db.scalars(
        select(SalesDaily).where(
            SalesDaily.organization_id == organization_id,
            SalesDaily.sales_date >= cutoff,
        )
    ).all()
    hist_daily: dict[tuple[str, str], list[float]] = {}
    for sr in sales_rows:
        hist_daily.setdefault((sr.store_id, sr.product_id), []).append(float(sr.quantity))

    opt_inputs: list[OptimizationItemInput] = []
    for snap, prod, store in snap_rows:
        key = (store.id, prod.id)
        if key in fc_sums:
            p10_h, p50_h, p90_h = fc_sums[key]
        else:
            vals = hist_daily.get(key, [])
            mean_d = float(np.mean(vals)) if vals else 0.0
            std_d = float(np.std(vals, ddof=0)) if len(vals) > 1 else mean_d * 0.3
            p50_h = mean_d * req.horizon_days
            p10_h = max(0.0, p50_h - 1.28 * std_d * np.sqrt(req.horizon_days))
            p90_h = p50_h + 1.28 * std_d * np.sqrt(req.horizon_days)

        p10_h *= req.demand_multiplier
        p50_h *= req.demand_multiplier
        p90_h *= req.demand_multiplier

        sup = sups.get(prod.supplier_id) if prod.supplier_id else None
        lt = max(1, prod.lead_time_days + req.lead_time_delta_days)
        unit_cost = (prod.purchasing_cost * Decimal(str(req.cost_multiplier))).quantize(Decimal("0.01"))
        selling_price = (prod.selling_price * Decimal(str(req.price_multiplier))).quantize(Decimal("0.01"))

        opt_inputs.append(
            OptimizationItemInput(
                store_id=store.id,
                store_code=store.code,
                product_id=prod.id,
                sku=prod.sku,
                product_name=prod.name,
                supplier_id=prod.supplier_id,
                supplier_name=sup.name if sup else None,
                on_hand_qty=snap.on_hand_qty,
                reserved_qty=snap.reserved_qty,
                incoming_qty=snap.incoming_qty,
                unit_cost=unit_cost,
                selling_price=selling_price,
                lead_time_days=lt,
                min_order_qty=prod.min_order_qty,
                order_pack_size=prod.order_pack_size,
                expected_demand_p10=p10_h,
                expected_demand_p50=p50_h,
                expected_demand_p90=p90_h,
                is_perishable=prod.is_perishable,
                shelf_life_days=prod.shelf_life_days,
                unit_volume=float(prod.unit_volume_score),
                supplier_min_order_value=sup.min_order_value if sup else Decimal("0.00"),
            )
        )

    cfg = OptimizationRequestConfig(
        budget_limit=req.budget_limit,
        warehouse_capacity_units=cap,
        horizon_days=req.horizon_days,
        service_level_target=req.service_level_target,
        holding_cost_rate_annual=holding_rate,
        mode=req.mode,
    )
    try:
        solved = solve_purchasing_plan(opt_inputs, cfg)
        validation = solved.get("validation") or validate_solution(opt_inputs, cfg, solved["orders"])
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Correct the inventory, product, or supplier data before optimizing: {exc}",
        ) from exc
    recs = (
        build_recommendations(opt_inputs, cfg, solved["orders"], solved["total_allocated_cost"])
        if validation["passed"] and solved["status"] in ("optimal", "feasible") else []
    )

    if not validation["passed"] and solved["status"] in ("optimal", "feasible"):
        solved["status"] = "validation_failed"

    run_id = None
    if persist:
        run = OptimizationRun(
            organization_id=organization_id,
            store_id=req.store_id,
            mode=req.mode,
            status=solved["status"],
            budget_limit=req.budget_limit,
            total_allocated_cost=solved["total_allocated_cost"],
            warehouse_capacity_units=cap,
            horizon_days=req.horizon_days,
            service_level_target=req.service_level_target,
            objective_value=solved["objective_value"],
            solve_time_ms=solved["solve_time_ms"],
            validation_passed=validation["passed"],
            validation_report_json=validation,
            constraints_json={
                "budget_limit": float(req.budget_limit),
                "warehouse_capacity_units": cap,
                "demand_multiplier": req.demand_multiplier,
                "lead_time_delta_days": req.lead_time_delta_days,
            },
            explanation=solved["explanation"],
            created_by=user_id,
        )
        db.add(run)
        db.flush()
        run_id = run.id

        for r in recs:
            db.add(
                InventoryRecommendation(
                    organization_id=organization_id,
                    optimization_run_id=run.id,
                    store_id=r["store_id"],
                    product_id=r["product_id"],
                    supplier_id=r["supplier_id"],
                    action=r["action"],
                    recommended_qty=r["recommended_qty"],
                    expected_demand=r["expected_demand"],
                    current_stock=r["current_stock"],
                    incoming_stock=r["incoming_stock"],
                    estimated_cost=r["estimated_cost"],
                    expected_delivery_date=r["expected_delivery_date"],
                    priority_score=r["priority_score"],
                    constraints_json=r["constraints"],
                    risk_if_ignored=r["risk_if_ignored"],
                )
            )
        record_audit_log(
            db,
            organization_id=organization_id,
            user_id=user_id,
            action="optimization.run",
            entity_type="optimization_run",
            entity_id=run.id,
            details={"status": solved["status"], "budget": float(req.budget_limit)},
        )
        db.commit()

    return {
        "optimization_run_id": run_id,
        "status": solved["status"],
        "mode": req.mode,
        "budget_limit": float(req.budget_limit),
        "total_allocated_cost": float(solved["total_allocated_cost"]),
        "warehouse_capacity_units": cap,
        "total_post_order_volume": solved["total_post_order_volume"],
        "solve_time_ms": solved["solve_time_ms"],
        "validation": validation,
        "diagnostics": solved["diagnostics"],
        "explanation": solved["explanation"],
        "recommendations": [
            {
                **r,
                "estimated_cost": float(r["estimated_cost"]),
                "expected_delivery_date": str(r["expected_delivery_date"]),
            }
            for r in recs
        ],
    }


@router.post("/optimization/run")
def run_optimization(
    payload: OptimizationRunRequest,
    current_user: CurrentUser = Depends(
        require_roles(UserRole.ORG_ADMIN.value, UserRole.STORE_MANAGER.value, UserRole.INVENTORY_STAFF.value)
    ),
    db: Session = Depends(get_db),
):
    return execute_optimization_for_org(db, current_user.organization_id, payload, user_id=current_user.id)


@router.get("/recommendations")
def list_latest_recommendations(
    action: str | None = None,
    current_user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    latest_run = db.scalar(
        select(OptimizationRun)
        .where(OptimizationRun.organization_id == current_user.organization_id)
        .order_by(OptimizationRun.created_at.desc())
        .limit(1)
    )
    if not latest_run:
        return {"run": None, "recommendations": []}

    stmt = (
        select(InventoryRecommendation, Product.sku, Product.name, Product.purchasing_cost, Store.code, Supplier.name)
        .join(Product, InventoryRecommendation.product_id == Product.id)
        .join(Store, InventoryRecommendation.store_id == Store.id)
        .outerjoin(Supplier, InventoryRecommendation.supplier_id == Supplier.id)
        .where(
            InventoryRecommendation.organization_id == current_user.organization_id,
            InventoryRecommendation.optimization_run_id == latest_run.id,
        )
    )
    if action:
        stmt = stmt.where(InventoryRecommendation.action == action)
    rows = db.execute(stmt.order_by(InventoryRecommendation.priority_score.desc())).all()

    return {
        "run": {
            "id": latest_run.id,
            "mode": latest_run.mode,
            "status": latest_run.status,
            "budget_limit": float(latest_run.budget_limit),
            "total_allocated_cost": float(latest_run.total_allocated_cost),
            "validation_passed": latest_run.validation_passed,
            "validation_report": latest_run.validation_report_json,
            "solve_time_ms": latest_run.solve_time_ms,
            "explanation": latest_run.explanation,
            "created_at": latest_run.created_at.isoformat(),
        },
        "recommendations": [
            {
                "id": r.id,
                "store_id": r.store_id,
                "store_code": scode,
                "product_id": r.product_id,
                "sku": sku,
                "product_name": pname,
                "supplier_id": r.supplier_id,
                "supplier_name": sup_name,
                "action": r.action,
                "recommended_qty": r.recommended_qty,
                "expected_demand": r.expected_demand,
                "current_stock": r.current_stock,
                "incoming_stock": r.incoming_stock,
                "unit_cost": float(ucost),
                "estimated_cost": float(r.estimated_cost),
                "expected_delivery_date": str(r.expected_delivery_date),
                "priority_score": r.priority_score,
                "constraints": r.constraints_json,
                "risk_if_ignored": r.risk_if_ignored,
            }
            for r, sku, pname, ucost, scode, sup_name in rows
        ],
    }


def execute_simulation_for_org(
    db: Session,
    organization_id: str,
    req: SimulationRunRequest,
    user_id: str | None = None,
    persist: bool = True,
) -> dict[str, Any]:
    org = db.get(Organization, organization_id)
    cap = req.warehouse_capacity_units or (org.warehouse_capacity_units if org else 10000)

    snap_stmt = (
        select(InventorySnapshot, Product, Store)
        .join(Product, InventorySnapshot.product_id == Product.id)
        .join(Store, InventorySnapshot.store_id == Store.id)
        .where(
            InventorySnapshot.organization_id == organization_id,
            Product.is_active == True,  # noqa: E712
        )
    )
    if req.store_id:
        snap_stmt = snap_stmt.where(InventorySnapshot.store_id == req.store_id)
    snap_rows = db.execute(snap_stmt).all()
    if not snap_rows:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="No inventory snapshots found.")

    today = datetime.now(UTC).date()
    batches = db.scalars(
        select(InventoryBatch).where(
            InventoryBatch.organization_id == organization_id,
            InventoryBatch.quantity_remaining > 0,
        )
    ).all()
    batch_map: dict[tuple[str, str], list[SimBatch]] = {}
    for b in batches:
        d_left = (b.expiration_date - today).days if b.expiration_date else None
        batch_map.setdefault((b.store_id, b.product_id), []).append(
            SimBatch(remaining_qty=b.quantity_remaining, days_left=d_left)
        )

    sales_stmt = (
        select(SalesDaily)
        .where(SalesDaily.organization_id == organization_id, SalesDaily.sales_date <= today)
        .order_by(SalesDaily.sales_date.asc())
    )
    if req.store_id:
        sales_stmt = sales_stmt.where(SalesDaily.store_id == req.store_id)
    sales_rows = db.scalars(sales_stmt).all()
    replay_end = max((sr.sales_date for sr in sales_rows), default=today)
    replay_start = replay_end - timedelta(days=req.horizon_days - 1)
    sales_by_key: dict[tuple[str, str], dict[Any, float]] = {}
    for sr in sales_rows:
        sales_by_key.setdefault((sr.store_id, sr.product_id), {})[sr.sales_date] = float(sr.quantity)

    fc_by_key: dict[tuple[str, str], list[Forecast]] = {}
    # Freeze information available before replay, including actual creation time.
    # Forecasts generated later cannot be retroactively treated as predictions.
    for f in db.scalars(
        select(Forecast).where(
            Forecast.organization_id == organization_id,
            Forecast.origin_date < replay_start,
            Forecast.created_at < datetime.combine(replay_start, datetime.min.time(), tzinfo=UTC),
            Forecast.target_date >= replay_start,
            Forecast.target_date <= replay_end,
        ).order_by(Forecast.origin_date.desc(), Forecast.created_at.desc())
    ):
        fc_by_key.setdefault((f.store_id, f.product_id), []).append(f)

    sku_configs: list[SimSKUConfig] = []
    demand_matrix: dict[str, list[float]] = {}
    hist_stats: dict[str, dict[str, float]] = {}
    ml_fc: dict[str, list[float]] = {}
    ml_p90: dict[str, list[float]] = {}

    for snap, prod, store in snap_rows:
        key = (store.id, prod.id)
        sim_key = f"{store.code}:{prod.sku}"
        dated_sales = sales_by_key.get(key, {})
        trace = [dated_sales.get(replay_start + timedelta(days=i), 0.0)
                 for i in range(req.horizon_days)]
        prior_dates = [d for d in dated_sales if d < replay_start]
        prior = []
        if prior_dates:
            first = min(prior_dates)
            prior = [dated_sales.get(first + timedelta(days=i), 0.0)
                     for i in range((replay_start - first).days)]

        mean_d = float(np.mean(prior)) if prior else 0.0
        std_d = float(np.std(prior, ddof=0)) if len(prior) > 1 else mean_d * 0.3
        seasonal_mean = float(np.mean(prior[-7:])) if len(prior) >= 7 else mean_d

        demand_matrix[sim_key] = trace
        hist_stats[sim_key] = {"mean_daily": mean_d, "std_daily": std_d, "seasonal_mean": seasonal_mean}

        fcs_by_date = {}
        for f in fc_by_key.get(key, []):
            fcs_by_date.setdefault(f.target_date, f)
        ml_fc[sim_key] = [fcs_by_date[d].p50 if d in fcs_by_date else mean_d
                          for d in (replay_start + timedelta(days=i) for i in range(req.horizon_days))]
        ml_p90[sim_key] = [fcs_by_date[d].p90 if d in fcs_by_date else mean_d + 1.28 * std_d
                           for d in (replay_start + timedelta(days=i) for i in range(req.horizon_days))]

        initial_batches = batch_map.get(key, [])
        if initial_batches and sum(b.remaining_qty for b in initial_batches) != snap.on_hand_qty:
            raise HTTPException(status_code=400, detail=f"Reconcile batch and snapshot inventory for {sim_key} before simulation.")

        sku_configs.append(
            SimSKUConfig(
                sku=sim_key,
                product_id=prod.id,
                store_id=store.id,
                initial_on_hand=snap.on_hand_qty,
                unit_cost=prod.purchasing_cost,
                selling_price=prod.selling_price,
                lead_time_days=prod.lead_time_days,
                min_order_qty=prod.min_order_qty,
                order_pack_size=prod.order_pack_size,
                reorder_threshold=prod.reorder_threshold,
                is_perishable=prod.is_perishable,
                shelf_life_days=prod.shelf_life_days,
                initial_batches=initial_batches,
            )
        )

    sim_cfg = SimulationConfig(
        horizon_days=req.horizon_days,
        random_seed=req.random_seed,
        holding_cost_rate_annual=float(org.holding_cost_rate_annual) if org else 0.20,
        budget_per_cycle=req.budget_per_cycle,
        warehouse_capacity_units=cap,
        allow_backorders=req.allow_backorders,
        lead_time_jitter_prob=req.lead_time_jitter_prob,
        demand_multiplier=req.demand_multiplier,
    )
    results = compare_all_policies(
        sku_configs=sku_configs,
        demand_matrix=demand_matrix,
        historical_stats=hist_stats,
        sim_config=sim_cfg,
        ml_forecasts_daily=ml_fc,
        ml_p90_daily=ml_p90,
    )
    results["scenario_assumptions"] = {
        "initial_inventory": "current_snapshot",
        "historical_backtest": False,
        "replay_start": replay_start.isoformat(),
        "replay_end": replay_end.isoformat(),
        "forecast_information_cutoff": replay_start.isoformat(),
        "missing_sales_days": "assumed_zero_recorded_sales",
        "missing_forecasts": "pre_replay_historical_mean_and_mean_plus_1.28_std",
        "missing_prior_history": "zero_demand_baseline",
        "limitations": "Controlled scenario using current stock and batch ages with past recorded sales; not historical inventory reconstruction or uncensored demand. Missing forecasts use historical baselines, so ML policy names do not establish ML benefit. Existing incoming/reserved snapshot quantities are not modeled as scheduled deliveries/backlog.",
    }

    sim_id = None
    if persist:
        sr = SimulationRun(
            organization_id=organization_id,
            store_id=req.store_id,
            name=req.name,
            horizon_days=req.horizon_days,
            random_seed=req.random_seed,
            config_json={
                "budget_per_cycle": float(req.budget_per_cycle),
                "warehouse_capacity_units": cap,
                "demand_multiplier": req.demand_multiplier,
                "lead_time_jitter_prob": req.lead_time_jitter_prob,
            },
            results_json=results,
            is_synthetic_experiment=True,
            created_by=user_id,
        )
        db.add(sr)
        db.commit()
        sim_id = sr.id

    return {"simulation_id": sim_id, **results}


@router.post("/simulations/run")
def run_simulation(
    payload: SimulationRunRequest,
    current_user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return execute_simulation_for_org(db, current_user.organization_id, payload, user_id=current_user.id)


@router.get("/simulations")
def list_simulations(
    current_user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    rows = db.scalars(
        select(SimulationRun)
        .where(SimulationRun.organization_id == current_user.organization_id)
        .order_by(SimulationRun.created_at.desc())
        .limit(20)
    ).all()
    return [
        {
            "id": r.id,
            "name": r.name,
            "horizon_days": r.horizon_days,
            "random_seed": r.random_seed,
            "config": r.config_json,
            "results": r.results_json,
            "created_at": r.created_at.isoformat(),
        }
        for r in rows
    ]


@router.post("/scenarios", status_code=status.HTTP_201_CREATED)
def create_and_run_scenario(
    payload: ScenarioCreateRequest,
    current_user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    effective_demand_mult = (1.0 + payload.demand_growth_pct / 100.0) * (1.0 + payload.promo_boost_pct / 100.0)
    opt_res = execute_optimization_for_org(
        db,
        current_user.organization_id,
        OptimizationRunRequest(
            budget_limit=payload.budget_limit,
            warehouse_capacity_units=payload.warehouse_capacity_units,
            horizon_days=14,
            service_level_target=payload.service_level_target,
            mode="stochastic",
            store_id=payload.store_id,
            demand_multiplier=max(0.2, min(5.0, effective_demand_mult)),
            lead_time_delta_days=payload.lead_time_delta_days,
            cost_multiplier=max(0.2, min(5.0, 1.0 + payload.cost_change_pct / 100.0)),
            price_multiplier=max(0.2, min(5.0, 1.0 + payload.price_change_pct / 100.0)),
        ),
        user_id=current_user.id,
        persist=False,
    )
    reorder_items = [r for r in opt_res["recommendations"] if r["action"] == "reorder"]
    outcome = {
        "optimization_status": opt_res["status"],
        "validation_passed": opt_res["validation"]["passed"],
        "total_allocated_cost": opt_res["total_allocated_cost"],
        "total_units_ordered": sum(r["recommended_qty"] for r in reorder_items),
        "skus_to_reorder": len(reorder_items),
        "total_expected_demand": round(sum(r["expected_demand"] for r in opt_res["recommendations"]), 1),
        "supplier_reliability_assumption": payload.supplier_reliability,
        "explanation": opt_res["explanation"],
    }

    sc = Scenario(
        organization_id=current_user.organization_id,
        name=payload.name,
        description=payload.description,
        parameters_json=payload.model_dump(mode="json"),
        outcome_json=outcome,
        created_by=current_user.id,
    )
    db.add(sc)
    db.commit()
    db.refresh(sc)
    return {
        "id": sc.id,
        "name": sc.name,
        "description": sc.description,
        "parameters": sc.parameters_json,
        "outcome": sc.outcome_json,
        "created_at": sc.created_at.isoformat(),
    }


@router.get("/scenarios")
def list_scenarios(
    current_user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    rows = db.scalars(
        select(Scenario)
        .where(Scenario.organization_id == current_user.organization_id)
        .order_by(Scenario.created_at.desc())
        .limit(30)
    ).all()
    return [
        {
            "id": s.id,
            "name": s.name,
            "description": s.description,
            "parameters": s.parameters_json,
            "outcome": s.outcome_json,
            "created_at": s.created_at.isoformat(),
        }
        for s in rows
    ]
