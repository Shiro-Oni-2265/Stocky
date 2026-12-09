from typing import Any

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from apps.api.deps import CurrentUser, get_current_user, require_roles
from packages.domain.audit import record_audit_log
from packages.domain.db import get_db, utc_now
from packages.domain.models import ERPConnection, ERPSyncLog, PurchaseOrder
from packages.domain.security import UserRole
from packages.erp_integration.mock_odoo import MockOdooAdapter
from packages.erp_integration.odoo_adapter import OdooXMLRPCAdapter

router = APIRouter(prefix="/erp", tags=["erp_integration"])


class ERPConfigUpdate(BaseModel):
    base_url: str = ""
    database_name: str = ""
    username: str = ""
    api_key: str = ""
    use_mock: bool = True
    is_active: bool = True


class ERPSyncRequest(BaseModel):
    entity_type: str = Field(default="products", pattern="^(products|suppliers|inventory|sales|purchase_order)$")
    dry_run: bool = True
    po_id: str | None = None


def _get_adapter(conn: ERPConnection | None, api_key: str = ""):
    if not conn or conn.use_mock or not conn.base_url:
        return MockOdooAdapter(), True
    return OdooXMLRPCAdapter(conn.base_url, conn.database_name, conn.username, api_key), False


@router.get("/connection")
def get_erp_connection(
    current_user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    conn = db.scalar(
        select(ERPConnection).where(ERPConnection.organization_id == current_user.organization_id)
    )
    logs = db.scalars(
        select(ERPSyncLog)
        .where(ERPSyncLog.organization_id == current_user.organization_id)
        .order_by(ERPSyncLog.created_at.desc())
        .limit(20)
    ).all()
    return {
        "connection": {
            "erp_type": conn.erp_type if conn else "odoo",
            "base_url": conn.base_url if conn else "",
            "database_name": conn.database_name if conn else "",
            "username": conn.username if conn else "",
            "use_mock": conn.use_mock if conn else True,
            "is_active": conn.is_active if conn else False,
            "last_test_status": conn.last_test_status if conn else None,
        },
        "sync_logs": [
            {
                "id": log.id,
                "entity_type": log.entity_type,
                "sync_direction": log.sync_direction,
                "dry_run": log.dry_run,
                "status": log.status,
                "records_processed": log.records_processed,
                "details": log.details_json,
                "error_message": log.error_message,
                "created_at": log.created_at.isoformat(),
            }
            for log in logs
        ],
    }


@router.post("/connection/test")
def test_erp_connection(
    payload: ERPConfigUpdate,
    current_user: CurrentUser = Depends(require_roles(UserRole.ORG_ADMIN.value, UserRole.STORE_MANAGER.value)),
    db: Session = Depends(get_db),
):
    conn = db.scalar(
        select(ERPConnection).where(ERPConnection.organization_id == current_user.organization_id)
    )
    if not conn:
        conn = ERPConnection(organization_id=current_user.organization_id)
        db.add(conn)
    conn.base_url = payload.base_url
    conn.database_name = payload.database_name
    conn.username = payload.username
    conn.use_mock = payload.use_mock
    conn.is_active = payload.is_active

    adapter, _is_mock = _get_adapter(conn, api_key=payload.api_key)
    try:
        res = adapter.test_connection()
        conn.last_tested_at = utc_now()
        conn.last_test_status = "ok_mock" if res.get("is_mock") else "ok_live"
        db.commit()
        return res
    except Exception as exc:
        conn.last_tested_at = utc_now()
        conn.last_test_status = "failed"
        db.commit()
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc


@router.post("/sync")
def run_erp_sync(
    payload: ERPSyncRequest,
    current_user: CurrentUser = Depends(require_roles(UserRole.ORG_ADMIN.value, UserRole.STORE_MANAGER.value)),
    db: Session = Depends(get_db),
):
    conn = db.scalar(
        select(ERPConnection).where(ERPConnection.organization_id == current_user.organization_id)
    )
    adapter, is_mock = _get_adapter(conn)
    details: dict[str, Any] = {"is_mock": is_mock}
    count = 0
    direction = "pull"

    if payload.entity_type == "products":
        rows = adapter.fetch_products()
        count = len(rows)
        details["sample"] = rows[:3]
    elif payload.entity_type == "suppliers":
        rows = adapter.fetch_suppliers()
        count = len(rows)
        details["sample"] = rows[:3]
    elif payload.entity_type == "inventory":
        rows = adapter.fetch_inventory()
        count = len(rows)
        details["sample"] = rows[:3]
    elif payload.entity_type == "sales":
        rows = adapter.fetch_sales()
        count = len(rows)
        details["sample"] = rows[:3]
    elif payload.entity_type == "purchase_order":
        direction = "push"
        po = db.get(PurchaseOrder, payload.po_id) if payload.po_id else None
        if not po or po.organization_id != current_user.organization_id:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Purchase order not found.")
        res = adapter.export_purchase_order_draft(
            {"po_number": po.po_number, "total_amount": float(po.total_amount), "items": [{"ordered_qty": i.ordered_qty, "unit_cost": float(i.unit_cost)} for i in po.items]},
            dry_run=payload.dry_run,
        )
        count = 1
        details["export_result"] = res

    log = ERPSyncLog(
        organization_id=current_user.organization_id,
        sync_direction=direction,
        entity_type=payload.entity_type,
        dry_run=payload.dry_run,
        status="completed",
        records_processed=count,
        details_json=details,
    )
    db.add(log)
    record_audit_log(
        db,
        organization_id=current_user.organization_id,
        user_id=current_user.id,
        action="erp.sync",
        entity_type="erp_sync_log",
        details={"entity_type": payload.entity_type, "dry_run": payload.dry_run, "is_mock": is_mock},
    )
    db.commit()
    return {"status": "completed", "is_mock": is_mock, "dry_run": payload.dry_run, "records_processed": count, "details": details}
