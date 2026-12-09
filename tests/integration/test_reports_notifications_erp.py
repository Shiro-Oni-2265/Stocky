import numpy as np

from packages.forecasting.monitoring import evaluate_drift_and_degradation


def test_reports_csv_and_notifications_cooldown(client):
    admin = client.post("/api/v1/auth/demo-login", json={"role": "org_admin"}).json()
    hdr = {"Authorization": f"Bearer {admin['access_token']}"}

    for rtype in (
        "daily_inventory_summary",
        "weekly_business_performance",
        "demand_forecast",
        "stockout_risk",
        "overstock",
        "expiration_risk",
        "purchasing_recommendation",
        "model_performance",
    ):
        rj = client.get(f"/api/v1/reports/{rtype}", headers=hdr)
        assert rj.status_code == 200, rtype
        rc = client.get(f"/api/v1/reports/{rtype}?format=csv", headers=hdr)
        assert rc.status_code == 200, rtype
        assert "text/csv" in rc.headers["content-type"]

    # Notifications evaluation + cooldown deduplication
    ev1 = client.post("/api/v1/notifications/evaluate?cooldown_hours=24", headers=hdr)
    assert ev1.status_code == 200
    ev2 = client.post("/api/v1/notifications/evaluate?cooldown_hours=24", headers=hdr)
    assert ev2.status_code == 200
    assert ev2.json()["created_notifications"] == 0


def test_odoo_mock_contract_and_drift_separation(client):
    admin = client.post("/api/v1/auth/demo-login", json={"role": "org_admin"}).json()
    hdr = {"Authorization": f"Bearer {admin['access_token']}"}

    t_res = client.post(
        "/api/v1/erp/connection/test",
        headers=hdr,
        json={"use_mock": True, "is_active": True},
    )
    assert t_res.status_code == 200
    assert t_res.json()["is_mock"] is True

    for entity in ("products", "suppliers", "inventory", "sales"):
        s_res = client.post(
            "/api/v1/erp/sync",
            headers=hdr,
            json={"entity_type": entity, "dry_run": True},
        )
        assert s_res.status_code == 200
        assert s_res.json()["is_mock"] is True
        assert s_res.json()["records_processed"] >= 1

    # Verify drift monitor separates data drift from confirmed accuracy degradation
    drift = evaluate_drift_and_degradation(
        reference_demand=np.full(50, 10.0),
        recent_demand=np.full(50, 35.0),
        reference_preds=np.full(50, 10.0),
        recent_preds=np.full(50, 35.0),
        baseline_mae=2.0,
        delayed_actuals_mae=2.1,
    )
    assert drift["confirmed_accuracy_degradation"] is False
    assert drift["ks_statistic"] > 0.5
