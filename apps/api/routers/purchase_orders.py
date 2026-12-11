from datetime import date
from decimal import Decimal
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from apps.api.deps import CurrentUser, get_current_user, require_roles
from packages.domain.db import get_db
from packages.domain.models import (
    InventoryRecommendation,
    Product,
    PurchaseOrder,
    PurchaseOrderItem,
    Store,
    Supplier,
)
from packages.domain.security import UserRole
from packages.inventory.purchasing import (
    _recompute_po_total,
    create_draft_purchase_order,
    receive_purchase_order,
    transition_po_status,
)

router = APIRouter(prefix="/purchase-orders", tags=["purchase_orders"])


class POItemInput(BaseModel):
    product_id: str
    ordered_qty: int = Field(ge=1)
    unit_cost: Decimal | None = Field(default=None, ge=0)


class POCreateRequest(BaseModel):
    store_id: str
    supplier_id: str | None = None
    notes: str | None = None
    items: list[POItemInput]


class POFromOptimizationRequest(BaseModel):
    optimization_run_id: str


class POUpdateDraftRequest(BaseModel):
    notes: str | None = None
    items: list[POItemInput]


class POStatusRequest(BaseModel):
    status: Literal["pending_approval", "approved", "rejected", "ordered", "cancelled"]
    notes: str | None = None


class POReceiveLine(BaseModel):
    product_id: str
    received_qty: int = Field(ge=0)
    batch_code: str | None = None
    expiration_date: date | None = None


class POReceiveRequest(BaseModel):
    idempotency_key: str = Field(min_length=4, max_length=128)
    notes: str | None = None
    lines: list[POReceiveLine]


def _serialize_po(db: Session, po: PurchaseOrder, organization_id: str) -> dict:
    prods = {
        p.id: (p.sku, p.name)
        for p in db.scalars(select(Product).where(Product.organization_id == organization_id))
    }
    store = db.get(Store, po.store_id)
    sup = db.get(Supplier, po.supplier_id) if po.supplier_id else None
    return {
        "id": po.id,
        "po_number": po.po_number,
        "status": po.status,
        "store_id": po.store_id,
        "store_code": store.code if store else None,
        "supplier_id": po.supplier_id,
        "supplier_name": sup.name if sup else None,
        "total_amount": float(po.total_amount),
        "currency": po.currency,
        "expected_delivery_date": str(po.expected_delivery_date) if po.expected_delivery_date else None,
        "notes": po.notes,
        "created_at": po.created_at.isoformat(),
        "approved_at": po.approved_at.isoformat() if po.approved_at else None,
        "ordered_at": po.ordered_at.isoformat() if po.ordered_at else None,
        "items": [
            {
                "id": it.id,
                "product_id": it.product_id,
                "sku": prods.get(it.product_id, ("", ""))[0],
                "product_name": prods.get(it.product_id, ("", ""))[1],
                "ordered_qty": it.ordered_qty,
                "received_qty": it.received_qty,
                "unit_cost": float(it.unit_cost),
                "line_total": float(it.line_total),
            }
            for it in po.items
        ],
    }


