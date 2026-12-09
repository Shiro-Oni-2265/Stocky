import random
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from packages.domain.models import (
    Anomaly,
    CalendarEvent,
    InventoryBatch,
    InventoryMovement,
    InventorySnapshot,
    Organization,
    Product,
    ProductCategory,
    Promotion,
    PurchaseOrder,
    PurchaseOrderItem,
    SalesDaily,
    Store,
    Supplier,
    User,
)
from packages.domain.security import UserRole, hash_password


def ensure_demo_organization_seeded(
    db: Session,
    seed: int = 42,
    history_days: int = 180,
    reset_existing: bool = False,
    end_date: date | None = None,
) -> dict[str, Any]:
    """Deterministically seeds Stocky Demo Retail with 36 SKUs, 2 stores, and 180 days of history.

    All generated operational attributes (costs, lead times, capacities, batches) are tagged
    `is_synthetic=True` to maintain strict data provenance.
    """
    existing_org = db.scalar(select(Organization).where(Organization.slug == "stocky-demo-retail"))
    if existing_org and not reset_existing:
        prod_count = db.query(Product).filter(Product.organization_id == existing_org.id).count()
        if prod_count > 0:
            return {
                "organization_id": existing_org.id,
                "status": "already_seeded",
                "products": prod_count,
            }

    if existing_org and reset_existing:
        db.execute(delete(Organization).where(Organization.id == existing_org.id))
        db.flush()
        existing_org = None

    if not existing_org:
        org = Organization(
            name="Stocky Demo Retail",
            slug="stocky-demo-retail",
            business_type="convenience_store",
            default_currency="VND",
            default_locale="vi",
            timezone="Asia/Ho_Chi_Minh",
            holding_cost_rate_annual=Decimal("0.2200"),
            default_service_level=Decimal("0.9500"),
            warehouse_capacity_units=8500,
            settings_json={"demo_seed": seed, "is_synthetic_dataset": True},
        )
        db.add(org)
        db.flush()
    else:
        org = existing_org

    # Seed 4 RBAC demo users if absent
    demo_pw = hash_password("StockyDemo123!")
    demo_users = [
        ("admin@stocky.demo", "Tran Minh Quan (Admin)", UserRole.ORG_ADMIN.value),
        ("manager@stocky.demo", "Le Thu Ha (Manager)", UserRole.STORE_MANAGER.value),
        ("staff@stocky.demo", "Nguyen Hoang Nam (Staff)", UserRole.INVENTORY_STAFF.value),
        ("analyst@stocky.demo", "Pham Linh Chi (Analyst)", UserRole.ANALYST.value),
    ]
    for email, full_name, role in demo_users:
        if not db.scalar(select(User).where(User.email == email)):
            db.add(
                User(
                    organization_id=org.id,
                    email=email,
                    full_name=full_name,
                    password_hash=demo_pw,
                    role=role,
                    preferred_locale="vi",
                )
            )

    return populate_org_with_demo_data(db, org, seed=seed, history_days=history_days, end_date=end_date)


