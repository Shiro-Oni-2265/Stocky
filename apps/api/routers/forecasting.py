from datetime import timedelta
from typing import Any

import numpy as np
import pandas as pd
from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from apps.api.deps import CurrentUser, get_current_user, require_roles
from packages.domain.audit import record_audit_log
from packages.domain.db import get_db
from packages.domain.models import (
    CalendarEvent,
    Forecast,
    ModelVersion,
    Product,
    ProductCategory,
    Promotion,
    SalesDaily,
    Store,
)
from packages.domain.security import UserRole
from packages.forecasting.backtest import run_rolling_origin_experiment
from packages.forecasting.features import build_inference_frame
from packages.forecasting.lgbm_model import LightGBMQuantileForecaster
from packages.forecasting.monitoring import evaluate_drift_and_degradation
from packages.forecasting.registry import register_and_log_model
from workers.runner import submit_job

router = APIRouter(tags=["forecasting_and_models"])


class TrainModelRequest(BaseModel):
    horizon_days: int = Field(default=28, ge=7, le=28)
    random_seed: int = Field(default=42, ge=0, le=999999)
    run_async: bool = False
    tune_hyperparameters: bool = False
    n_tuning_trials: int = Field(default=8, ge=3, le=25)


class GenerateForecastsRequest(BaseModel):
    horizon_days: int = Field(default=28, ge=7, le=28)
    store_id: str | None = None
    product_id: str | None = None


def _load_forecasting_inputs(db: Session, organization_id: str):
    sales_rows = db.scalars(
        select(SalesDaily).where(SalesDaily.organization_id == organization_id)
    ).all()
    if not sales_rows:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="No historical sales available.")

    sales_df = pd.DataFrame(
        [
            {
                "store_id": s.store_id,
                "product_id": s.product_id,
                "sales_date": s.sales_date,
                "quantity": float(s.quantity),
                "unit_price": float(s.unit_price),
                "on_promotion": bool(s.on_promotion),
                "was_stockout": bool(s.was_stockout),
            }
            for s in sales_rows
        ]
    )

    cats = {
        c.id: (idx, c.name)
        for idx, c in enumerate(
            db.scalars(select(ProductCategory).where(ProductCategory.organization_id == organization_id)).all()
        )
    }
    stores = {
        s.id: (idx, s.code)
        for idx, s in enumerate(
            db.scalars(select(Store).where(Store.organization_id == organization_id)).all()
        )
    }
    prods = db.scalars(
        select(Product).where(Product.organization_id == organization_id, Product.is_active == True)  # noqa: E712
    ).all()

    meta: dict[str, dict[str, Any]] = {}
    for p in prods:
        c_idx, c_name = cats.get(p.category_id, (0, "General"))
        meta[p.id] = {
            "sku": p.sku,
            "name": p.name,
            "category_code_idx": c_idx,
            "category_name": c_name,
            "selling_price": float(p.selling_price),
            "is_perishable": p.is_perishable,
        }
    for sid, (s_idx, s_code) in stores.items():
        meta[sid] = {"store_code_idx": s_idx, "store_code": s_code}

    holidays = {
        e.event_date
        for e in db.scalars(
            select(CalendarEvent).where(
                CalendarEvent.organization_id == organization_id, CalendarEvent.is_holiday == True  # noqa: E712
            )
        ).all()
    }
    promos = [
        (pr.start_date, pr.end_date, pr.product_id, pr.store_id)
        for pr in db.scalars(select(Promotion).where(Promotion.organization_id == organization_id)).all()
    ]
    return sales_df, meta, holidays, promos, stores, prods


def train_and_generate_for_org(
    db: Session,
    organization_id: str,
    horizon_days: int = 28,
    random_seed: int = 42,
    store_id: str | None = None,
    product_id: str | None = None,
    tune_hyperparameters: bool = False,
    n_tuning_trials: int = 8,
) -> dict[str, Any]:
    sales_df, meta, holidays, promos, stores, prods = _load_forecasting_inputs(db, organization_id)
    if store_id and store_id not in stores:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Store not found.")
    if product_id and product_id not in {p.id for p in prods}:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Product not found.")
    exp = run_rolling_origin_experiment(
        sales_df=sales_df,
        products_meta=meta,
        holiday_dates=holidays,
        promo_windows=promos,
        horizon_days=horizon_days,
        random_seed=random_seed,
        run_ablation=True,
        run_secondary_model=True,
        tune_hyperparameters=tune_hyperparameters,
        n_tuning_trials=n_tuning_trials,
    )
    mv = register_and_log_model(
        db=db,
        organization_id=organization_id,
        experiment_result=exp,
        random_seed=random_seed,
        auto_promote_if_valid=True,
    )
    fc_count = _generate_and_store_forecasts(
        db=db,
        organization_id=organization_id,
        model_version=mv,
        horizon_days=horizon_days,
        store_id=store_id,
        product_id=product_id,
    ) if mv.is_active else 0
    return {
        "model_version_id": mv.id,
        "version": mv.version,
        "status": mv.status,
        "is_active": mv.is_active,
        "metrics": mv.metrics_json,
        "baseline_comparison": mv.baseline_comparison_json,
        "forecasts_generated": fc_count,
    }