@router.get("")
def list_purchase_orders(
    status_filter: str | None = Query(default=None, alias="status"),
    store_id: str | None = None,
    current_user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    stmt = select(PurchaseOrder).where(PurchaseOrder.organization_id == current_user.organization_id)
    if status_filter:
        stmt = stmt.where(PurchaseOrder.status == status_filter)
    if store_id:
        stmt = stmt.where(PurchaseOrder.store_id == store_id)
    rows = db.scalars(stmt.order_by(PurchaseOrder.created_at.desc()).limit(100)).all()
    return [_serialize_po(db, po, current_user.organization_id) for po in rows]


@router.post("", status_code=status.HTTP_201_CREATED)
def create_po(
    payload: POCreateRequest,
    current_user: CurrentUser = Depends(
        require_roles(UserRole.ORG_ADMIN.value, UserRole.STORE_MANAGER.value, UserRole.INVENTORY_STAFF.value)
    ),
    db: Session = Depends(get_db),
):
    po = create_draft_purchase_order(
        db=db,
        organization_id=current_user.organization_id,
        store_id=payload.store_id,
        supplier_id=payload.supplier_id,
        items_payload=[i.model_dump() for i in payload.items],
        user_id=current_user.id,
        notes=payload.notes,
    )
    return _serialize_po(db, po, current_user.organization_id)


@router.post("/from-optimization", status_code=status.HTTP_201_CREATED)
def create_pos_from_optimization(
    payload: POFromOptimizationRequest,
    current_user: CurrentUser = Depends(
        require_roles(UserRole.ORG_ADMIN.value, UserRole.STORE_MANAGER.value, UserRole.INVENTORY_STAFF.value)
    ),
    db: Session = Depends(get_db),
):
    recs = db.scalars(
        select(InventoryRecommendation).where(
            InventoryRecommendation.organization_id == current_user.organization_id,
            InventoryRecommendation.optimization_run_id == payload.optimization_run_id,
            InventoryRecommendation.action == "reorder",
            InventoryRecommendation.recommended_qty > 0,
        )
    ).all()
    if not recs:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No reorder recommendations found for this optimization run.",
        )

    grouped: dict[tuple[str, str | None], list[dict]] = {}
    for r in recs:
        grouped.setdefault((r.store_id, r.supplier_id), []).append(
            {"product_id": r.product_id, "ordered_qty": r.recommended_qty}
        )

    created = []
    for (store_id, sup_id), lines in grouped.items():
        po = create_draft_purchase_order(
            db=db,
            organization_id=current_user.organization_id,
            store_id=store_id,
            supplier_id=sup_id,
            items_payload=lines,
            user_id=current_user.id,
            notes=f"Generated from optimization run {payload.optimization_run_id[:8]}",
            source_optimization_run_id=payload.optimization_run_id,
        )
        created.append(_serialize_po(db, po, current_user.organization_id))
    return {"created_count": len(created), "purchase_orders": created}


@router.patch("/{po_id}")
def update_draft_po(
    po_id: str,
    payload: POUpdateDraftRequest,
    current_user: CurrentUser = Depends(
        require_roles(UserRole.ORG_ADMIN.value, UserRole.STORE_MANAGER.value, UserRole.INVENTORY_STAFF.value)
    ),
    db: Session = Depends(get_db),
):
    po = db.scalar(
        select(PurchaseOrder)
        .where(
            PurchaseOrder.id == po_id,
            PurchaseOrder.organization_id == current_user.organization_id,
        )
        .with_for_update()
    )
    if not po:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Purchase order not found.")
    if po.status != "draft":
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Only draft purchase orders can be edited.")

    po.items.clear()
    db.flush()
    for line in payload.items:
        prod = db.get(Product, line.product_id)
        if not prod or prod.organization_id != current_user.organization_id:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Product not found.")
        ucost = line.unit_cost if line.unit_cost is not None else prod.purchasing_cost
        po.items.append(
            PurchaseOrderItem(
                purchase_order_id=po.id,
                product_id=prod.id,
                ordered_qty=line.ordered_qty,
                received_qty=0,
                unit_cost=ucost,
                line_total=(Decimal(line.ordered_qty) * ucost).quantize(Decimal("0.01")),
            )
        )
    if payload.notes is not None:
        po.notes = payload.notes
    _recompute_po_total(po)
    db.commit()
    db.refresh(po)
    return _serialize_po(db, po, current_user.organization_id)


@router.post("/{po_id}/status")
def change_po_status(
    po_id: str,
    payload: POStatusRequest,
    current_user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if payload.status in ("approved", "rejected") and current_user.role not in (
        UserRole.ORG_ADMIN.value,
        UserRole.STORE_MANAGER.value,
    ):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only org_admin or store_manager can approve or reject purchase orders.",
        )
    if current_user.role == UserRole.ANALYST.value:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Analysts cannot modify purchase orders.")

    po = transition_po_status(
        db=db,
        organization_id=current_user.organization_id,
        po_id=po_id,
        target_status=payload.status,
        user_id=current_user.id,
        notes=payload.notes,
    )
    return _serialize_po(db, po, current_user.organization_id)


@router.post("/{po_id}/receive")
def receive_po_delivery(
    po_id: str,
    payload: POReceiveRequest,
    current_user: CurrentUser = Depends(
        require_roles(UserRole.ORG_ADMIN.value, UserRole.STORE_MANAGER.value, UserRole.INVENTORY_STAFF.value)
    ),
    db: Session = Depends(get_db),
):
    po, replayed = receive_purchase_order(
        db=db,
        organization_id=current_user.organization_id,
        po_id=po_id,
        idempotency_key=payload.idempotency_key,
        lines=[line.model_dump() for line in payload.lines],
        user_id=current_user.id,
        notes=payload.notes,
    )
    return {"idempotent_replay": replayed, "purchase_order": _serialize_po(db, po, current_user.organization_id)}