def populate_org_with_demo_data(
    db: Session,
    org: Organization,
    seed: int = 42,
    history_days: int = 180,
    end_date: date | None = None,
) -> dict[str, Any]:
    """Populates a given Organization with deterministic synthetic retail operations data."""
    rng = random.Random(seed)
    end_date = end_date or (datetime.now(UTC).date() - timedelta(days=1))
    start_date = end_date - timedelta(days=history_days - 1)

    # Clear existing operational tables for idempotent demo reload
    for model in (
        InventoryMovement,
        InventoryBatch,
        InventorySnapshot,
        SalesDaily,
        Promotion,
        CalendarEvent,
        PurchaseOrder,
        Anomaly,
        Product,
        Supplier,
        ProductCategory,
        Store,
    ):
        db.execute(delete(model).where(model.organization_id == org.id))
    db.flush()

    stores = [
        Store(
            organization_id=org.id,
            code="HCM-Q1",
            name="Cua hang Quan 1 - Le Loi",
            address="120 Le Loi, Q1, TP.HCM",
            capacity_units=4500,
            is_synthetic=True,
        ),
        Store(
            organization_id=org.id,
            code="HCM-Q7",
            name="Cua hang Quan 7 - Phu My Hung",
            address="45 Nguyen Van Linh, Q7, TP.HCM",
            capacity_units=4000,
            is_synthetic=True,
        ),
    ]
    db.add_all(stores)

    categories_spec = [
        ("BEV", "Do uong & Giai khat"),
        ("DAIRY", "Sua & Che pham tu sua"),
        ("SNACK", "Banh keo & An vat"),
        ("STAPLE", "Thuc pham thiet yeu"),
        ("PERSONAL", "Cham soc ca nhan"),
    ]
    cat_map: dict[str, ProductCategory] = {}
    for code, name in categories_spec:
        c = ProductCategory(organization_id=org.id, code=code, name=name)
        db.add(c)
        cat_map[code] = c

    suppliers_spec = [
        ("SUP-BEV", "Saigon Beverage Co.", "orders@sgbev.demo", 2, Decimal("0.9700"), Decimal("800000")),
        ("SUP-DAIRY", "Mekong Dairy Cold Chain", "supply@mekongdairy.demo", 2, Decimal("0.9800"), Decimal("600000")),
        ("SUP-FMCG", "VietNam FMCG Wholesale", "b2b@vnfmcg.demo", 4, Decimal("0.9200"), Decimal("1200000")),
        ("SUP-IMPORT", "Asia Pantry Imports", "import@asiapantry.demo", 6, Decimal("0.8800"), Decimal("1500000")),
    ]
    sup_map: dict[str, Supplier] = {}
    for code, name, email, lt, rel, mov in suppliers_spec:
        s = Supplier(
            organization_id=org.id,
            code=code,
            name=name,
            contact_email=email,
            default_lead_time_days=lt,
            reliability_score=rel,
            min_order_value=mov,
            is_synthetic=True,
        )
        db.add(s)
        sup_map[code] = s

    db.flush()

    # 36 SKUs across distinct retail demand regimes
    # (sku, name, cat, sup, price, cost, lt, moq, pack, thresh, storage, perish, shelf, regime, base_mean, init_stock_mult)
    sku_catalog = [
        ("SKU-BEV-001", "Tra Xanh Khong Do 500ml", "BEV", "SUP-BEV", 12000, 8200, 2, 24, 24, 60, "ambient", False, 365, "steady", 28.0, 0.9),
        ("SKU-BEV-002", "Nuoc Khoang Lavie 500ml", "BEV", "SUP-BEV", 7000, 4200, 2, 24, 24, 72, "ambient", False, 365, "steady", 35.0, 0.7),
        ("SKU-BEV-003", "Ca Phe Sua Da Lon 240ml", "BEV", "SUP-BEV", 16000, 10800, 2, 24, 12, 48, "ambient", False, 270, "weekend", 20.0, 1.4),
        ("SKU-BEV-004", "Bia Saigon Special 330ml", "BEV", "SUP-BEV", 18500, 13800, 3, 24, 24, 72, "chilled", False, 180, "weekend", 24.0, 3.8),
        ("SKU-BEV-005", "Nuoc Ep Cam Twister 450ml", "BEV", "SUP-BEV", 14000, 9500, 2, 12, 12, 30, "ambient", False, 240, "promo", 14.0, 0.5),
        ("SKU-BEV-006", "Tra O Long Tea+ Plus 450ml", "BEV", "SUP-BEV", 13000, 8800, 2, 24, 24, 48, "ambient", False, 300, "steady", 18.0, 2.2),
        ("SKU-BEV-007", "Nuoc Tang Luc RedBull 250ml", "BEV", "SUP-BEV", 15000, 10500, 2, 24, 24, 48, "ambient", False, 365, "steady", 22.0, 0.4),
        ("SKU-BEV-008", "Nuoc Dua Tuoi Cocoxim 330ml", "BEV", "SUP-BEV", 22000, 15500, 3, 12, 12, 24, "chilled", True, 30, "cold_start", 7.0, 1.8),

        ("SKU-DAIRY-001", "Sua Tuoi Vinamilk It Duong 1L", "DAIRY", "SUP-DAIRY", 38000, 28500, 2, 12, 12, 36, "chilled", True, 21, "steady", 16.0, 0.8),
        ("SKU-DAIRY-002", "Sua Chua An Co Duong Loc 4", "DAIRY", "SUP-DAIRY", 28000, 20500, 2, 12, 6, 30, "chilled", True, 16, "steady", 15.0, 1.5),
        ("SKU-DAIRY-003", "Sua Tuoi Thanh Trung Dalatmilk 950ml", "DAIRY", "SUP-DAIRY", 46000, 34500, 2, 6, 6, 18, "chilled", True, 10, "perishable_risk", 8.0, 2.8),
        ("SKU-DAIRY-004", "Pho Mai Con Bo Cuoi 8 Mieng", "DAIRY", "SUP-DAIRY", 42000, 31000, 3, 10, 10, 20, "chilled", True, 45, "steady", 6.5, 2.5),
        ("SKU-DAIRY-005", "Sua Hat Hanh Nhan 1L", "DAIRY", "SUP-DAIRY", 68000, 49000, 4, 6, 6, 12, "chilled", True, 30, "intermittent", 2.2, 5.5),
        ("SKU-DAIRY-006", "Bo Lactel Nhat 200g", "DAIRY", "SUP-DAIRY", 89000, 66000, 4, 5, 5, 10, "chilled", True, 35, "intermittent", 1.8, 4.0),
        ("SKU-DAIRY-007", "Sua Dau Nanh Fami Hop 200ml", "DAIRY", "SUP-DAIRY", 6500, 4400, 2, 40, 40, 80, "ambient", False, 180, "steady", 30.0, 0.6),

        ("SKU-SNACK-001", "Khoai Tay Chien Lay's 95g", "SNACK", "SUP-FMCG", 24000, 16200, 4, 15, 15, 45, "ambient", False, 180, "weekend", 14.0, 1.1),
        ("SKU-SNACK-002", "Banh Oreo Socola 120g", "SNACK", "SUP-FMCG", 22000, 14800, 4, 12, 12, 36, "ambient", False, 240, "promo", 11.0, 0.7),
        ("SKU-SNACK-003", "Hat Dieu Rang Muoi 150g", "SNACK", "SUP-FMCG", 78000, 54000, 4, 10, 5, 20, "ambient", False, 180, "intermittent", 2.5, 6.2),
        ("SKU-SNACK-004", "Banh Gao One One 150g", "SNACK", "SUP-FMCG", 26000, 17900, 4, 12, 12, 30, "ambient", False, 200, "steady", 10.0, 1.3),
        ("SKU-SNACK-005", "Keo Cao Su Doublemint", "SNACK", "SUP-FMCG", 15000, 9800, 4, 20, 20, 40, "ambient", False, 365, "steady", 12.0, 4.8),
        ("SKU-SNACK-006", "Socola KitKat 4 Thanh", "SNACK", "SUP-IMPORT", 29000, 19800, 6, 12, 12, 30, "chilled", False, 270, "weekend", 9.0, 0.6),
        ("SKU-SNACK-007", "Rong Bien An Lien Tao Kae Noi", "SNACK", "SUP-IMPORT", 36000, 24500, 6, 12, 12, 24, "ambient", False, 240, "cold_start", 5.5, 1.5),

        ("SKU-STAPLE-001", "Mi Hao Hao Tom Chua Cay", "STAPLE", "SUP-FMCG", 4500, 3100, 3, 30, 30, 120, "ambient", False, 180, "steady", 45.0, 0.5),
        ("SKU-STAPLE-002", "Gao ST25 Tui 5kg", "STAPLE", "SUP-FMCG", 175000, 138000, 4, 5, 5, 15, "ambient", False, 180, "steady", 5.0, 1.4),
        ("SKU-STAPLE-003", "Dau An Simply 1L", "STAPLE", "SUP-FMCG", 62000, 47000, 4, 12, 12, 24, "ambient", False, 365, "promo", 8.0, 0.9),
        ("SKU-STAPLE-004", "Nuoc Mam Nam Ngu 750ml", "STAPLE", "SUP-FMCG", 49000, 36000, 4, 12, 12, 24, "ambient", False, 365, "steady", 7.5, 2.0),
        ("SKU-STAPLE-005", "Trung Ga Ba Huan Hop 10 Qua", "STAPLE", "SUP-DAIRY", 36000, 27000, 2, 10, 10, 30, "chilled", True, 12, "perishable_risk", 14.0, 1.8),
        ("SKU-STAPLE-006", "Banh Mi Tuoi Sandwich 400g", "STAPLE", "SUP-DAIRY", 28000, 19500, 2, 10, 5, 25, "ambient", True, 6, "perishable_risk", 16.0, 1.6),
        ("SKU-STAPLE-007", "Gia Vi Hat Nem Knorr 400g", "STAPLE", "SUP-FMCG", 39000, 28500, 4, 12, 12, 24, "ambient", False, 365, "intermittent", 3.0, 7.0),

        ("SKU-PERS-001", "Kem Danh Rang Colgate 180g", "PERSONAL", "SUP-FMCG", 45000, 31500, 4, 12, 12, 24, "ambient", False, 730, "steady", 6.0, 1.7),
        ("SKU-PERS-002", "Dau Goi Clear Men 630g", "PERSONAL", "SUP-FMCG", 165000, 118000, 4, 6, 6, 15, "ambient", False, 730, "promo", 4.0, 0.6),
        ("SKU-PERS-003", "Khan Giay Kho Pulppy Hop", "PERSONAL", "SUP-FMCG", 25000, 16500, 4, 20, 10, 40, "ambient", False, 730, "steady", 13.0, 1.2),
        ("SKU-PERS-004", "Nuoc Rua Tay Lifebuoy 500g", "PERSONAL", "SUP-FMCG", 82000, 58000, 4, 8, 8, 16, "ambient", False, 730, "intermittent", 2.0, 8.5),
        ("SKU-PERS-005", "Sua Tam Dove 500g", "PERSONAL", "SUP-IMPORT", 145000, 104000, 6, 6, 6, 12, "ambient", False, 730, "intermittent", 1.5, 6.0),
        ("SKU-PERS-006", "Mat Na Duong Am Nhat Ban", "PERSONAL", "SUP-IMPORT", 48000, 32000, 6, 10, 10, 20, "ambient", False, 540, "cold_start", 4.5, 1.4),
        ("SKU-PERS-007", "Ban Chai Danh Rang P/S", "PERSONAL", "SUP-FMCG", 28000, 17500, 4, 12, 12, 24, "ambient", False, 999, "dead_stock", 0.3, 14.0),
    ]

    products: list[tuple[Product, str, float, float]] = []
    for row in sku_catalog:
        (
            sku, name, cat_c, sup_c, price, cost, lt, moq, pack, thresh,
            storage, perish, shelf, regime, base_mean, stock_mult,
        ) = row
        p = Product(
            organization_id=org.id,
            category_id=cat_map[cat_c].id,
            supplier_id=sup_map[sup_c].id,
            sku=sku,
            name=name,
            description=f"Synthetic demo SKU ({regime} demand pattern).",
            selling_price=Decimal(str(price)),
            purchasing_cost=Decimal(str(cost)),
            lead_time_days=lt,
            min_order_qty=moq,
            order_pack_size=pack,
            reorder_threshold=thresh,
            storage_requirement=storage,
            is_perishable=perish,
            shelf_life_days=shelf,
            is_synthetic=True,
            data_source="synthetic_demo_v1",
        )
        db.add(p)
        products.append((p, regime, base_mean, stock_mult))

    db.flush()

    # Calendar holidays (Vietnamese retail calendar)
    holiday_offsets = [15, 45, 90, 120, 150, 170]
    holiday_dates: set[date] = set()
    for idx, off in enumerate(holiday_offsets):
        hd = start_date + timedelta(days=off)
        if hd <= end_date:
            holiday_dates.add(hd)
            db.add(
                CalendarEvent(
                    organization_id=org.id,
                    event_date=hd,
                    name=f"Retail Holiday Event #{idx + 1}",
                    event_type="holiday",
                    is_holiday=True,
                )
            )

    # Promotions
    promo_windows = [
        (start_date + timedelta(days=30), start_date + timedelta(days=36), "BEV Promo Wave 1"),
        (start_date + timedelta(days=85), start_date + timedelta(days=91), "Mid-Cycle Flash Promo"),
        (start_date + timedelta(days=140), start_date + timedelta(days=146), "Snack & Personal Care Promo"),
        (end_date - timedelta(days=3), end_date + timedelta(days=10), "Active & Upcoming Promo"),
    ]
    for p_start, p_end, p_name in promo_windows:
        db.add(
            Promotion(
                organization_id=org.id,
                name=p_name,
                discount_pct=Decimal("15.00"),
                start_date=p_start,
                end_date=p_end,
                is_synthetic=True,
            )
        )

    # Injected anomaly dates (8 labeled ground-truth anomalies near the end of the window)
    anomaly_injections: dict[tuple[str, date], tuple[float, str]] = {
        ("SKU-BEV-001", end_date - timedelta(days=4)): (3.6, "spike"),
        ("SKU-BEV-007", end_date - timedelta(days=2)): (3.2, "spike"),
        ("SKU-STAPLE-001", end_date - timedelta(days=3)): (0.05, "drop"),
        ("SKU-DAIRY-001", end_date - timedelta(days=5)): (3.1, "spike"),
        ("SKU-SNACK-001", end_date - timedelta(days=1)): (3.8, "spike"),
        ("SKU-STAPLE-003", end_date - timedelta(days=6)): (0.0, "drop"),
        ("SKU-BEV-002", end_date - timedelta(days=7)): (2.9, "spike"),
        ("SKU-PERS-001", end_date - timedelta(days=2)): (3.5, "spike"),
    }

    sales_rows: list[SalesDaily] = []
    for store_idx, store in enumerate(stores):
        store_scale = 1.0 if store_idx == 0 else 0.78
        for prod, regime, base_mean, _stock_mult in products:
            # Cold-start SKUs only have recent 7 days of sales
            effective_start = end_date - timedelta(days=6) if regime == "cold_start" else start_date
            cur_day = effective_start
            while cur_day <= end_date:
                dow = cur_day.weekday()
                is_weekend = dow >= 5
                is_holiday = cur_day in holiday_dates
                on_promo = any(w0 <= cur_day <= w1 for w0, w1, _ in promo_windows) and regime in (
                    "promo",
                    "steady",
                    "weekend",
                )

                mean_q = base_mean * store_scale
                if regime == "weekend" and is_weekend:
                    mean_q *= 1.55
                elif is_weekend:
                    mean_q *= 1.15
                if is_holiday:
                    mean_q *= 1.30
                if on_promo:
                    mean_q *= 1.35

                # Gentle upward trend on steady/promo SKUs
                day_idx = (cur_day - start_date).days
                mean_q *= 1.0 + 0.08 * (day_idx / max(history_days, 1))

                if regime == "intermittent":
                    qty = float(rng.randint(1, 5)) if rng.random() < 0.22 else 0.0
                elif regime == "dead_stock":
                    qty = 1.0 if rng.random() < 0.08 else 0.0
                else:
                    sigma = max(1.0, mean_q * 0.22)
                    qty = max(0.0, round(rng.gauss(mean_q, sigma)))

                was_stockout = False
                if store_idx == 0 and (prod.sku, cur_day) in anomaly_injections:
                    mult, _atype = anomaly_injections[(prod.sku, cur_day)]
                    qty = max(0.0, round(mean_q * mult))
                elif regime == "steady" and rng.random() < 0.025:
                    # Simulate occasional stockout-censored observation
                    qty = max(0.0, round(qty * 0.35))
                    was_stockout = True

                unit_price = prod.selling_price * Decimal("0.85") if on_promo else prod.selling_price
                revenue = (Decimal(str(qty)) * unit_price).quantize(Decimal("0.01"))
                sales_rows.append(
                    SalesDaily(
                        organization_id=org.id,
                        store_id=store.id,
                        product_id=prod.id,
                        sales_date=cur_day,
                        quantity=Decimal(str(int(qty))),
                        unit_price=unit_price,
                        revenue=revenue,
                        on_promotion=on_promo,
                        was_stockout=was_stockout,
                        is_synthetic=True,
                        data_source="synthetic_demo_v1",
                    )
                )
                cur_day += timedelta(days=1)

    db.bulk_save_objects(sales_rows)

    # Current inventory snapshots + FEFO batches + initial movements
    snap_count = 0
    batch_count = 0
    for store_idx, store in enumerate(stores):
        store_scale = 1.0 if store_idx == 0 else 0.78
        for prod, regime, base_mean, stock_mult in products:
            on_hand = max(0, int(round(base_mean * store_scale * 7 * stock_mult)))
            if prod.sku in ("SKU-BEV-002", "SKU-STAPLE-001", "SKU-BEV-007"):
                # Deliberately create acute stockout risks for demo realism
                on_hand = max(2, int(round(base_mean * store_scale * 1.2)))
            reserved = min(on_hand, int(round(on_hand * 0.08))) if on_hand > 10 else 0
            incoming = prod.order_pack_size if prod.sku == "SKU-BEV-006" else 0

            db.add(
                InventorySnapshot(
                    organization_id=org.id,
                    store_id=store.id,
                    product_id=prod.id,
                    on_hand_qty=on_hand,
                    reserved_qty=reserved,
                    incoming_qty=incoming,
                    is_synthetic=True,
                )
            )
            snap_count += 1

            if prod.is_perishable and on_hand > 0:
                first_half = max(1, on_hand // 2)
                second_half = on_hand - first_half
                exp_soon = end_date + timedelta(days=4 if regime == "perishable_risk" else 10)
                exp_later = end_date + timedelta(days=max(12, (prod.shelf_life_days or 20) - 2))
                db.add(
                    InventoryBatch(
                        organization_id=org.id,
                        store_id=store.id,
                        product_id=prod.id,
                        batch_code=f"B-{prod.sku}-{store.code}-1",
                        quantity_remaining=first_half,
                        unit_cost=prod.purchasing_cost,
                        received_date=end_date - timedelta(days=4),
                        expiration_date=exp_soon,
                        is_synthetic=True,
                    )
                )
                batch_count += 1
                if second_half > 0:
                    db.add(
                        InventoryBatch(
                            organization_id=org.id,
                            store_id=store.id,
                            product_id=prod.id,
                            batch_code=f"B-{prod.sku}-{store.code}-2",
                            quantity_remaining=second_half,
                            unit_cost=prod.purchasing_cost,
                            received_date=end_date - timedelta(days=1),
                            expiration_date=exp_later,
                            is_synthetic=True,
                        )
                    )
                    batch_count += 1

            db.add(
                InventoryMovement(
                    organization_id=org.id,
                    store_id=store.id,
                    product_id=prod.id,
                    movement_type="initial_snapshot",
                    quantity_delta=on_hand,
                    reference_type="demo_seed",
                    notes="Synthetic initial stock snapshot",
                )
            )

    # Create 1 open sample PO (ordered, waiting receipt) for SKU-BEV-006
    bev6 = next(p for p, _, _, _ in products if p.sku == "SKU-BEV-006")
    po = PurchaseOrder(
        organization_id=org.id,
        store_id=stores[0].id,
        supplier_id=sup_map["SUP-BEV"].id,
        po_number="PO-DEMO-0001",
        status="ordered",
        total_amount=(bev6.purchasing_cost * Decimal(bev6.order_pack_size)).quantize(Decimal("0.01")),
        currency="VND",
        expected_delivery_date=end_date + timedelta(days=2),
        notes="Sample incoming purchase order (synthetic demo)",
        ordered_at=datetime.now(UTC) - timedelta(days=1),
    )
    db.add(po)
    db.flush()
    db.add(
        PurchaseOrderItem(
            purchase_order_id=po.id,
            product_id=bev6.id,
            ordered_qty=bev6.order_pack_size,
            received_qty=0,
            unit_cost=bev6.purchasing_cost,
            line_total=(bev6.purchasing_cost * Decimal(bev6.order_pack_size)).quantize(Decimal("0.01")),
        )
    )

    db.commit()
    return {
        "organization_id": org.id,
        "status": "seeded",
        "stores": len(stores),
        "products": len(products),
        "sales_rows": len(sales_rows),
        "snapshots": snap_count,
        "batches": batch_count,
        "injected_anomalies": len(anomaly_injections),
        "seed": seed,
    }
