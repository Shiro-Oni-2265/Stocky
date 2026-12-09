from datetime import date, timedelta
from decimal import Decimal

import pandas as pd

from packages.anomaly_detection.benchmark import run_synthetic_anomaly_benchmark
from packages.anomaly_detection.detectors import (
    detect_inventory_discrepancies,
    detect_isolation_forest,
    detect_robust_mad,
    detect_rule_based,
)
from packages.domain.models import (
    InventoryBatch,
    InventorySnapshot,
    Organization,
    Product,
    SalesDaily,
    Store,
)
from packages.inventory.analytics import compute_inventory_intelligence


def test_inventory_analytics_formulas_zero_demand_and_fefo(db_session):
    db = db_session
    org = Organization(name="Inv Org", slug="inv-org")
    db.add(org)
    db.flush()
    store = Store(organization_id=org.id, code="S1", name="Store 1")
    db.add(store)
    db.flush()

    p_zero = Product(
        organization_id=org.id,
        sku="ZERO-1",
        name="Zero Demand Item",
        selling_price=Decimal("50000"),
        purchasing_cost=Decimal("30000"),
        lead_time_days=3,
    )
    p_perish = Product(
        organization_id=org.id,
        sku="PERISH-1",
        name="Fresh Milk",
        selling_price=Decimal("40000"),
        purchasing_cost=Decimal("28000"),
        lead_time_days=2,
        is_perishable=True,
        shelf_life_days=10,
    )
    db.add_all([p_zero, p_perish])
    db.flush()

    db.add_all(
        [
            InventorySnapshot(organization_id=org.id, store_id=store.id, product_id=p_zero.id, on_hand_qty=40, reserved_qty=5, incoming_qty=10),
            InventorySnapshot(organization_id=org.id, store_id=store.id, product_id=p_perish.id, on_hand_qty=20, reserved_qty=0, incoming_qty=0),
        ]
    )
    today = date.today()
    # Add FEFO batch expiring in 3 days (no batch added for p_zero)
    db.add(
        InventoryBatch(
            organization_id=org.id,
            store_id=store.id,
            product_id=p_perish.id,
            batch_code="B-EXP-SOON",
            quantity_remaining=20,
            unit_cost=Decimal("28000"),
            received_date=today - timedelta(days=5),
            expiration_date=today + timedelta(days=3),
        )
    )
    for d_off in range(1, 15):
        db.add(
            SalesDaily(
                organization_id=org.id,
                store_id=store.id,
                product_id=p_perish.id,
                sales_date=today - timedelta(days=d_off),
                quantity=Decimal("2"),
                unit_price=Decimal("40000"),
                revenue=Decimal("80000"),
            )
        )
    db.commit()

    intel = compute_inventory_intelligence(db_session, org.id)
    by_sku = {it["sku"]: it for it in intel["items"]}

    z_item = by_sku["ZERO-1"]
    assert z_item["inventory_position"] == 40 + 10 - 5
    assert z_item["zero_demand"] is True
    assert z_item["days_of_cover"] is None
    assert z_item["batch_data_available"] is False
    assert z_item["overstock_risk_level"] == "high"

    p_item = by_sku["PERISH-1"]
    assert p_item["batch_data_available"] is True
    assert p_item["expiring_7d_qty"] == 20
    assert p_item["expiration_risk_level"] == "high"
    assert p_item["expected_waste_units"] > 0


def test_all_anomaly_detectors_and_benchmark():
    bench = run_synthetic_anomaly_benchmark(seed=42)
    assert set(bench["detectors"].keys()) == {"rule_based_iqr", "robust_mad_zscore", "isolation_forest"}
    assert bench["detectors"]["robust_mad_zscore"]["recall"] >= 0.70

    # Reconciliation mismatch check
    disc = detect_inventory_discrepancies([{"store_id": "S1", "product_id": "P1", "on_hand_qty": 3, "reserved_qty": 8}])
    assert len(disc) == 1
    assert disc[0]["anomaly_type"] == "stock_reconciliation_mismatch"

    # Quick smoke check on all detectors
    start = date(2026, 5, 1)
    rows = [
        {"store_id": "S1", "product_id": "P1", "sales_date": start + timedelta(days=i), "quantity": 10.0, "was_stockout": False}
        for i in range(30)
    ]
    rows[-2]["quantity"] = 60.0
    df = pd.DataFrame(rows)
    assert len(detect_rule_based(df)) >= 1
    assert len(detect_robust_mad(df)) >= 1
    assert len(detect_isolation_forest(df)) >= 1