def _generate_and_store_forecasts(
    db: Session,
    organization_id: str,
    model_version: ModelVersion,
    horizon_days: int = 28,
    store_id: str | None = None,
    product_id: str | None = None,
) -> int:
    sales_df, meta, holidays, promos, stores, prods = _load_forecasting_inputs(db, organization_id)
    if store_id and store_id not in stores:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Store not found.")
    if product_id and product_id not in {p.id for p in prods}:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Product not found.")
    forecaster = LightGBMQuantileForecaster.load(model_version.artifact_path)

    target_stores = [store_id] if store_id else list(stores.keys())
    target_prods = [product_id] if product_id else [p.id for p in prods]
    pairs = [(sid, pid) for sid in target_stores for pid in target_prods]
    origin_date = pd.to_datetime(sales_df["sales_date"]).dt.date.max()

    inf_df = build_inference_frame(
        sales_df=sales_df,
        sku_store_pairs=pairs,
        products_meta=meta,
        holiday_dates=holidays,
        promo_windows=promos,
        origin_date=origin_date,
        horizon_days=horizon_days,
    )
    preds = forecaster.predict(inf_df, apply_fallbacks=True)

    # Clear existing forecasts for same origin_date & scope
    del_stmt = delete(Forecast).where(
        Forecast.organization_id == organization_id,
        Forecast.origin_date == origin_date,
    )
    if store_id:
        del_stmt = del_stmt.where(Forecast.store_id == store_id)
    if product_id:
        del_stmt = del_stmt.where(Forecast.product_id == product_id)
    db.execute(del_stmt)

    rows_to_add = [
        Forecast(
            organization_id=organization_id,
            model_version_id=model_version.id,
            store_id=row.store_id,
            product_id=row.product_id,
            origin_date=origin_date,
            target_date=row.target_date,
            horizon_day=int(row.horizon_day),
            p10=float(row.p10),
            p50=float(row.p50),
            p90=float(row.p90),
            is_fallback=bool(row.is_fallback),
            fallback_reason=row.fallback_reason if isinstance(row.fallback_reason, str) else None,
        )
        for row in preds.itertuples()
    ]
    db.bulk_save_objects(rows_to_add)
    db.commit()
    return len(rows_to_add)


@router.post("/models/train")
def train_forecasting_model(
    payload: TrainModelRequest,
    current_user: CurrentUser = Depends(
        require_roles(UserRole.ORG_ADMIN.value, UserRole.STORE_MANAGER.value)
    ),
    db: Session = Depends(get_db),
):
    if payload.run_async:
        job = submit_job(
            db,
            organization_id=current_user.organization_id,
            job_type="train_forecast_model",
            payload=payload.model_dump(),
            user_id=current_user.id,
            fn=lambda s, _job: train_and_generate_for_org(
                s,
                current_user.organization_id,
                payload.horizon_days,
                payload.random_seed,
                tune_hyperparameters=payload.tune_hyperparameters,
                n_tuning_trials=payload.n_tuning_trials,
            ),
        )
        return {"mode": "async", "job_id": job.id, "status": job.status}

    res = train_and_generate_for_org(
        db,
        current_user.organization_id,
        payload.horizon_days,
        payload.random_seed,
        tune_hyperparameters=payload.tune_hyperparameters,
        n_tuning_trials=payload.n_tuning_trials,
    )
    record_audit_log(
        db,
        organization_id=current_user.organization_id,
        user_id=current_user.id,
        action="model.train",
        entity_type="model_version",
        entity_id=res["model_version_id"],
    )
    db.commit()
    return res


