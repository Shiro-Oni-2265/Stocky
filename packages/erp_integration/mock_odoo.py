from typing import Any

from packages.erp_integration.base import ERPAdapter


class MockOdooAdapter(ERPAdapter):
    """Clearly labeled offline Mock Odoo Adapter for contract testing and dry-run demos."""

    def test_connection(self) -> dict[str, Any]:
        return {
            "connected": True,
            "is_mock": True,
            "server_version": "MockOdoo 17.0 (offline contract simulator)",
            "note": "Simulated ERP response — no live Odoo server configured.",
        }

    def fetch_products(self, limit: int = 100) -> list[dict[str, Any]]:
        return [
            {
                "id": 1001,
                "default_code": "ODOO-DEMO-001",
                "name": "Odoo Synced Mineral Water 500ml",
                "list_price": 10000.0,
                "standard_price": 6500.0,
            }
        ][:limit]

    def fetch_suppliers(self, limit: int = 100) -> list[dict[str, Any]]:
        return [
            {
                "id": 501,
                "name": "Odoo Demo Beverage Partner",
                "email": "partner@odoo.example",
                "phone": "+84-28-3999-0000",
            }
        ][:limit]

    def fetch_inventory(self, limit: int = 200) -> list[dict[str, Any]]:
        return [{"id": 9001, "product_id": [1001, "ODOO-DEMO-001"], "quantity": 48.0, "reserved_quantity": 4.0}][:limit]

    def fetch_sales(self, limit: int = 500) -> list[dict[str, Any]]:
        return [{"id": 7001, "product_id": [1001, "ODOO-DEMO-001"], "product_uom_qty": 12.0, "price_unit": 10000.0}][:limit]

    def export_purchase_order_draft(self, po_payload: dict[str, Any], dry_run: bool = True) -> dict[str, Any]:
        return {
            "dry_run": dry_run,
            "is_mock": True,
            "external_id": None if dry_run else f"MOCK-ODOO-{po_payload.get('po_number', 'PO')}",
            "payload": po_payload,
        }
