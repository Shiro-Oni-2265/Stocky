from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy import asc, desc, func, or_, select
from sqlalchemy.orm import Session

from apps.api.deps import CurrentUser, get_current_user, require_roles
from apps.api.schemas.common import PaginatedResponse
from packages.domain.audit import record_audit_log
from packages.domain.db import get_db
from packages.domain.models import (
    Forecast,
    InventoryMovement,
    InventoryRecommendation,
    InventorySnapshot,
    Product,
    ProductCategory,
    SalesDaily,
    Store,
    Supplier,
)
from packages.domain.security import UserRole

router = APIRouter(prefix="/products", tags=["products"])


class ProductCreate(BaseModel):
    sku: str = Field(min_length=1, max_length=80)
    name: str = Field(min_length=1, max_length=220)
    description: str | None = None
    category_code: str = Field(default="GENERAL", max_length=64)
    supplier_id: str | None = None
    selling_price: Decimal = Field(gt=0)
    purchasing_cost: Decimal = Field(ge=0)
    lead_time_days: int = Field(default=3, ge=0, le=365)
    min_order_qty: int = Field(default=1, ge=1)
    order_pack_size: int = Field(default=1, ge=1)
    reorder_threshold: int = Field(default=10, ge=0)
    storage_requirement: str = Field(default="ambient", max_length=32)
    is_perishable: bool = False
    shelf_life_days: int | None = Field(default=None, ge=1)
    initial_stock_qty: int | None = Field(default=None, ge=0)
    store_id: str | None = None


class ProductUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=220)
    description: str | None = None
    category_code: str | None = Field(default=None, max_length=64)
    supplier_id: str | None = None
    selling_price: Decimal | None = Field(default=None, gt=0)
    purchasing_cost: Decimal | None = Field(default=None, ge=0)
    lead_time_days: int | None = Field(default=None, ge=0, le=365)
    min_order_qty: int | None = Field(default=None, ge=1)
    order_pack_size: int | None = Field(default=None, ge=1)
    reorder_threshold: int | None = Field(default=None, ge=0)
    storage_requirement: str | None = Field(default=None, max_length=32)
    is_perishable: bool | None = None
    shelf_life_days: int | None = Field(default=None, ge=1)
    is_active: bool | None = None


class ProductRead(BaseModel):
    id: str
    sku: str
    name: str
    description: str | None
    category_code: str | None = None
    category_name: str | None
    supplier_id: str | None
    supplier_name: str | None
    selling_price: Decimal
    purchasing_cost: Decimal
    lead_time_days: int
    min_order_qty: int
    order_pack_size: int
    reorder_threshold: int
    storage_requirement: str
    is_perishable: bool
    shelf_life_days: int | None
    total_on_hand: int
    total_reserved: int
    total_incoming: int
    is_active: bool
    is_synthetic: bool
    data_source: str