@router.post("/forecasts/generate")
def generate_forecasts(
    payload: GenerateForecastsRequest,
    current_user: CurrentUser = Depends(
        require_roles(UserRole.ORG_ADMIN.value, UserRole.STORE_MANAGER.value, UserRole.INVENTORY_STAFF.value)
    ),
    db: Session = Depends(get_db),
):
    if payload.store_id and db.scalar(select(Store.id).where(
        Store.id == payload.store_id, Store.organization_id == current_user.organization_id,
    )) is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Store not found.")
    if payload.product_id and db.scalar(select(Product.id).where(
        Product.id == payload.product_id, Product.organization_id == current_user.organization_id,
        Product.is_active == True,  # noqa: E712
    )) is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Product not found.")
    mv = db.scalar(
        select(ModelVersion)
        .where(
            ModelVersion.organization_id == current_user.organization_id,
            ModelVersion.is_active == True,  # noqa: E712
        )
        .order_by(ModelVersion.created_at.desc())
    )
    if not mv:
        res = train_and_generate_for_org(
            db, current_user.organization_id, payload.horizon_days,
            store_id=payload.store_id, product_id=payload.product_id,
        )
        return res

    count = _generate_and_store_forecasts(
        db,
        organization_id=current_user.organization_id,
        model_version=mv,
        horizon_days=payload.horizon_days,
        store_id=payload.store_id,
        product_id=payload.product_id,
    )
    return {"model_version_id": mv.id, "version": mv.version, "forecasts_generated": count}


