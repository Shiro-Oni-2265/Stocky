import csv
import hashlib
import io
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import Any

import openpyxl
from pydantic import BaseModel, Field, ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from packages.domain.audit import record_audit_log
from packages.domain.models import (
    ImportJob,
    InventoryBatch,
    InventoryMovement,
    InventorySnapshot,
    Product,
    ProductCategory,
    Promotion,
    PurchaseOrder,
    PurchaseOrderItem,
    SalesDaily,
    Store,
    Supplier,
)


def _parse_bool(val: Any, default: bool = False) -> bool:
    if val is None or val == "":
        return default
    if isinstance(val, bool):
        return val
    s = str(val).strip().lower()
    if s in ("true", "1", "yes", "y"):
        return True
    if s in ("false", "0", "no", "n"):
        return False
    raise ValueError(f"Invalid boolean value: {val}")


def _parse_decimal(val: Any, field_name: str) -> Decimal:
    try:
        d = Decimal(str(val).strip())
        if d < 0:
            raise ValueError(f"{field_name} cannot be negative")
        return d
    except (InvalidOperation, ValueError) as exc:
        raise ValueError(f"Invalid decimal for {field_name}: {val}") from exc


def _parse_date(val: Any, field_name: str) -> date:
    if isinstance(val, datetime):
        return val.date()
    if isinstance(val, date):
        return val
    s = str(val).strip()
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%Y/%m/%d"):
        try:
            return datetime.strptime(s, fmt).date()
        except ValueError:
            continue
    raise ValueError(f"Invalid date for {field_name}: {val} (expected YYYY-MM-DD)")


class ProductImportRow(BaseModel):
    sku: str = Field(min_length=1, max_length=80)
    name: str = Field(min_length=1, max_length=220)
    category_code: str = Field(default="GENERAL", max_length=64)
    supplier_code: str | None = Field(default=None, max_length=64)
    selling_price: Decimal
    purchasing_cost: Decimal
    lead_time_days: int = Field(default=3, ge=0, le=365)
    min_order_qty: int = Field(default=1, ge=1)
    order_pack_size: int = Field(default=1, ge=1)
    reorder_threshold: int = Field(default=10, ge=0)
    storage_requirement: str = Field(default="ambient", max_length=32)
    is_perishable: bool = False
    shelf_life_days: int | None = Field(default=None, ge=1)


class SalesImportRow(BaseModel):
    store_code: str = Field(min_length=1, max_length=64)
    sku: str = Field(min_length=1, max_length=80)
    sales_date: date
    quantity: Decimal = Field(ge=0)
    unit_price: Decimal = Field(ge=0)
    on_promotion: bool = False
    was_stockout: bool = False


class InventoryImportRow(BaseModel):
    store_code: str = Field(min_length=1, max_length=64)
    sku: str = Field(min_length=1, max_length=80)
    on_hand_qty: int = Field(ge=0)
    reserved_qty: int = Field(default=0, ge=0)
    incoming_qty: int = Field(default=0, ge=0)
    batch_code: str | None = None
    expiration_date: date | None = None


class SupplierImportRow(BaseModel):
    code: str = Field(min_length=1, max_length=64)
    name: str = Field(min_length=1, max_length=180)
    contact_email: str | None = None
    phone: str | None = None
    default_lead_time_days: int = Field(default=3, ge=0, le=365)
    reliability_score: Decimal = Field(default=Decimal("0.95"), ge=0, le=1)
    min_order_value: Decimal = Field(default=Decimal("0"), ge=0)


class PromotionImportRow(BaseModel):
    name: str = Field(min_length=1, max_length=160)
    store_code: str | None = None
    sku: str | None = None
    discount_pct: Decimal = Field(ge=0, le=100)
    start_date: date
    end_date: date


class POImportRow(BaseModel):
    po_number: str = Field(min_length=1, max_length=64)
    store_code: str = Field(min_length=1, max_length=64)
    supplier_code: str = Field(min_length=1, max_length=64)
    sku: str = Field(min_length=1, max_length=80)
    ordered_qty: int = Field(ge=1)
    unit_cost: Decimal = Field(ge=0)
    status: str = Field(default="ordered", max_length=32)


