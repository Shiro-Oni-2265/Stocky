import uuid
from datetime import UTC, date, datetime
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from apps.api.deps import CurrentUser, get_current_user, require_roles
from packages.domain.audit import record_audit_log
from packages.domain.db import get_db
from packages.domain.models import (
    InventoryBatch,
    InventoryMovement,
    InventorySnapshot,
    Product,
    SalesDaily,
    Store,
)
from packages.domain.security import UserRole

router = APIRouter(tags=["inventory_and_sales"])


class InventoryAdjustmentRequest(BaseModel):
    store_id: str
    product_id: str
    quantity_delta: int
    movement_type: str = Field(default="manual_adjustment", max_length=32)
    notes: str | None = None
    batch_code: str | None = Field(default=None, max_length=80)
    expiration_date: date | None = None
    unit_cost: Decimal | None = Field(default=None, ge=0)

    @field_validator("quantity_delta")
    @classmethod
    def _non_zero_delta(cls, v: int) -> int:
        if v == 0:
            raise ValueError("quantity_delta must be non-zero")
        return v


@router.get("/inventory")
def list_inventory_snapshots(
    store_id: str | None = None,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=200),
    current_user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    stmt = (
        select(InventorySnapshot, Product, Store)
        .join(Product, InventorySnapshot.product_id == Product.id)
        .join(Store, InventorySnapshot.store_id == Store.id)
        .where(InventorySnapshot.organization_id == current_user.organization_id)
    )
    if store_id:
        stmt = stmt.where(InventorySnapshot.store_id == store_id)
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = db.execute(
        stmt.order_by(Store.code, Product.sku).offset((page - 1) * page_size).limit(page_size)
    ).all()

    batches = db.scalars(
        select(InventoryBatch)
        .where(
            InventoryBatch.organization_id == current_user.organization_id,
            InventoryBatch.quantity_remaining > 0,
        )
        .order_by(InventoryBatch.expiration_date.asc())
    ).all()
    batches_by_key: dict[tuple[str, str], list[dict]] = {}
    for b in batches:
        batches_by_key.setdefault((b.store_id, b.product_id), []).append(
            {
                "batch_code": b.batch_code,
                "quantity_remaining": b.quantity_remaining,
                "expiration_date": str(b.expiration_date) if b.expiration_date else None,
            }
        )

    return {
        "total": total,
        "page": page,
        "page_size": page_size,
        "items": [
            {
                "id": snap.id,
                "store_id": store.id,
                "store_code": store.code,
                "store_name": store.name,
                "product_id": prod.id,
                "sku": prod.sku,
                "product_name": prod.name,
                "on_hand_qty": snap.on_hand_qty,
                "reserved_qty": snap.reserved_qty,
                "incoming_qty": snap.incoming_qty,
                "inventory_position": snap.on_hand_qty + snap.incoming_qty - snap.reserved_qty,
                "purchasing_cost": float(prod.purchasing_cost),
                "selling_price": float(prod.selling_price),
                "is_perishable": prod.is_perishable,
                "is_synthetic": snap.is_synthetic,
                "batches": batches_by_key.get((store.id, prod.id), []),
            }
            for snap, prod, store in rows
        ],
    }


