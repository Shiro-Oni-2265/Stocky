from datetime import date, timedelta
from decimal import Decimal
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from packages.domain.audit import record_audit_log
from packages.domain.db import utc_now
from packages.domain.models import (
    InventoryBatch,
    InventoryMovement,
    InventorySnapshot,
    Organization,
    Product,
    PurchaseOrder,
    PurchaseOrderItem,
    PurchaseOrderReceipt,
    Store,
    Supplier,
)


def _recompute_po_total(po: PurchaseOrder) -> Decimal:
    total = Decimal("0.00")
    for item in po.items:
        item.line_total = (Decimal(item.ordered_qty) * item.unit_cost).quantize(Decimal("0.01"))
        total += item.line_total
    po.total_amount = total.quantize(Decimal("0.01"))
    return po.total_amount


def _next_po_number(db: Session, organization_id: str) -> str:
    prefix = f"PO-{date.today().strftime('%Y%m')}-"
    existing_nums = db.scalars(
        select(PurchaseOrder.po_number).where(
            PurchaseOrder.organization_id == organization_id,
            PurchaseOrder.po_number.like(f"{prefix}%"),
        )
    ).all()
    max_seq = 0
    for num in existing_nums:
        suffix = num[len(prefix):]
        if suffix.isdigit():
            max_seq = max(max_seq, int(suffix))
    return f"{prefix}{max_seq + 1:04d}"


def create_draft_purchase_order(
    db: Session,
    organization_id: str,
    store_id: str,
    supplier_id: str | None,
    items_payload: list[dict[str, Any]],
    user_id: str,
    notes: str | None = None,
    source_optimization_run_id: str | None = None,
    commit: bool = True,
) -> PurchaseOrder:
    # Serialize PO number sequence allocation per organization on PostgreSQL.
    db.scalar(
        select(Organization).where(Organization.id == organization_id).with_for_update()
    )
    store = db.get(Store, store_id)
    if not store or store.organization_id != organization_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Store not found.")
    if supplier_id:
        supplier = db.scalar(
            select(Supplier).where(
                Supplier.id == supplier_id,
                Supplier.organization_id == organization_id,
            )
        )
        if supplier is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Supplier not found.")
    if not items_payload:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Purchase order must contain at least one item.")

    po_number = _next_po_number(db, organization_id)

    max_lt = 2
    po = PurchaseOrder(
        organization_id=organization_id,
        store_id=store_id,
        supplier_id=supplier_id,
        po_number=po_number,
        status="draft",
        total_amount=Decimal("0.00"),
        notes=notes,
        source_optimization_run_id=source_optimization_run_id,
        created_by=user_id,
    )
    db.add(po)
    db.flush()

    for line in items_payload:
        prod = db.get(Product, line["product_id"])
        if not prod or prod.organization_id != organization_id:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Product {line['product_id']} not found.")
        qty = int(line["ordered_qty"])
        if qty < 1:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=f"Quantity for {prod.sku} must be >= 1.")
        unit_cost = Decimal(str(line.get("unit_cost") if line.get("unit_cost") is not None else prod.purchasing_cost))
        max_lt = max(max_lt, prod.lead_time_days)
        po.items.append(
            PurchaseOrderItem(
                purchase_order_id=po.id,
                product_id=prod.id,
                ordered_qty=qty,
                received_qty=0,
                unit_cost=unit_cost,
                line_total=(Decimal(qty) * unit_cost).quantize(Decimal("0.01")),
            )
        )

    po.expected_delivery_date = date.today() + timedelta(days=max_lt)
    _recompute_po_total(po)
    record_audit_log(
        db,
        organization_id=organization_id,
        user_id=user_id,
        action="po.create_draft",
        entity_type="purchase_order",
        entity_id=po.id,
        details={"po_number": po.po_number, "total_amount": str(po.total_amount)},
    )
    if commit:
        db.commit()
        db.refresh(po)
    else:
        db.flush()
    return po


def transition_po_status(
    db: Session,
    organization_id: str,
    po_id: str,
    target_status: str,
    user_id: str,
    notes: str | None = None,
) -> PurchaseOrder:
    po = db.scalar(
        select(PurchaseOrder)
        .where(PurchaseOrder.id == po_id, PurchaseOrder.organization_id == organization_id)
        .with_for_update()
    )
    if not po:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Purchase order not found.")

    allowed_transitions = {
        "draft": {"pending_approval", "approved", "cancelled"},
        "pending_approval": {"approved", "rejected", "cancelled"},
        "approved": {"ordered", "cancelled"},
        "ordered": {"cancelled"},
    }
    if target_status not in allowed_transitions.get(po.status, set()):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Cannot transition PO from '{po.status}' to '{target_status}'.",
        )

    old_status = po.status
    po.status = target_status
    if notes:
        po.notes = notes

    locked_items = sorted(po.items, key=lambda it: it.product_id)
    if target_status == "approved":
        po.approved_by = user_id
        po.approved_at = utc_now()
    elif target_status == "ordered":
        po.ordered_at = utc_now()
        for item in locked_items:
            snap = db.scalar(
                select(InventorySnapshot)
                .where(
                    InventorySnapshot.organization_id == organization_id,
                    InventorySnapshot.store_id == po.store_id,
                    InventorySnapshot.product_id == item.product_id,
                )
                .with_for_update()
            )
            if not snap:
                snap = InventorySnapshot(
                    organization_id=organization_id,
                    store_id=po.store_id,
                    product_id=item.product_id,
                    on_hand_qty=0,
                    reserved_qty=0,
                    incoming_qty=item.ordered_qty,
                )
                db.add(snap)
            else:
                snap.incoming_qty += item.ordered_qty
    elif target_status == "cancelled" and old_status == "ordered":
        for item in locked_items:
            snap = db.scalar(
                select(InventorySnapshot)
                .where(
                    InventorySnapshot.organization_id == organization_id,
                    InventorySnapshot.store_id == po.store_id,
                    InventorySnapshot.product_id == item.product_id,
                )
                .with_for_update()
            )
            if snap:
                remaining = max(0, item.ordered_qty - item.received_qty)
                snap.incoming_qty = max(0, snap.incoming_qty - remaining)

    record_audit_log(
        db,
        organization_id=organization_id,
        user_id=user_id,
        action=f"po.status_{target_status}",
        entity_type="purchase_order",
        entity_id=po.id,
        details={"from": old_status, "to": target_status},
    )
    db.commit()
    db.refresh(po)
    return po


