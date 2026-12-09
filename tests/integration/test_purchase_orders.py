def test_purchase_order_full_lifecycle_idempotency_and_rbac(client):
    # Login as seeded demo org admin & staff & analyst
    admin_res = client.post("/api/v1/auth/demo-login", json={"role": "org_admin"}).json()
    staff_res = client.post("/api/v1/auth/demo-login", json={"role": "inventory_staff"}).json()
    analyst_res = client.post("/api/v1/auth/demo-login", json={"role": "analyst"}).json()

    hdr_admin = {"Authorization": f"Bearer {admin_res['access_token']}"}
    hdr_staff = {"Authorization": f"Bearer {staff_res['access_token']}"}
    hdr_analyst = {"Authorization": f"Bearer {analyst_res['access_token']}"}

    stores = client.get("/api/v1/stores", headers=hdr_admin).json()
    prods = client.get("/api/v1/products?page_size=5", headers=hdr_admin).json()["items"]
    store_id = stores[0]["id"]
    prod = prods[0]

    # Staff creates draft PO
    po_res = client.post(
        "/api/v1/purchase-orders",
        headers=hdr_staff,
        json={
            "store_id": store_id,
            "supplier_id": prod["supplier_id"],
            "notes": "Test replenishment PO",
            "items": [{"product_id": prod["id"], "ordered_qty": 24}],
        },
    )
    assert po_res.status_code == 201, po_res.text
    po_id = po_res.json()["id"]

    # Staff and Analyst cannot approve PO
    assert (
        client.post(f"/api/v1/purchase-orders/{po_id}/status", headers=hdr_staff, json={"status": "approved"}).status_code
        == 403
    )
    assert (
        client.post(f"/api/v1/purchase-orders/{po_id}/status", headers=hdr_analyst, json={"status": "approved"}).status_code
        == 403
    )

    # Admin approves and marks ordered
    assert client.post(f"/api/v1/purchase-orders/{po_id}/status", headers=hdr_admin, json={"status": "approved"}).status_code == 200
    assert client.post(f"/api/v1/purchase-orders/{po_id}/status", headers=hdr_admin, json={"status": "ordered"}).status_code == 200

    # Check stock before receiving
    inv_before = client.get(f"/api/v1/inventory?store_id={store_id}", headers=hdr_admin).json()["items"]
    snap_before = next(i for i in inv_before if i["product_id"] == prod["id"])

    # Partial receipt (10 units) with idempotency key
    rec1 = client.post(
        f"/api/v1/purchase-orders/{po_id}/receive",
        headers=hdr_staff,
        json={"idempotency_key": "rcv-key-001", "lines": [{"product_id": prod["id"], "received_qty": 10}]},
    )
    assert rec1.status_code == 200
    assert rec1.json()["idempotent_replay"] is False
    assert rec1.json()["purchase_order"]["status"] == "partially_received"

    # Duplicate replay with same idempotency_key does not double-add inventory
    rec1_dup = client.post(
        f"/api/v1/purchase-orders/{po_id}/receive",
        headers=hdr_staff,
        json={"idempotency_key": "rcv-key-001", "lines": [{"product_id": prod["id"], "received_qty": 10}]},
    )
    assert rec1_dup.status_code == 200
    assert rec1_dup.json()["idempotent_replay"] is True

    # Final receipt (14 units)
    rec2 = client.post(
        f"/api/v1/purchase-orders/{po_id}/receive",
        headers=hdr_staff,
        json={"idempotency_key": "rcv-key-002", "lines": [{"product_id": prod["id"], "received_qty": 14}]},
    )
    assert rec2.status_code == 200
    assert rec2.json()["purchase_order"]["status"] == "received"

    # A lost HTTP response can cause retry after the PO has fully closed.
    final_retry = client.post(
        f"/api/v1/purchase-orders/{po_id}/receive",
        headers=hdr_staff,
        json={"idempotency_key": "rcv-key-002", "lines": [{"product_id": prod["id"], "received_qty": 14}]},
    )
    assert final_retry.status_code == 200, final_retry.text
    assert final_retry.json()["idempotent_replay"] is True

    inv_after = client.get(f"/api/v1/inventory?store_id={store_id}", headers=hdr_admin).json()["items"]
    snap_after = next(i for i in inv_after if i["product_id"] == prod["id"])
    assert snap_after["on_hand_qty"] == snap_before["on_hand_qty"] + 24
    assert snap_after["incoming_qty"] == snap_before["incoming_qty"] - 24


def test_po_rejects_foreign_tenant_supplier(client, db_session):
    from packages.domain.models import Organization, Supplier

    login = client.post("/api/v1/auth/demo-login", json={"role": "org_admin"}).json()
    headers = {"Authorization": f"Bearer {login['access_token']}"}
    store = client.get("/api/v1/stores", headers=headers).json()[0]
    prod = client.get("/api/v1/products?page_size=1", headers=headers).json()["items"][0]
    foreign = Organization(name="Private org", slug="foreign-po-supplier")
    db_session.add(foreign)
    db_session.flush()
    supplier = Supplier(organization_id=foreign.id, code="PRIVATE", name="Private supplier")
    db_session.add(supplier)
    db_session.commit()
    result = client.post(
        "/api/v1/purchase-orders", headers=headers,
        json={"store_id": store["id"], "supplier_id": supplier.id,
              "items": [{"product_id": prod["id"], "ordered_qty": 1}]},
    )
    assert result.status_code == 404, result.text