@router.get("/inventory/movements")
def list_inventory_movements(
    product_id: str | None = None,
    store_id: str | None = None,
    limit: int = Query(default=50, ge=1, le=200),
    current_user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    stmt = (
        select(InventoryMovement, Product.sku, Store.code)
        .join(Product, InventoryMovement.product_id == Product.id)
        .join(Store, InventoryMovement.store_id == Store.id)
        .where(InventoryMovement.organization_id == current_user.organization_id)
    )
    if product_id:
        stmt = stmt.where(InventoryMovement.product_id == product_id)
    if store_id:
        stmt = stmt.where(InventoryMovement.store_id == store_id)
    rows = db.execute(stmt.order_by(InventoryMovement.created_at.desc()).limit(limit)).all()
    return [
        {
            "id": m.id,
            "store_code": sc,
            "sku": sku,
            "movement_type": m.movement_type,
            "quantity_delta": m.quantity_delta,
            "reference_type": m.reference_type,
            "reference_id": m.reference_id,
            "notes": m.notes,
            "created_at": m.created_at.isoformat(),
        }
        for m, sku, sc in rows
    ]


@router.post("/inventory/movements", status_code=status.HTTP_201_CREATED)
def adjust_inventory(
    payload: InventoryAdjustmentRequest,
    current_user: CurrentUser = Depends(
        require_roles(UserRole.ORG_ADMIN.value, UserRole.STORE_MANAGER.value, UserRole.INVENTORY_STAFF.value)
    ),
    db: Session = Depends(get_db),
):
    store = db.get(Store, payload.store_id)
    prod = db.get(Product, payload.product_id)
    if (
        not store
        or store.organization_id != current_user.organization_id
        or not prod
        or prod.organization_id != current_user.organization_id
    ):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Store or product not found.")

    snap = db.scalar(
        select(InventorySnapshot)
        .where(
            InventorySnapshot.organization_id == current_user.organization_id,
            InventorySnapshot.store_id == payload.store_id,
            InventorySnapshot.product_id == payload.product_id,
        )
        .with_for_update()
    )
    if not snap:
        snap = InventorySnapshot(
            organization_id=current_user.organization_id,
            store_id=payload.store_id,
            product_id=payload.product_id,
            on_hand_qty=0,
            reserved_qty=0,
            incoming_qty=0,
        )
        db.add(snap)
        db.flush()

    new_qty = snap.on_hand_qty + payload.quantity_delta
    if new_qty < 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Adjustment would result in negative on-hand inventory.",
        )
    snap.on_hand_qty = new_qty

    batch_recorded: str | None = None
    today_utc = datetime.now(UTC).date()
    if payload.quantity_delta > 0 and (payload.batch_code or payload.expiration_date is not None):
        bcode = (payload.batch_code or "").strip() or f"BATCH-{today_utc.strftime('%Y%m%d')}-{uuid.uuid4().hex[:6].upper()}"
        existing_batch = db.scalar(
            select(InventoryBatch).where(
                InventoryBatch.organization_id == current_user.organization_id,
                InventoryBatch.store_id == payload.store_id,
                InventoryBatch.product_id == payload.product_id,
                InventoryBatch.batch_code == bcode,
            )
        )
        if existing_batch:
            existing_batch.quantity_remaining += payload.quantity_delta
            if payload.expiration_date is not None:
                existing_batch.expiration_date = payload.expiration_date
        else:
            db.add(
                InventoryBatch(
                    organization_id=current_user.organization_id,
                    store_id=payload.store_id,
                    product_id=payload.product_id,
                    batch_code=bcode,
                    quantity_remaining=payload.quantity_delta,
                    unit_cost=payload.unit_cost if payload.unit_cost is not None else prod.purchasing_cost,
                    received_date=today_utc,
                    expiration_date=payload.expiration_date,
                    is_synthetic=False,
                )
            )
        batch_recorded = bcode
    elif payload.quantity_delta < 0:
        to_deplete = abs(payload.quantity_delta)
        active_batches = db.scalars(
            select(InventoryBatch)
            .where(
                InventoryBatch.organization_id == current_user.organization_id,
                InventoryBatch.store_id == payload.store_id,
                InventoryBatch.product_id == payload.product_id,
                InventoryBatch.quantity_remaining > 0,
            )
            .with_for_update()
        ).all()
        active_batches.sort(key=lambda b: (b.expiration_date is None, b.expiration_date or date.max, b.received_date))
        for b in active_batches:
            if to_deplete <= 0:
                break
            take = min(b.quantity_remaining, to_deplete)
            b.quantity_remaining -= take
            to_deplete -= take

    mov = InventoryMovement(
        organization_id=current_user.organization_id,
        store_id=payload.store_id,
        product_id=payload.product_id,
        movement_type=payload.movement_type,
        quantity_delta=payload.quantity_delta,
        reference_type="manual_adjustment",
        notes=payload.notes,
        created_by=current_user.id,
    )
    db.add(mov)
    record_audit_log(
        db,
        organization_id=current_user.organization_id,
        user_id=current_user.id,
        action="inventory.adjust",
        entity_type="inventory_snapshot",
        entity_id=snap.id,
        details={"delta": payload.quantity_delta, "new_on_hand": new_qty, "batch_code": batch_recorded},
    )
    db.commit()
    return {"id": mov.id, "on_hand_qty": snap.on_hand_qty, "batch_code": batch_recorded}


@router.get("/sales")
def list_sales(
    store_id: str | None = None,
    product_id: str | None = None,
    start_date: date | None = None,
    end_date: date | None = None,
    limit: int = Query(default=200, ge=1, le=2000),
    current_user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    stmt = (
        select(SalesDaily, Product.sku, Store.code)
        .join(Product, SalesDaily.product_id == Product.id)
        .join(Store, SalesDaily.store_id == Store.id)
        .where(SalesDaily.organization_id == current_user.organization_id)
    )
    if store_id:
        stmt = stmt.where(SalesDaily.store_id == store_id)
    if product_id:
        stmt = stmt.where(SalesDaily.product_id == product_id)
    if start_date:
        stmt = stmt.where(SalesDaily.sales_date >= start_date)
    if end_date:
        stmt = stmt.where(SalesDaily.sales_date <= end_date)
    rows = db.execute(stmt.order_by(SalesDaily.sales_date.desc()).limit(limit)).all()
    return [
        {
            "sales_date": str(s.sales_date),
            "store_code": sc,
            "sku": sku,
            "quantity": float(s.quantity),
            "unit_price": float(s.unit_price),
            "revenue": float(s.revenue),
            "on_promotion": s.on_promotion,
            "was_stockout": s.was_stockout,
            "is_synthetic": s.is_synthetic,
        }
        for s, sku, sc in rows
    ]
