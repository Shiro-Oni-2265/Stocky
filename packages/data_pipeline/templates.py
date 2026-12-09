import csv
import io
from pathlib import Path

TEMPLATES: dict[str, tuple[list[str], list[list[str]]]] = {
    "products": (
        [
            "sku",
            "name",
            "category_code",
            "supplier_code",
            "selling_price",
            "purchasing_cost",
            "lead_time_days",
            "min_order_qty",
            "order_pack_size",
            "reorder_threshold",
            "storage_requirement",
            "is_perishable",
            "shelf_life_days",
        ],
        [
            [
                "SKU-BEV-001",
                "Tra Xanh Khong Do 500ml",
                "BEV",
                "SUP-VN-01",
                "12000",
                "8200",
                "3",
                "24",
                "24",
                "48",
                "ambient",
                "false",
                "365",
            ],
            [
                "SKU-DAIRY-001",
                "Sua Tuoi Tiet Trung 1L",
                "DAIRY",
                "SUP-VN-02",
                "38000",
                "28500",
                "2",
                "12",
                "12",
                "24",
                "chilled",
                "true",
                "14",
            ],
        ],
    ),
    "sales": (
        [
            "store_code",
            "sku",
            "sales_date",
            "quantity",
            "unit_price",
            "on_promotion",
            "was_stockout",
        ],
        [
            ["HCM-Q1", "SKU-BEV-001", "2026-11-01", "18", "12000", "false", "false"],
            ["HCM-Q1", "SKU-DAIRY-001", "2026-11-01", "9", "38000", "true", "false"],
        ],
    ),
    "inventory": (
        [
            "store_code",
            "sku",
            "on_hand_qty",
            "reserved_qty",
            "incoming_qty",
            "batch_code",
            "expiration_date",
        ],
        [
            ["HCM-Q1", "SKU-BEV-001", "72", "4", "24", "", ""],
            ["HCM-Q1", "SKU-DAIRY-001", "16", "0", "0", "B-20261201", "2026-12-18"],
        ],
    ),
    "suppliers": (
        [
            "code",
            "name",
            "contact_email",
            "phone",
            "default_lead_time_days",
            "reliability_score",
            "min_order_value",
        ],
        [
            ["SUP-VN-01", "Saigon Beverage Distributors", "orders@saigonbev.example", "+84-28-3800-1111", "3", "0.96", "1000000"],
            ["SUP-VN-02", "Vinamilk Cold Chain", "supply@dairy.example", "+84-28-3800-2222", "2", "0.98", "800000"],
        ],
    ),
    "promotions": (
        ["name", "store_code", "sku", "discount_pct", "start_date", "end_date"],
        [
            ["Weekend Beverage Promo", "HCM-Q1", "SKU-BEV-001", "15.0", "2026-12-01", "2026-12-07"],
        ],
    ),
    "purchase_orders": (
        ["po_number", "store_code", "supplier_code", "sku", "ordered_qty", "unit_cost", "status"],
        [
            ["PO-2026-0001", "HCM-Q1", "SUP-VN-01", "SKU-BEV-001", "48", "8200", "ordered"],
        ],
    ),
}


def generate_template_csv(dataset_type: str) -> str:
    if dataset_type not in TEMPLATES:
        raise ValueError(f"Unsupported dataset type: {dataset_type}")
    headers, rows = TEMPLATES[dataset_type]
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(headers)
    writer.writerows(rows)
    return buf.getvalue()


def export_all_templates(target_dir: str | Path = "datasets/templates") -> list[Path]:
    out = Path(target_dir)
    out.mkdir(parents=True, exist_ok=True)
    paths: list[Path] = []
    for dtype in TEMPLATES:
        p = out / f"{dtype}_template.csv"
        p.write_text(generate_template_csv(dtype), encoding="utf-8")
        paths.append(p)
    return paths
