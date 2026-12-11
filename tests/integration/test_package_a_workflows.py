from datetime import date, timedelta


def _demo_headers(client) -> dict[str, str]:
    resp = client.post("/api/v1/auth/demo-login", json={"role": "org_admin"})
    assert resp.status_code == 200
    token = resp.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def test_fefo_batch_adjustment_and_depletion(client):
    headers = _demo_headers(client)
    store_res = client.post(
        "/api/v1/stores",
        headers=headers,
        json={"code": "ST-FEFO", "name": "FEFO Store", "capacity_units": 1000},
    )
    assert store_res.status_code == 201
    store_id = store_res.json()["id"]

    prod_res = client.post(
        "/api/v1/products",
        headers=headers,
        json={
            "sku": "MILK-FEFO-1",
            "name": "Fresh Milk 1L",
            "category_code": "DAIRY",
            "selling_price": "38000",
            "purchasing_cost": "26000",
            "is_perishable": True,
            "shelf_life_days": 10,
            "initial_stock_qty": 0,
            "store_id": store_id,
        },
    )
    assert prod_res.status_code == 201
    product_id = prod_res.json()["id"]

    exp_early = str(date.today() + timedelta(days=5))
    exp_late = str(date.today() + timedelta(days=12))

    # Add two batches with distinct expiry dates
    r1 = client.post(
        "/api/v1/inventory/movements",
        headers=headers,
        json={
            "store_id": store_id,
            "product_id": product_id,
            "quantity_delta": 10,
            "movement_type": "batch_receipt",
            "batch_code": "LOT-EARLY",
            "expiration_date": exp_early,
        },
    )
    assert r1.status_code == 201
    assert r1.json()["on_hand_qty"] == 10

    r2 = client.post(
        "/api/v1/inventory/movements",
        headers=headers,
        json={
            "store_id": store_id,
            "product_id": product_id,
            "quantity_delta": 15,
            "movement_type": "batch_receipt",
            "batch_code": "LOT-LATE",
            "expiration_date": exp_late,
        },
    )
    assert r2.status_code == 201
    assert r2.json()["on_hand_qty"] == 25

    # Negative cycle-count adjustment (-12) must deplete LOT-EARLY (10) first, then 2 from LOT-LATE
    r3 = client.post(
        "/api/v1/inventory/movements",
        headers=headers,
        json={
            "store_id": store_id,
            "product_id": product_id,
            "quantity_delta": -12,
            "movement_type": "cycle_count",
            "notes": "Damaged units write-off",
        },
    )
    assert r3.status_code == 201
    assert r3.json()["on_hand_qty"] == 13

    inv = client.get(f"/api/v1/inventory?store_id={store_id}", headers=headers).json()
    row = next(i for i in inv["items"] if i["product_id"] == product_id)
    assert row["on_hand_qty"] == 13
    assert len(row["batches"]) == 1
    assert row["batches"][0]["batch_code"] == "LOT-LATE"
    assert row["batches"][0]["quantity_remaining"] == 13

    # Verify PATCH /products returns real inventory totals and updated category
    upd = client.patch(
        f"/api/v1/products/{product_id}",
        headers=headers,
        json={"name": "Fresh Milk 1L Organic", "category_code": "ORGANIC"},
    )
    assert upd.status_code == 200
    assert upd.json()["total_on_hand"] == 13
    assert upd.json()["category_name"] == "Organic"


def test_org_user_rbac_update_and_llm_config_and_notifications(client):
    headers = _demo_headers(client)

    # Cannot demote or deactivate the sole org_admin
    users = client.get("/api/v1/organizations/users", headers=headers).json()
    admin_users = [u for u in users if u["role"] == "org_admin"]
    assert len(admin_users) == 1
    admin_id = admin_users[0]["id"]

    bad_demote = client.patch(
        f"/api/v1/organizations/users/{admin_id}",
        headers=headers,
        json={"role": "analyst"},
    )
    assert bad_demote.status_code == 400

    # Create a staff user and update role/status
    u2 = client.post(
        "/api/v1/organizations/users",
        headers=headers,
        json={
            "email": "staff2@example.com",
            "full_name": "Staff Two",
            "password": "StrongPassword123!",
            "role": "inventory_staff",
        },
    )
    assert u2.status_code == 201
    u2_id = u2.json()["id"]

    patched = client.patch(
        f"/api/v1/organizations/users/{u2_id}",
        headers=headers,
        json={"role": "store_manager", "is_active": False},
    )
    assert patched.status_code == 200
    assert patched.json()["role"] == "store_manager"
    assert patched.json()["is_active"] is False

    # Configure and test LLM config (deterministic none mode + unreachable local ollama fallback)
    cfg_save = client.put(
        "/api/v1/organizations/llm-config",
        headers=headers,
        json={"provider": "none", "base_url": "http://localhost:11434/v1", "model": "qwen2.5:7b"},
    )
    assert cfg_save.status_code == 200
    assert cfg_save.json()["provider"] == "none"

    cfg_test = client.post(
        "/api/v1/organizations/llm-config/test",
        headers=headers,
        json={"provider": "none", "base_url": "http://localhost:11434/v1", "model": "qwen2.5:7b"},
    )
    assert cfg_test.status_code == 200
    assert cfg_test.json()["ok"] is True

    # Notifications read-all
    read_all = client.post("/api/v1/notifications/read-all", headers=headers)
    assert read_all.status_code == 200
    assert "marked_read" in read_all.json()