@router.get("/forecasts")
def get_forecasts(
    horizon_days: int = Query(default=14, ge=1, le=28),
    store_id: str | None = None,
    product_id: str | None = None,
    category_id: str | None = None,
    current_user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    latest_origin = db.scalar(
        select(Forecast.origin_date)
        .where(Forecast.organization_id == current_user.organization_id)
        .order_by(Forecast.origin_date.desc())
        .limit(1)
    )
    if not latest_origin:
        return {"origin_date": None, "series": [], "sku_summaries": [], "historical": []}

    stmt = (
        select(Forecast, Product.sku, Product.name, Product.category_id, Store.code)
        .join(Product, Forecast.product_id == Product.id)
        .join(Store, Forecast.store_id == Store.id)
        .where(
            Forecast.organization_id == current_user.organization_id,
            Forecast.origin_date == latest_origin,
            Forecast.horizon_day <= horizon_days,
        )
    )
    if store_id:
        stmt = stmt.where(Forecast.store_id == store_id)
    if product_id:
        stmt = stmt.where(Forecast.product_id == product_id)
    if category_id:
        stmt = stmt.where(Product.category_id == category_id)

    rows = db.execute(stmt.order_by(Forecast.target_date.asc())).all()

    by_date: dict[str, dict[str, float]] = {}
    by_sku: dict[tuple[str, str], dict[str, Any]] = {}
    for fc, sku, pname, _cid, scode in rows:
        dk = str(fc.target_date)
        d_entry = by_date.setdefault(dk, {"date": dk, "p10": 0.0, "p50": 0.0, "p90": 0.0})
        d_entry["p10"] = round(d_entry["p10"] + fc.p10, 2)
        d_entry["p50"] = round(d_entry["p50"] + fc.p50, 2)
        d_entry["p90"] = round(d_entry["p90"] + fc.p90, 2)

        s_key = (scode, sku)
        s_entry = by_sku.setdefault(
            s_key,
            {
                "store_code": scode,
                "store_id": fc.store_id,
                "product_id": fc.product_id,
                "sku": sku,
                "product_name": pname,
                "total_p10": 0.0,
                "total_p50": 0.0,
                "total_p90": 0.0,
                "is_fallback": fc.is_fallback,
                "fallback_reason": fc.fallback_reason,
            },
        )
        s_entry["total_p10"] = round(s_entry["total_p10"] + fc.p10, 2)
        s_entry["total_p50"] = round(s_entry["total_p50"] + fc.p50, 2)
        s_entry["total_p90"] = round(s_entry["total_p90"] + fc.p90, 2)

    # Historical context (last 30 days up to origin_date)
    hist_start = latest_origin - timedelta(days=30)
    hist_stmt = (
        select(SalesDaily.sales_date, func.sum(SalesDaily.quantity))
        .join(Product, SalesDaily.product_id == Product.id)
        .where(
            SalesDaily.organization_id == current_user.organization_id,
            SalesDaily.sales_date >= hist_start,
            SalesDaily.sales_date <= latest_origin,
        )
    )
    if store_id:
        hist_stmt = hist_stmt.where(SalesDaily.store_id == store_id)
    if product_id:
        hist_stmt = hist_stmt.where(SalesDaily.product_id == product_id)
    if category_id:
        hist_stmt = hist_stmt.where(Product.category_id == category_id)
    hist_rows = db.execute(hist_stmt.group_by(SalesDaily.sales_date).order_by(SalesDaily.sales_date.asc())).all()

    return {
        "origin_date": str(latest_origin),
        "horizon_days": horizon_days,
        "historical": [{"date": str(d), "actual": float(q)} for d, q in hist_rows],
        "series": [by_date[k] for k in sorted(by_date)],
        "sku_summaries": sorted(by_sku.values(), key=lambda x: x["total_p50"], reverse=True),
    }


@router.get("/models")
def list_models(
    current_user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    rows = db.scalars(
        select(ModelVersion)
        .where(ModelVersion.organization_id == current_user.organization_id)
        .order_by(ModelVersion.created_at.desc())
    ).all()
    return [
        {
            "id": m.id,
            "model_name": m.model_name,
            "version": m.version,
            "algorithm": m.algorithm,
            "status": m.status,
            "is_active": m.is_active,
            "dataset_version": m.dataset_version,
            "random_seed": m.random_seed,
            "training_duration_sec": m.training_duration_sec,
            "mlflow_run_id": m.mlflow_run_id,
            "metrics": m.metrics_json,
            "baseline_comparison": m.baseline_comparison_json,
            "feature_importance": m.feature_importance_json,
            "created_at": m.created_at.isoformat(),
        }
        for m in rows
    ]


@router.get("/experiments")
def list_experiments(
    current_user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return list_models(current_user=current_user, db=db)


@router.post("/models/{model_id}/promote")
def promote_or_rollback_model(
    model_id: str,
    current_user: CurrentUser = Depends(
        require_roles(UserRole.ORG_ADMIN.value, UserRole.STORE_MANAGER.value)
    ),
    db: Session = Depends(get_db),
):
    target = db.get(ModelVersion, model_id)
    if not target or target.organization_id != current_user.organization_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Model version not found.")
    if target.status == "rejected_validation":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Cannot promote a model that failed the baseline validation gate.",
        )
    others = db.scalars(
        select(ModelVersion).where(
            ModelVersion.organization_id == current_user.organization_id,
            ModelVersion.is_active == True,  # noqa: E712
        )
    ).all()
    for o in others:
        o.is_active = False
        if o.status == "active":
            o.status = "validated"
    target.is_active = True
    target.status = "active"
    record_audit_log(
        db,
        organization_id=current_user.organization_id,
        user_id=current_user.id,
        action="model.promote",
        entity_type="model_version",
        entity_id=target.id,
    )
    db.commit()
    return {"id": target.id, "version": target.version, "is_active": True}


@router.get("/models/drift")
def get_model_drift(
    current_user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    sales_rows = db.scalars(
        select(SalesDaily)
        .where(SalesDaily.organization_id == current_user.organization_id)
        .order_by(SalesDaily.sales_date.asc())
    ).all()
    if len(sales_rows) < 60:
        return {"status": "insufficient_data", "summary": "Need at least 60 sales observations for drift monitoring."}

    mid = len(sales_rows) // 2
    ref_d = np.array([float(s.quantity) for s in sales_rows[:mid]])
    rec_d = np.array([float(s.quantity) for s in sales_rows[mid:]])

    fcs = db.scalars(
        select(Forecast).where(Forecast.organization_id == current_user.organization_id)
    ).all()
    ref_p = np.array([f.p50 for f in fcs[: len(fcs) // 2]]) if len(fcs) >= 10 else ref_d
    rec_p = np.array([f.p50 for f in fcs[len(fcs) // 2 :]]) if len(fcs) >= 10 else rec_d

    active_mv = db.scalar(
        select(ModelVersion).where(
            ModelVersion.organization_id == current_user.organization_id,
            ModelVersion.is_active == True,  # noqa: E712
        )
    )
    baseline_mae = float(active_mv.metrics_json.get("mae")) if active_mv and active_mv.metrics_json.get("mae") is not None else None

    # Delayed ground-truth evaluation where target_date matches observed SalesDaily
    delayed_mae = None
    if fcs:
        actual_map = {(s.store_id, s.product_id, s.sales_date): float(s.quantity) for s in sales_rows}
        errs = [
            abs(actual_map[(f.store_id, f.product_id, f.target_date)] - f.p50)
            for f in fcs
            if (f.store_id, f.product_id, f.target_date) in actual_map
        ]
        if errs:
            delayed_mae = round(float(np.mean(errs)), 4)

    return evaluate_drift_and_degradation(
        reference_demand=ref_d,
        recent_demand=rec_d,
        reference_preds=ref_p,
        recent_preds=rec_p,
        baseline_mae=baseline_mae,
        delayed_actuals_mae=delayed_mae,
    )