def parse_tabular_bytes(filename: str, content: bytes) -> list[dict[str, Any]]:
    lower = filename.lower()
    if lower.endswith(".csv"):
        text = content.decode("utf-8-sig")
        reader = csv.DictReader(io.StringIO(text))
        return [{(k or "").strip(): (v.strip() if isinstance(v, str) else v) for k, v in row.items()} for row in reader]
    if lower.endswith(".xlsx"):
        wb = openpyxl.load_workbook(io.BytesIO(content), read_only=True, data_only=True)
        ws = wb.active
        rows = list(ws.iter_rows(values_only=True))
        if not rows:
            return []
        headers = [str(h or "").strip() for h in rows[0]]
        result: list[dict[str, Any]] = []
        for r in rows[1:]:
            if all(v is None or str(v).strip() == "" for v in r):
                continue
            item = {}
            for idx, h in enumerate(headers):
                if h:
                    val = r[idx] if idx < len(r) else None
                    item[h] = val.strip() if isinstance(val, str) else val
            result.append(item)
        return result
    raise ValueError("Unsupported file format. Only .csv and .xlsx files are allowed.")


def ingest_dataset(
    db: Session,
    organization_id: str,
    dataset_type: str,
    filename: str,
    content: bytes,
    user_id: str | None = None,
) -> ImportJob:
    supported = {"products", "sales", "inventory", "suppliers", "promotions", "purchase_orders"}
    if dataset_type not in supported:
        raise ValueError(f"Unsupported dataset_type '{dataset_type}'. Allowed: {sorted(supported)}")

    file_hash = hashlib.sha256(content).hexdigest()
    existing = db.scalar(
        select(ImportJob).where(
            ImportJob.organization_id == organization_id,
            ImportJob.dataset_type == dataset_type,
            ImportJob.file_hash == file_hash,
        )
    )
    if existing:
        return existing

    raw_rows = parse_tabular_bytes(filename, content)
    errors: list[dict[str, Any]] = []
    inserted = 0
    updated = 0
    skipped = 0

    stores_by_code = {
        s.code: s
        for s in db.scalars(select(Store).where(Store.organization_id == organization_id)).all()
    }
    cats_by_code = {
        c.code: c
        for c in db.scalars(select(ProductCategory).where(ProductCategory.organization_id == organization_id)).all()
    }
    sups_by_code = {
        s.code: s
        for s in db.scalars(select(Supplier).where(Supplier.organization_id == organization_id)).all()
    }
    prods_by_sku = {
        p.sku: p
        for p in db.scalars(select(Product).where(Product.organization_id == organization_id)).all()
    }

    seen_keys: set[tuple[Any, ...]] = set()

    for idx, raw in enumerate(raw_rows, start=2):
        try:
            if dataset_type == "suppliers":
                row = SupplierImportRow(
                    code=str(raw.get("code", "")).strip(),
                    name=str(raw.get("name", "")).strip(),
                    contact_email=raw.get("contact_email") or None,
                    phone=raw.get("phone") or None,
                    default_lead_time_days=int(raw.get("default_lead_time_days") or 3),
                    reliability_score=_parse_decimal(raw.get("reliability_score") or "0.95", "reliability_score"),
                    min_order_value=_parse_decimal(raw.get("min_order_value") or "0", "min_order_value"),
                )
                if row.code in seen_keys:
                    skipped += 1
                    continue
                seen_keys.add((row.code,))
                sup = sups_by_code.get(row.code)
                if sup:
                    sup.name = row.name
                    sup.contact_email = row.contact_email
                    sup.phone = row.phone
                    sup.default_lead_time_days = row.default_lead_time_days
                    sup.reliability_score = row.reliability_score
                    sup.min_order_value = row.min_order_value
                    updated += 1
                else:
                    sup = Supplier(
                        organization_id=organization_id,
                        code=row.code,
                        name=row.name,
                        contact_email=row.contact_email,
                        phone=row.phone,
                        default_lead_time_days=row.default_lead_time_days,
                        reliability_score=row.reliability_score,
                        min_order_value=row.min_order_value,
                        is_synthetic=False,
                    )
                    db.add(sup)
                    db.flush()
                    sups_by_code[row.code] = sup
                    inserted += 1

            elif dataset_type == "products":
                shelf_raw = raw.get("shelf_life_days")
                row = ProductImportRow(
                    sku=str(raw.get("sku", "")).strip(),
                    name=str(raw.get("name", "")).strip(),
                    category_code=(str(raw.get("category_code") or "GENERAL")).strip(),
                    supplier_code=(str(raw.get("supplier_code")).strip() if raw.get("supplier_code") else None),
                    selling_price=_parse_decimal(raw.get("selling_price"), "selling_price"),
                    purchasing_cost=_parse_decimal(raw.get("purchasing_cost"), "purchasing_cost"),
                    lead_time_days=int(raw.get("lead_time_days") or 3),
                    min_order_qty=int(raw.get("min_order_qty") or 1),
                    order_pack_size=int(raw.get("order_pack_size") or 1),
                    reorder_threshold=int(raw.get("reorder_threshold") or 10),
                    storage_requirement=str(raw.get("storage_requirement") or "ambient").strip(),
                    is_perishable=_parse_bool(raw.get("is_perishable"), False),
                    shelf_life_days=int(shelf_raw) if shelf_raw not in (None, "") else None,
                )
                if (row.sku,) in seen_keys:
                    skipped += 1
                    continue
                seen_keys.add((row.sku,))

                cat = cats_by_code.get(row.category_code)
                if not cat:
                    cat = ProductCategory(
                        organization_id=organization_id,
                        code=row.category_code,
                        name=row.category_code.title(),
                    )
                    db.add(cat)
                    db.flush()
                    cats_by_code[row.category_code] = cat

                sup_id = sups_by_code[row.supplier_code].id if row.supplier_code in sups_by_code else None
                prod = prods_by_sku.get(row.sku)
                if prod:
                    prod.name = row.name
                    prod.category_id = cat.id
                    if sup_id:
                        prod.supplier_id = sup_id
                    prod.selling_price = row.selling_price
                    prod.purchasing_cost = row.purchasing_cost
                    prod.lead_time_days = row.lead_time_days
                    prod.min_order_qty = row.min_order_qty
                    prod.order_pack_size = row.order_pack_size
                    prod.reorder_threshold = row.reorder_threshold
                    prod.storage_requirement = row.storage_requirement
                    prod.is_perishable = row.is_perishable
                    prod.shelf_life_days = row.shelf_life_days
                    updated += 1
                else:
                    prod = Product(
                        organization_id=organization_id,
                        category_id=cat.id,
                        supplier_id=sup_id,
                        sku=row.sku,
                        name=row.name,
                        selling_price=row.selling_price,
                        purchasing_cost=row.purchasing_cost,
                        lead_time_days=row.lead_time_days,
                        min_order_qty=row.min_order_qty,
                        order_pack_size=row.order_pack_size,
                        reorder_threshold=row.reorder_threshold,
                        storage_requirement=row.storage_requirement,
                        is_perishable=row.is_perishable,
                        shelf_life_days=row.shelf_life_days,
                        is_synthetic=False,
                        data_source="csv_import",
                    )
                    db.add(prod)
                    db.flush()
                    prods_by_sku[row.sku] = prod
                    inserted += 1

            elif dataset_type == "sales":
                row = SalesImportRow(
                    store_code=str(raw.get("store_code", "")).strip(),
                    sku=str(raw.get("sku", "")).strip(),
                    sales_date=_parse_date(raw.get("sales_date"), "sales_date"),
                    quantity=_parse_decimal(raw.get("quantity"), "quantity"),
                    unit_price=_parse_decimal(raw.get("unit_price"), "unit_price"),
                    on_promotion=_parse_bool(raw.get("on_promotion"), False),
                    was_stockout=_parse_bool(raw.get("was_stockout"), False),
                )
                store = stores_by_code.get(row.store_code)
                prod = prods_by_sku.get(row.sku)
                if not store or not prod:
                    raise ValueError(f"Unknown store_code '{row.store_code}' or sku '{row.sku}'")

                key = (store.id, prod.id, row.sales_date)
                if key in seen_keys:
                    skipped += 1
                    continue
                seen_keys.add(key)

                revenue = (row.quantity * row.unit_price).quantize(Decimal("0.01"))
                existing_sale = db.scalar(
                    select(SalesDaily).where(
                        SalesDaily.organization_id == organization_id,
                        SalesDaily.store_id == store.id,
                        SalesDaily.product_id == prod.id,
                        SalesDaily.sales_date == row.sales_date,
                    )
                )
                if existing_sale:
                    existing_sale.quantity = row.quantity
                    existing_sale.unit_price = row.unit_price
                    existing_sale.revenue = revenue
                    existing_sale.on_promotion = row.on_promotion
                    existing_sale.was_stockout = row.was_stockout
                    updated += 1
                else:
                    db.add(
                        SalesDaily(
                            organization_id=organization_id,
                            store_id=store.id,
                            product_id=prod.id,
                            sales_date=row.sales_date,
                            quantity=row.quantity,
                            unit_price=row.unit_price,
                            revenue=revenue,
                            on_promotion=row.on_promotion,
                            was_stockout=row.was_stockout,
                            is_synthetic=False,
                            data_source="csv_import",
                        )
                    )
                    inserted += 1

            elif dataset_type == "inventory":
                exp_raw = raw.get("expiration_date")
                row = InventoryImportRow(
                    store_code=str(raw.get("store_code", "")).strip(),
                    sku=str(raw.get("sku", "")).strip(),
                    on_hand_qty=int(raw.get("on_hand_qty") or 0),
                    reserved_qty=int(raw.get("reserved_qty") or 0),
                    incoming_qty=int(raw.get("incoming_qty") or 0),
                    batch_code=(str(raw.get("batch_code")).strip() if raw.get("batch_code") else None),
                    expiration_date=_parse_date(exp_raw, "expiration_date") if exp_raw not in (None, "") else None,
                )
                store = stores_by_code.get(row.store_code)
                prod = prods_by_sku.get(row.sku)
                if not store or not prod:
                    raise ValueError(f"Unknown store_code '{row.store_code}' or sku '{row.sku}'")

                snap = db.scalar(
                    select(InventorySnapshot).where(
                        InventorySnapshot.organization_id == organization_id,
                        InventorySnapshot.store_id == store.id,
                        InventorySnapshot.product_id == prod.id,
                    )
                )
                if snap:
                    delta = row.on_hand_qty - snap.on_hand_qty
                    snap.on_hand_qty = row.on_hand_qty
                    snap.reserved_qty = row.reserved_qty
                    snap.incoming_qty = row.incoming_qty
                    updated += 1
                else:
                    delta = row.on_hand_qty
                    db.add(
                        InventorySnapshot(
                            organization_id=organization_id,
                            store_id=store.id,
                            product_id=prod.id,
                            on_hand_qty=row.on_hand_qty,
                            reserved_qty=row.reserved_qty,
                            incoming_qty=row.incoming_qty,
                            is_synthetic=False,
                        )
                    )
                    inserted += 1

                if delta != 0:
                    db.add(
                        InventoryMovement(
                            organization_id=organization_id,
                            store_id=store.id,
                            product_id=prod.id,
                            movement_type="import_adjustment",
                            quantity_delta=delta,
                            reference_type="import_job",
                            created_by=user_id,
                        )
                    )
                if row.batch_code:
                    batch = db.scalar(
                        select(InventoryBatch).where(
                            InventoryBatch.organization_id == organization_id,
                            InventoryBatch.store_id == store.id,
                            InventoryBatch.product_id == prod.id,
                            InventoryBatch.batch_code == row.batch_code,
                        )
                    )
                    if batch:
                        batch.quantity_remaining = row.on_hand_qty
                        batch.expiration_date = row.expiration_date
                    else:
                        db.add(
                            InventoryBatch(
                                organization_id=organization_id,
                                store_id=store.id,
                                product_id=prod.id,
                                batch_code=row.batch_code,
                                quantity_remaining=row.on_hand_qty,
                                unit_cost=prod.purchasing_cost,
                                received_date=date.today(),
                                expiration_date=row.expiration_date,
                                is_synthetic=False,
                            )
                        )

            elif dataset_type == "promotions":
                row = PromotionImportRow(
                    name=str(raw.get("name", "")).strip(),
                    store_code=(str(raw.get("store_code")).strip() if raw.get("store_code") else None),
                    sku=(str(raw.get("sku")).strip() if raw.get("sku") else None),
                    discount_pct=_parse_decimal(raw.get("discount_pct") or "10", "discount_pct"),
                    start_date=_parse_date(raw.get("start_date"), "start_date"),
                    end_date=_parse_date(raw.get("end_date"), "end_date"),
                )
                if row.end_date < row.start_date:
                    raise ValueError("end_date must be >= start_date")
                store_id = stores_by_code[row.store_code].id if row.store_code in stores_by_code else None
                prod_id = prods_by_sku[row.sku].id if row.sku in prods_by_sku else None
                db.add(
                    Promotion(
                        organization_id=organization_id,
                        store_id=store_id,
                        product_id=prod_id,
                        name=row.name,
                        discount_pct=row.discount_pct,
                        start_date=row.start_date,
                        end_date=row.end_date,
                        is_synthetic=False,
                    )
                )
                inserted += 1

            elif dataset_type == "purchase_orders":
                row = POImportRow(
                    po_number=str(raw.get("po_number", "")).strip(),
                    store_code=str(raw.get("store_code", "")).strip(),
                    supplier_code=str(raw.get("supplier_code", "")).strip(),
                    sku=str(raw.get("sku", "")).strip(),
                    ordered_qty=int(raw.get("ordered_qty") or 0),
                    unit_cost=_parse_decimal(raw.get("unit_cost"), "unit_cost"),
                    status=str(raw.get("status") or "ordered").strip(),
                )
                store = stores_by_code.get(row.store_code)
                sup = sups_by_code.get(row.supplier_code)
                prod = prods_by_sku.get(row.sku)
                if not store or not sup or not prod:
                    raise ValueError("Unknown store_code, supplier_code, or sku")

                po = db.scalar(
                    select(PurchaseOrder).where(
                        PurchaseOrder.organization_id == organization_id,
                        PurchaseOrder.po_number == row.po_number,
                    )
                )
                if not po:
                    po = PurchaseOrder(
                        organization_id=organization_id,
                        store_id=store.id,
                        supplier_id=sup.id,
                        po_number=row.po_number,
                        status=row.status,
                        total_amount=Decimal("0.00"),
                        created_by=user_id,
                    )
                    db.add(po)
                    db.flush()
                line_total = (Decimal(row.ordered_qty) * row.unit_cost).quantize(Decimal("0.01"))
                db.add(
                    PurchaseOrderItem(
                        purchase_order_id=po.id,
                        product_id=prod.id,
                        ordered_qty=row.ordered_qty,
                        unit_cost=row.unit_cost,
                        line_total=line_total,
                    )
                )
                po.total_amount = (po.total_amount + line_total).quantize(Decimal("0.01"))
                inserted += 1

        except (ValidationError, ValueError, TypeError) as exc:
            errors.append({"row": idx, "error": str(exc)})

    status_val = "completed" if not errors else ("partial" if (inserted + updated) > 0 else "failed")
    job = ImportJob(
        organization_id=organization_id,
        dataset_type=dataset_type,
        filename=filename,
        file_hash=file_hash,
        status=status_val,
        total_rows=len(raw_rows),
        inserted_rows=inserted,
        updated_rows=updated,
        skipped_rows=skipped,
        error_count=len(errors),
        errors_json=errors[:200],
        created_by=user_id,
    )
    db.add(job)
    record_audit_log(
        db,
        organization_id=organization_id,
        user_id=user_id,
        action="dataset.import",
        entity_type="import_job",
        details={
            "dataset_type": dataset_type,
            "filename": filename,
            "inserted": inserted,
            "updated": updated,
            "errors": len(errors),
        },
    )
    db.commit()
    db.refresh(job)
    return job
