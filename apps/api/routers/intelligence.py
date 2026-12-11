from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from apps.api.deps import CurrentUser, get_current_user, require_roles
from packages.anomaly_detection.benchmark import run_synthetic_anomaly_benchmark
from packages.anomaly_detection.service import run_anomaly_detection_for_org
from packages.domain.audit import record_audit_log
from packages.domain.db import get_db, utc_now
from packages.domain.models import Anomaly, Product, Store
from packages.domain.security import UserRole
from packages.inventory.analytics import compute_inventory_intelligence

router = APIRouter(tags=["intelligence_and_anomalies"])


class AnomalyStatusUpdate(BaseModel):
    status: Literal["open", "acknowledged", "investigating", "resolved", "dismissed"]
    resolution_notes: str | None = None


@router.get("/inventory/intelligence")
def get_inventory_intelligence(
    store_id: str | None = None,
    lookback_days: int = Query(default=30, ge=7, le=180),
    current_user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return compute_inventory_intelligence(db, current_user.organization_id, store_id=store_id, lookback_days=lookback_days)


@router.get("/anomalies")
def list_anomalies(
    severity: str | None = None,
    status_filter: str | None = Query(default=None, alias="status"),
    store_id: str | None = None,
    current_user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    stmt = select(Anomaly).where(Anomaly.organization_id == current_user.organization_id)
    if severity:
        stmt = stmt.where(Anomaly.severity == severity)
    if status_filter:
        stmt = stmt.where(Anomaly.status == status_filter)
    if store_id:
        stmt = stmt.where(Anomaly.store_id == store_id)
    rows = db.scalars(stmt.order_by(Anomaly.detected_at.desc()).limit(200)).all()

    prods = {
        p.id: (p.sku, p.name)
        for p in db.scalars(select(Product).where(Product.organization_id == current_user.organization_id))
    }
    stores = {
        s.id: s.code
        for s in db.scalars(select(Store).where(Store.organization_id == current_user.organization_id))
    }

    return [
        {
            "id": a.id,
            "store_id": a.store_id,
            "store_code": stores.get(a.store_id) if a.store_id else None,
            "product_id": a.product_id,
            "sku": prods.get(a.product_id, ("", ""))[0] if a.product_id else None,
            "product_name": prods.get(a.product_id, ("", ""))[1] if a.product_id else None,
            "anomaly_type": a.anomaly_type,
            "detector_name": a.detector_name,
            "severity": a.severity,
            "anomaly_score": a.anomaly_score,
            "observed_value": a.observed_value,
            "expected_value": a.expected_value,
            "expected_low": a.expected_low,
            "expected_high": a.expected_high,
            "detected_for_date": str(a.detected_for_date),
            "detected_at": a.detected_at.isoformat(),
            "status": a.status,
            "evidence": a.evidence_json,
            "recommended_action": a.recommended_action,
            "resolution_notes": a.resolution_notes,
        }
        for a in rows
    ]


@router.post("/anomalies/detect")
def trigger_anomaly_detection(
    detector: Literal["robust_mad_zscore", "rule_based_iqr", "isolation_forest", "all"] = "robust_mad_zscore",
    current_user: CurrentUser = Depends(
        require_roles(UserRole.ORG_ADMIN.value, UserRole.STORE_MANAGER.value, UserRole.INVENTORY_STAFF.value)
    ),
    db: Session = Depends(get_db),
):
    created = run_anomaly_detection_for_org(db, current_user.organization_id, detector=detector)
    record_audit_log(
        db,
        organization_id=current_user.organization_id,
        user_id=current_user.id,
        action="anomaly.detect",
        entity_type="anomaly",
        details={"detector": detector, "new_count": len(created)},
    )
    db.commit()
    return {"detector": detector, "new_anomalies_detected": len(created)}


@router.get("/anomalies/benchmark")
def benchmark_anomaly_detectors(
    seed: int = Query(default=42, ge=0, le=99999),
    _current_user: CurrentUser = Depends(get_current_user),
):
    return run_synthetic_anomaly_benchmark(seed=seed)


@router.patch("/anomalies/{anomaly_id}")
def update_anomaly_status(
    anomaly_id: str,
    payload: AnomalyStatusUpdate,
    current_user: CurrentUser = Depends(
        require_roles(UserRole.ORG_ADMIN.value, UserRole.STORE_MANAGER.value, UserRole.INVENTORY_STAFF.value)
    ),
    db: Session = Depends(get_db),
):
    a = db.get(Anomaly, anomaly_id)
    if not a or a.organization_id != current_user.organization_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Anomaly not found.")
    a.status = payload.status
    if payload.resolution_notes is not None:
        a.resolution_notes = payload.resolution_notes
    if payload.status in ("resolved", "dismissed"):
        a.resolved_by = current_user.id
        a.resolved_at = utc_now()
    record_audit_log(
        db,
        organization_id=current_user.organization_id,
        user_id=current_user.id,
        action=f"anomaly.{payload.status}",
        entity_type="anomaly",
        entity_id=a.id,
    )
    db.commit()
    return {"id": a.id, "status": a.status, "resolution_notes": a.resolution_notes}
