import io

import openpyxl


def _register_org(client, email: str, org_name: str):
    r = client.post(
        "/api/v1/auth/register",
        json={
            "organization_name": org_name,
            "business_type": "grocery",
            "full_name": f"Owner {org_name}",
            "email": email,
            "password": "Password123!",
            "preferred_locale": "vi",
            "store_name": "Main Store",
        },
    )
    assert r.status_code == 201, r.text
    return r.json()


def test_csv_and_xlsx_import_validation_and_idempotency(client):
    auth = _register_org(client, "import@org.com", "Import Org")
    headers = {"Authorization": f"Bearer {auth['access_token']}"}

    # Download template
    tpl = client.get("/api/v1/imports/templates/products", headers=headers)
    assert tpl.status_code == 200
    assert "sku,name,category_code" in tpl.text

    # Upload CSV with 1 valid row and 1 invalid row (negative price)
    csv_body = (
        b"sku,name,category_code,selling_price,purchasing_cost,lead_time_days,min_order_qty,order_pack_size\n"
        b"SKU-001,Nuoc Suoi 500ml,BEV,10000,6000,2,12,12\n"
        b"SKU-BAD,Bad Price,BEV,-500,200,2,1,1\n"
    )

    up1 = client.post(
        "/api/v1/imports/upload",
        headers=headers,
        data={"dataset_type": "products"},
        files={"file": ("products.csv", csv_body, "text/csv")},
    )
    assert up1.status_code == 200, up1.text
    res1 = up1.json()
    assert res1["inserted_rows"] == 1
    assert res1["error_count"] == 1
    assert res1["status"] == "partial"

    # Re-uploading exact same file is idempotent (returns existing job, does not duplicate)
    up2 = client.post(
        "/api/v1/imports/upload",
        headers=headers,
        data={"dataset_type": "products"},
        files={"file": ("products.csv", csv_body, "text/csv")},
    )
    assert up2.status_code == 200
    assert up2.json()["id"] == res1["id"]

    # Upload valid XLSX suppliers
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(["code", "name", "default_lead_time_days", "reliability_score", "min_order_value"])
    ws.append(["SUP-01", "Vietnam Supplier", 3, 0.96, 500000])
    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)

    up_xlsx = client.post(
        "/api/v1/imports/upload",
        headers=headers,
        data={"dataset_type": "suppliers"},
        files={"file": ("suppliers.xlsx", buf.getvalue(), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    )
    assert up_xlsx.status_code == 200
    assert up_xlsx.json()["inserted_rows"] == 1


def test_multi_tenant_isolation_and_demo_seed(client):
    org_a = _register_org(client, "orga@example.com", "Org Alpha")
    org_b = _register_org(client, "orgb@example.com", "Org Beta")
    hdr_a = {"Authorization": f"Bearer {org_a['access_token']}"}
    hdr_b = {"Authorization": f"Bearer {org_b['access_token']}"}

    # Org A seeds demo data
    seed_res = client.post("/api/v1/imports/demo-seed?seed=42&history_days=60", headers=hdr_a)
    assert seed_res.status_code == 200
    assert seed_res.json()["products"] == 36

    prods_a = client.get("/api/v1/products?page_size=50", headers=hdr_a).json()
    assert prods_a["total"] == 36
    pid_a = prods_a["items"][0]["id"]

    # Org B sees 0 products and cannot read or modify Org A's product
    prods_b = client.get("/api/v1/products", headers=hdr_b).json()
    assert prods_b["total"] == 0

    cross_read = client.get(f"/api/v1/products/{pid_a}", headers=hdr_b)
    assert cross_read.status_code == 404

    cross_del = client.delete(f"/api/v1/products/{pid_a}", headers=hdr_b)
    assert cross_del.status_code == 404