@router.get("", response_model=PaginatedResponse[ProductRead])
def list_products(
    search: str | None = None,
    category_id: str | None = None,
    supplier_id: str | None = None,
    store_id: str | None = None,
    is_perishable: bool | None = None,
    is_active: bool | None = None,
    sort_by: str = Query(default="sku"),
    sort_dir: str = Query(default="asc"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=200),
    current_user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    stmt = select(Product).where(Product.organization_id == current_user.organization_id)
    if search:
        like = f"%{search.strip()}%"
        stmt = stmt.where(or_(Product.sku.ilike(like), Product.name.ilike(like)))
    if category_id:
        stmt = stmt.where(Product.category_id == category_id)
    if supplier_id:
        stmt = stmt.where(Product.supplier_id == supplier_id)
    if is_perishable is not None:
        stmt = stmt.where(Product.is_perishable == is_perishable)
    if is_active is not None:
        stmt = stmt.where(Product.is_active == is_active)

    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0

    sort_col = getattr(Product, sort_by, Product.sku)
    order_fn = desc if sort_dir.lower() == "desc" else asc
    rows = db.scalars(stmt.order_by(order_fn(sort_col)).offset((page - 1) * page_size).limit(page_size)).all()

    cats = {
        c.id: (c.code, c.name)
        for c in db.scalars(select(ProductCategory).where(ProductCategory.organization_id == current_user.organization_id))
    }
    sups = {
        s.id: s.name
        for s in db.scalars(select(Supplier).where(Supplier.organization_id == current_user.organization_id))
    }
    snap_stmt = (
        select(
            InventorySnapshot.product_id,
            func.coalesce(func.sum(InventorySnapshot.on_hand_qty), 0),
            func.coalesce(func.sum(InventorySnapshot.reserved_qty), 0),
            func.coalesce(func.sum(InventorySnapshot.incoming_qty), 0),
        )
        .where(InventorySnapshot.organization_id == current_user.organization_id)
        .group_by(InventorySnapshot.product_id)
    )
    if store_id:
        snap_stmt = snap_stmt.where(InventorySnapshot.store_id == store_id)
    snaps = db.execute(snap_stmt).all()
    snap_map = {pid: (int(oh), int(res), int(inc)) for pid, oh, res, inc in snaps}

    items = [
        ProductRead(
            id=p.id,
            sku=p.sku,
            name=p.name,
            description=p.description,
            category_code=cats.get(p.category_id, (None, None))[0] if p.category_id else None,
            category_name=cats.get(p.category_id, (None, None))[1] if p.category_id else None,
            supplier_id=p.supplier_id,
            supplier_name=sups.get(p.supplier_id) if p.supplier_id else None,
            selling_price=p.selling_price,
            purchasing_cost=p.purchasing_cost,
            lead_time_days=p.lead_time_days,
            min_order_qty=p.min_order_qty,
            order_pack_size=p.order_pack_size,
            reorder_threshold=p.reorder_threshold,
            storage_requirement=p.storage_requirement,
            is_perishable=p.is_perishable,
            shelf_life_days=p.shelf_life_days,
            total_on_hand=snap_map.get(p.id, (0, 0, 0))[0],
            total_reserved=snap_map.get(p.id, (0, 0, 0))[1],
            total_incoming=snap_map.get(p.id, (0, 0, 0))[2],
            is_active=p.is_active,
            is_synthetic=p.is_synthetic,
            data_source=p.data_source,
        )
        for p in rows
    ]
    return PaginatedResponse(items=items, total=total, page=page, page_size=page_size)


@router.get("/categories")
def list_categories(
    current_user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    rows = db.scalars(
        select(ProductCategory)
        .where(ProductCategory.organization_id == current_user.organization_id)
        .order_by(ProductCategory.code)
    ).all()
    return [{"id": c.id, "code": c.code, "name": c.name} for c in rows]


@router.post("", response_model=ProductRead, status_code=status.HTTP_201_CREATED)
def create_product(
    payload: ProductCreate,
    current_user: CurrentUser = Depends(
        require_roles(UserRole.ORG_ADMIN.value, UserRole.STORE_MANAGER.value, UserRole.INVENTORY_STAFF.value)
    ),
    db: Session = Depends(get_db),
):
    if db.scalar(
        select(Product).where(Product.organization_id == current_user.organization_id, Product.sku == payload.sku.strip())
    ):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="SKU already exists in organization.")

    if payload.supplier_id:
        sup = db.get(Supplier, payload.supplier_id)
        if not sup or sup.organization_id != current_user.organization_id:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Supplier not found.")

    cat = db.scalar(
        select(ProductCategory).where(
            ProductCategory.organization_id == current_user.organization_id,
            ProductCategory.code == payload.category_code.strip(),
        )
    )
    if not cat:
        cat = ProductCategory(
            organization_id=current_user.organization_id,
            code=payload.category_code.strip(),
            name=payload.category_code.strip().title(),
        )
        db.add(cat)
        db.flush()

    prod = Product(
        organization_id=current_user.organization_id,
        category_id=cat.id,
        supplier_id=payload.supplier_id,
        sku=payload.sku.strip(),
        name=payload.name.strip(),
        description=payload.description,
        selling_price=payload.selling_price,
        purchasing_cost=payload.purchasing_cost,
        lead_time_days=payload.lead_time_days,
        min_order_qty=payload.min_order_qty,
        order_pack_size=payload.order_pack_size,
        reorder_threshold=payload.reorder_threshold,
        storage_requirement=payload.storage_requirement,
        is_perishable=payload.is_perishable,
        shelf_life_days=payload.shelf_life_days,
        is_synthetic=False,
        data_source="manual",
    )
    db.add(prod)
    db.flush()

    initial_oh = 0
    if payload.initial_stock_qty is not None:
        target_store = (
            db.get(Store, payload.store_id)
            if payload.store_id
            else db.scalar(select(Store).where(Store.organization_id == current_user.organization_id))
        )
        if target_store and target_store.organization_id == current_user.organization_id:
            db.add(
                InventorySnapshot(
                    organization_id=current_user.organization_id,
                    store_id=target_store.id,
                    product_id=prod.id,
                    on_hand_qty=payload.initial_stock_qty,
                    reserved_qty=0,
                    incoming_qty=0,
                    is_synthetic=False,
                )
            )
            db.add(
                InventoryMovement(
                    organization_id=current_user.organization_id,
                    store_id=target_store.id,
                    product_id=prod.id,
                    movement_type="manual_init",
                    quantity_delta=payload.initial_stock_qty,
                    reference_type="product_create",
                    reference_id=prod.id,
                    created_by=current_user.id,
                )
            )
            initial_oh = payload.initial_stock_qty

    record_audit_log(
        db,
        organization_id=current_user.organization_id,
        user_id=current_user.id,
        action="product.create",
        entity_type="product",
        entity_id=prod.id,
        details={"sku": prod.sku},
    )
    db.commit()
    return ProductRead(
        id=prod.id,
        sku=prod.sku,
        name=prod.name,
        description=prod.description,
        category_code=cat.code,
        category_name=cat.name,
        supplier_id=prod.supplier_id,
        supplier_name=None,
        selling_price=prod.selling_price,
        purchasing_cost=prod.purchasing_cost,
        lead_time_days=prod.lead_time_days,
        min_order_qty=prod.min_order_qty,
        order_pack_size=prod.order_pack_size,
        reorder_threshold=prod.reorder_threshold,
        storage_requirement=prod.storage_requirement,
        is_perishable=prod.is_perishable,
        shelf_life_days=prod.shelf_life_days,
        total_on_hand=initial_oh,
        total_reserved=0,
        total_incoming=0,
        is_active=prod.is_active,
        is_synthetic=prod.is_synthetic,
        data_source=prod.data_source,
    )


@router.get("/{product_id}")
def get_product_detail(
    product_id: str,
    current_user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    prod = db.get(Product, product_id)
    if not prod or prod.organization_id != current_user.organization_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Product not found.")

    cat = db.get(ProductCategory, prod.category_id) if prod.category_id else None
    sup = db.get(Supplier, prod.supplier_id) if prod.supplier_id else None

    sales_rows = db.execute(
        select(SalesDaily.sales_date, func.sum(SalesDaily.quantity), func.sum(SalesDaily.revenue))
        .where(
            SalesDaily.organization_id == current_user.organization_id,
            SalesDaily.product_id == prod.id,
        )
        .group_by(SalesDaily.sales_date)
        .order_by(SalesDaily.sales_date.desc())
        .limit(60)
    ).all()

    movements = db.scalars(
        select(InventoryMovement)
        .where(
            InventoryMovement.organization_id == current_user.organization_id,
            InventoryMovement.product_id == prod.id,
        )
        .order_by(InventoryMovement.created_at.desc())
        .limit(20)
    ).all()

    forecasts = db.scalars(
        select(Forecast)
        .where(
            Forecast.organization_id == current_user.organization_id,
            Forecast.product_id == prod.id,
        )
        .order_by(Forecast.origin_date.desc(), Forecast.horizon_day.asc())
        .limit(28)
    ).all()

    latest_rec = db.scalar(
        select(InventoryRecommendation)
        .where(
            InventoryRecommendation.organization_id == current_user.organization_id,
            InventoryRecommendation.product_id == prod.id,
        )
        .order_by(InventoryRecommendation.created_at.desc())
    )

    snaps = db.scalars(
        select(InventorySnapshot).where(
            InventorySnapshot.organization_id == current_user.organization_id,
            InventorySnapshot.product_id == prod.id,
        )
    ).all()

    return {
        "product": {
            "id": prod.id,
            "sku": prod.sku,
            "name": prod.name,
            "description": prod.description,
            "category": cat.name if cat else None,
            "category_code": cat.code if cat else None,
            "is_active": prod.is_active,
            "supplier": {
                "id": sup.id,
                "name": sup.name,
                "lead_time_days": sup.default_lead_time_days,
                "reliability_score": float(sup.reliability_score),
            }
            if sup
            else None,
            "selling_price": float(prod.selling_price),
            "purchasing_cost": float(prod.purchasing_cost),
            "lead_time_days": prod.lead_time_days,
            "min_order_qty": prod.min_order_qty,
            "order_pack_size": prod.order_pack_size,
            "reorder_threshold": prod.reorder_threshold,
            "storage_requirement": prod.storage_requirement,
            "is_perishable": prod.is_perishable,
            "shelf_life_days": prod.shelf_life_days,
            "is_synthetic": prod.is_synthetic,
            "data_source": prod.data_source,
        },
        "inventory_by_store": [
            {
                "store_id": s.store_id,
                "on_hand_qty": s.on_hand_qty,
                "reserved_qty": s.reserved_qty,
                "incoming_qty": s.incoming_qty,
            }
            for s in snaps
        ],
        "sales_history": [
            {"date": str(d), "quantity": float(q), "revenue": float(r)}
            for d, q, r in reversed(sales_rows)
        ],
        "movements": [
            {
                "id": m.id,
                "movement_type": m.movement_type,
                "quantity_delta": m.quantity_delta,
                "notes": m.notes,
                "created_at": m.created_at.isoformat(),
            }
            for m in movements
        ],
        "forecasts": [
            {
                "target_date": str(f.target_date),
                "horizon_day": f.horizon_day,
                "p10": f.p10,
                "p50": f.p50,
                "p90": f.p90,
                "is_fallback": f.is_fallback,
            }
            for f in forecasts
        ],
        "latest_recommendation": {
            "action": latest_rec.action,
            "recommended_qty": latest_rec.recommended_qty,
            "expected_demand": latest_rec.expected_demand,
            "estimated_cost": float(latest_rec.estimated_cost),
            "risk_if_ignored": latest_rec.risk_if_ignored,
        }
        if latest_rec
        else None,
    }


@router.patch("/{product_id}", response_model=ProductRead)
def update_product(
    product_id: str,
    payload: ProductUpdate,
    current_user: CurrentUser = Depends(
        require_roles(UserRole.ORG_ADMIN.value, UserRole.STORE_MANAGER.value, UserRole.INVENTORY_STAFF.value)
    ),
    db: Session = Depends(get_db),
):
    prod = db.get(Product, product_id)
    if not prod or prod.organization_id != current_user.organization_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Product not found.")
    updates = payload.model_dump(exclude_unset=True)
    if "supplier_id" in updates and updates["supplier_id"]:
        sup_chk = db.get(Supplier, updates["supplier_id"])
        if not sup_chk or sup_chk.organization_id != current_user.organization_id:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Supplier not found.")
    if "category_code" in updates:
        cat_code = updates.pop("category_code")
        if cat_code:
            code_clean = cat_code.strip().upper()
            cat_obj = db.scalar(
                select(ProductCategory).where(
                    ProductCategory.organization_id == current_user.organization_id,
                    ProductCategory.code == code_clean,
                )
            )
            if not cat_obj:
                cat_obj = ProductCategory(
                    organization_id=current_user.organization_id,
                    code=code_clean,
                    name=code_clean.title(),
                )
                db.add(cat_obj)
                db.flush()
            prod.category_id = cat_obj.id
    for k, v in updates.items():
        setattr(prod, k, v)
    record_audit_log(
        db,
        organization_id=current_user.organization_id,
        user_id=current_user.id,
        action="product.update",
        entity_type="product",
        entity_id=prod.id,
    )
    db.commit()
    db.refresh(prod)
    cat = db.get(ProductCategory, prod.category_id) if prod.category_id else None
    sup = db.get(Supplier, prod.supplier_id) if prod.supplier_id else None
    snap_totals = db.execute(
        select(
            func.coalesce(func.sum(InventorySnapshot.on_hand_qty), 0),
            func.coalesce(func.sum(InventorySnapshot.reserved_qty), 0),
            func.coalesce(func.sum(InventorySnapshot.incoming_qty), 0),
        ).where(
            InventorySnapshot.organization_id == current_user.organization_id,
            InventorySnapshot.product_id == prod.id,
        )
    ).one()
    return ProductRead(
        id=prod.id,
        sku=prod.sku,
        name=prod.name,
        description=prod.description,
        category_code=cat.code if cat else None,
        category_name=cat.name if cat else None,
        supplier_id=prod.supplier_id,
        supplier_name=sup.name if sup else None,
        selling_price=prod.selling_price,
        purchasing_cost=prod.purchasing_cost,
        lead_time_days=prod.lead_time_days,
        min_order_qty=prod.min_order_qty,
        order_pack_size=prod.order_pack_size,
        reorder_threshold=prod.reorder_threshold,
        storage_requirement=prod.storage_requirement,
        is_perishable=prod.is_perishable,
        shelf_life_days=prod.shelf_life_days,
        total_on_hand=int(snap_totals[0]),
        total_reserved=int(snap_totals[1]),
        total_incoming=int(snap_totals[2]),
        is_active=prod.is_active,
        is_synthetic=prod.is_synthetic,
        data_source=prod.data_source,
    )


@router.delete("/{product_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_product(
    product_id: str,
    current_user: CurrentUser = Depends(require_roles(UserRole.ORG_ADMIN.value, UserRole.STORE_MANAGER.value)),
    db: Session = Depends(get_db),
):
    prod = db.get(Product, product_id)
    if not prod or prod.organization_id != current_user.organization_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Product not found.")
    db.delete(prod)
    record_audit_log(
        db,
        organization_id=current_user.organization_id,
        user_id=current_user.id,
        action="product.delete",
        entity_type="product",
        entity_id=product_id,
    )
    db.commit()
