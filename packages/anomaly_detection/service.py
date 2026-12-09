
import pandas as pd
from sqlalchemy import select
from sqlalchemy.orm import Session

from packages.anomaly_detection.detectors import (
    detect_inventory_discrepancies,
    detect_isolation_forest,
    detect_robust_mad,
    detect_rule_based,
)
from packages.domain.models import Anomaly, InventorySnapshot, SalesDaily


def run_anomaly_detection_for_org(
    db: Session,
    organization_id: str,
    detector: str = "robust_mad_zscore",
) -> list[Anomaly]:
    sales_rows = db.scalars(
        select(SalesDaily).where(SalesDaily.organization_id == organization_id)
    ).all()
    if not sales_rows:
        return []

    df = pd.DataFrame(
        [
            {
                "store_id": s.store_id,
                "product_id": s.product_id,
                "sales_date": s.sales_date,
                "quantity": float(s.quantity),
                "was_stockout": bool(s.was_stockout),
            }
            for s in sales_rows
        ]
    )

    if detector == "rule_based_iqr":
        candidates = detect_rule_based(df)
    elif detector == "isolation_forest":
        candidates = detect_isolation_forest(df)
    elif detector == "all":
        candidates = detect_robust_mad(df) + detect_rule_based(df) + detect_isolation_forest(df)
    else:
        candidates = detect_robust_mad(df)

    snaps = db.scalars(
        select(InventorySnapshot).where(InventorySnapshot.organization_id == organization_id)
    ).all()
    candidates.extend(
        detect_inventory_discrepancies(
            [
                {
                    "store_id": s.store_id,
                    "product_id": s.product_id,
                    "on_hand_qty": s.on_hand_qty,
                    "reserved_qty": s.reserved_qty,
                }
                for s in snaps
            ]
        )
    )

    existing_keys = set(
        db.execute(
            select(
                Anomaly.store_id,
                Anomaly.product_id,
                Anomaly.detected_for_date,
                Anomaly.anomaly_type,
            ).where(Anomaly.organization_id == organization_id)
        ).all()
    )

    created: list[Anomaly] = []
    for c in candidates:
        key = (c["store_id"], c["product_id"], c["detected_for_date"], c["anomaly_type"])
        if key in existing_keys:
            continue
        existing_keys.add(key)
        a = Anomaly(
            organization_id=organization_id,
            store_id=c["store_id"],
            product_id=c["product_id"],
            anomaly_type=c["anomaly_type"],
            detector_name=c["detector_name"],
            severity=c["severity"],
            anomaly_score=c["anomaly_score"],
            observed_value=c["observed_value"],
            expected_value=c["expected_value"],
            expected_low=c["expected_low"],
            expected_high=c["expected_high"],
            detected_for_date=c["detected_for_date"],
            status="open",
            evidence_json=c["evidence"],
            recommended_action=c["recommended_action"],
        )
        db.add(a)
        created.append(a)

    db.commit()
    for a in created:
        db.refresh(a)
    return created