def receive_purchase_order(
    db: Session,
    organization_id: str,
    po_id: str,
    idempotency_key: str,
    lines: list[dict[str, Any]],
    user_id: str,
    notes: str | None = None,
) -> tuple[PurchaseOrder, bool]:
    """Transaction-safe PO receiving with row-level locks, duplicate idempotency protection, and FEFO batch creation.

    Returns `(po, was_duplicate_idempotent_replay)`.
    """
    po = db.scalar(
        select(PurchaseOrder)
        .where(PurchaseOrder.id == po_id, PurchaseOrder.organization_id == organization_id)
        .with_for_update()
    )
    if not po:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Purchase order not found.")

    existing_receipt = db.scalar(
        select(PurchaseOrderReceipt).where(
            PurchaseOrderReceipt.purchase_order_id == po.id,
            PurchaseOrderReceipt.idempotency_key == idempotency_key,
        )
    )
    if existing_receipt:
        return po, True

    if po.status not in ("approved", "ordered", "partially_received"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Cannot receive PO in status '{po.status}'. Must be approved, ordered, or partially_received.",
        )

    po_items = db.scalars(
        select(PurchaseOrderItem)
        .where(PurchaseOrderItem.purchase_order_id == po.id)
        .order_by(PurchaseOrderItem.product_id.asc())
        .with_for_update()
    ).all()
    items_by_pid = {it.product_id: it for it in po_items}
    was_ordered_before = po.ordered_at is not None

    received_summary: list[dict[str, Any]] = []
    for line in sorted(lines, key=lambda ln: ln["product_id"]):
        pid = line["product_id"]
        qty_rec = int(line["received_qty"])
        if qty_rec <= 0:
            continue
        item = items_by_pid.get(pid)
        if not item:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Product {pid} not on PO.")
        remaining_open = item.ordered_qty - item.received_qty
        if qty_rec > remaining_open:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Cannot receive {qty_rec} units; only {remaining_open} remaining on PO line.",
            )

        item.received_qty += qty_rec
        snap = db.scalar(
            select(InventorySnapshot)
            .where(
                InventorySnapshot.organization_id == organization_id,
                InventorySnapshot.store_id == po.store_id,
                InventorySnapshot.product_id == pid,
            )
            .with_for_update()
        )
        if not snap:
            snap = InventorySnapshot(
                organization_id=organization_id,
                store_id=po.store_id,
                product_id=pid,
                on_hand_qty=qty_rec,
                reserved_qty=0,
                incoming_qty=0,
            )
            db.add(snap)
        else:
            snap.on_hand_qty += qty_rec
            if was_ordered_before:
                snap.incoming_qty = max(0, snap.incoming_qty - qty_rec)

        prod = db.get(Product, pid)
        batch_code = line.get("batch_code") or f"RCV-{po.po_number}-{pid[:6]}"
        exp_date = line.get("expiration_date")
        if exp_date is None and prod and prod.is_perishable and prod.shelf_life_days:
            exp_date = date.today() + timedelta(days=prod.shelf_life_days)
        if prod and (prod.is_perishable or line.get("batch_code") or exp_date):
            db.add(
                InventoryBatch(
                    organization_id=organization_id,
                    store_id=po.store_id,
                    product_id=pid,
                    batch_code=f"{batch_code}-{idempotency_key[:6]}",
                    quantity_remaining=qty_rec,
                    unit_cost=item.unit_cost,
                    received_date=date.today(),
                    expiration_date=exp_date,
                    is_synthetic=False,
                )
            )

        db.add(
            InventoryMovement(
                organization_id=organization_id,
                store_id=po.store_id,
                product_id=pid,
                movement_type="po_receipt",
                quantity_delta=qty_rec,
                reference_type="purchase_order",
                reference_id=po.id,
                notes=notes or f"Received via {po.po_number}",
                created_by=user_id,
            )
        )
        received_summary.append({"product_id": pid, "received_qty": qty_rec})

    if not received_summary:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="No positive received quantities provided.")

    all_done = all(it.received_qty >= it.ordered_qty for it in po_items)
    po.status = "received" if all_done else "partially_received"

    db.add(
        PurchaseOrderReceipt(
            organization_id=organization_id,
            purchase_order_id=po.id,
            idempotency_key=idempotency_key,
            received_items_json=received_summary,
            received_by=user_id,
            notes=notes,
        )
    )
    record_audit_log(
        db,
        organization_id=organization_id,
        user_id=user_id,
        action="po.receive",
        entity_type="purchase_order",
        entity_id=po.id,
        details={"idempotency_key": idempotency_key, "items": received_summary, "status": po.status},
    )
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        existing_po = db.get(PurchaseOrder, po_id)
        if existing_po and db.scalar(
            select(PurchaseOrderReceipt).where(
                PurchaseOrderReceipt.purchase_order_id == po_id,
                PurchaseOrderReceipt.idempotency_key == idempotency_key,
            )
        ):
            return existing_po, True
        raise
    db.refresh(po)
    return po, False
