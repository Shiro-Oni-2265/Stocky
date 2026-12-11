from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from apps.api.deps import CurrentUser, get_current_user, require_roles
from packages.domain.db import get_db, utc_now
from packages.domain.models import Anomaly, Notification
from packages.domain.security import UserRole
from packages.inventory.analytics import compute_inventory_intelligence

router = APIRouter(prefix="/notifications", tags=["notifications"])


def emit_notification_with_cooldown(
    db: Session,
    organization_id: str,
    event_type: str,
    severity: str,
    title: str,
    message: str,
    dedupe_key: str,
    cooldown_hours: int = 24,
    metadata: dict | None = None,
) -> Notification | None:
    """Creates a notification only if no identical dedupe_key was emitted within the cooldown window."""
    cutoff = utc_now() - timedelta(hours=cooldown_hours)
    recent = db.scalar(
        select(Notification).where(
            Notification.organization_id == organization_id,
            Notification.dedupe_key == dedupe_key,
            Notification.created_at >= cutoff,
        )
    )
    if recent:
        return None
    notif = Notification(
        organization_id=organization_id,
        event_type=event_type,
        severity=severity,
        title=title,
        message=message,
        dedupe_key=dedupe_key,
        metadata_json=metadata or {},
    )
    db.add(notif)
    return notif


@router.get("")
def list_notifications(
    unread_only: bool = False,
    limit: int = Query(default=40, ge=1, le=100),
    current_user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    stmt = select(Notification).where(Notification.organization_id == current_user.organization_id)
    if unread_only:
        stmt = stmt.where(Notification.is_read == False)  # noqa: E712
    rows = db.scalars(stmt.order_by(Notification.created_at.desc()).limit(limit)).all()
    return [
        {
            "id": n.id,
            "event_type": n.event_type,
            "severity": n.severity,
            "title": n.title,
            "message": n.message,
            "dedupe_key": n.dedupe_key,
            "is_read": n.is_read,
            "created_at": n.created_at.isoformat(),
        }
        for n in rows
    ]


@router.post("/evaluate")
def evaluate_alert_thresholds(
    cooldown_hours: int = Query(default=24, ge=1, le=168),
    current_user: CurrentUser = Depends(
        require_roles(UserRole.ORG_ADMIN.value, UserRole.STORE_MANAGER.value, UserRole.INVENTORY_STAFF.value)
    ),
    db: Session = Depends(get_db),
):
    intel = compute_inventory_intelligence(db, current_user.organization_id)
    created = 0
    for it in intel["items"]:
        if it["stockout_risk_level"] == "high":
            n = emit_notification_with_cooldown(
                db,
                current_user.organization_id,
                event_type="stockout_risk",
                severity="high",
                title=f"High stockout risk: {it['sku']} ({it['store_code']})",
                message=f"On-hand {it['on_hand_qty']}, ROP {it['reorder_point']}, days of cover {it['days_of_cover']}.",
                dedupe_key=f"stockout:{it['store_id']}:{it['product_id']}",
                cooldown_hours=cooldown_hours,
            )
            if n:
                created += 1
        if it["expiring_7d_qty"] > 0:
            n = emit_notification_with_cooldown(
                db,
                current_user.organization_id,
                event_type="expiration_risk",
                severity="high",
                title=f"Expiring inventory (<7d): {it['sku']}",
                message=f"{it['expiring_7d_qty']} units expiring by {it['earliest_expiry']}.",
                dedupe_key=f"expiry7d:{it['store_id']}:{it['product_id']}",
                cooldown_hours=cooldown_hours,
            )
            if n:
                created += 1

    open_high_anomalies = db.scalars(
        select(Anomaly).where(
            Anomaly.organization_id == current_user.organization_id,
            Anomaly.status == "open",
            Anomaly.severity == "high",
        )
    ).all()
    for a in open_high_anomalies:
        n = emit_notification_with_cooldown(
            db,
            current_user.organization_id,
            event_type="anomaly_detected",
            severity="high",
            title=f"High-severity anomaly ({a.anomaly_type})",
            message=f"Observed {a.observed_value} vs expected {a.expected_value} on {a.detected_for_date}.",
            dedupe_key=f"anomaly:{a.id}",
            cooldown_hours=cooldown_hours,
        )
        if n:
            created += 1

    db.commit()
    return {"created_notifications": created}


@router.post("/read-all")
def mark_all_notifications_read(
    current_user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    rows = db.scalars(
        select(Notification).where(
            Notification.organization_id == current_user.organization_id,
            Notification.is_read == False,  # noqa: E712
        )
    ).all()
    for n in rows:
        n.is_read = True
    db.commit()
    return {"marked_read": len(rows)}


@router.post("/{notification_id}/read")
def mark_notification_read(
    notification_id: str,
    current_user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    n = db.get(Notification, notification_id)
    if not n or n.organization_id != current_user.organization_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Notification not found.")
    n.is_read = True
    db.commit()
    return {"id": n.id, "is_read": True}
