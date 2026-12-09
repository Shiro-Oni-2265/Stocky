import time
import xmlrpc.client
from typing import Any

from packages.erp_integration.base import ERPAdapter


class OdooXMLRPCAdapter(ERPAdapter):
    """Official Odoo External API adapter using XML-RPC (`/xmlrpc/2/common` and `/xmlrpc/2/object`).

    Compatible with Odoo 14–18 standard editions exposing `product.product`, `res.partner`,
    `stock.quant`, `sale.order.line`, and `purchase.order`.
    """

    def __init__(self, url: str, db: str, username: str, api_key: str, max_retries: int = 2):
        self.url = url.rstrip("/")
        self.db = db
        self.username = username
        self.api_key = api_key
        self.max_retries = max_retries
        self._uid: int | None = None

    def _authenticate(self) -> int:
        if self._uid is not None:
            return self._uid
        common = xmlrpc.client.ServerProxy(f"{self.url}/xmlrpc/2/common", allow_none=True)
        uid = common.authenticate(self.db, self.username, self.api_key, {})
        if not uid:
            raise ConnectionError("Odoo XML-RPC authentication failed.")
        self._uid = int(uid)
        return self._uid

    def _execute(self, model: str, method: str, args: list, kwargs: dict | None = None) -> Any:
        last_err: Exception | None = None
        for attempt in range(self.max_retries + 1):
            try:
                uid = self._authenticate()
                models = xmlrpc.client.ServerProxy(f"{self.url}/xmlrpc/2/object", allow_none=True)
                return models.execute_kw(self.db, uid, self.api_key, model, method, args, kwargs or {})
            except Exception as exc:
                last_err = exc
                if attempt < self.max_retries:
                    time.sleep(0.3 * (attempt + 1))
        raise RuntimeError(f"Odoo XML-RPC call {model}.{method} failed: {last_err}")

    def test_connection(self) -> dict[str, Any]:
        common = xmlrpc.client.ServerProxy(f"{self.url}/xmlrpc/2/common", allow_none=True)
        version = common.version()
        uid = self._authenticate()
        return {
            "connected": True,
            "is_mock": False,
            "uid": uid,
            "server_version": version.get("server_version") if isinstance(version, dict) else str(version),
        }

    def fetch_products(self, limit: int = 100) -> list[dict[str, Any]]:
        return self._execute(
            "product.product",
            "search_read",
            [[["sale_ok", "=", True]]],
            {"fields": ["id", "default_code", "name", "list_price", "standard_price"], "limit": limit},
        )

    def fetch_suppliers(self, limit: int = 100) -> list[dict[str, Any]]:
        return self._execute(
            "res.partner",
            "search_read",
            [[["supplier_rank", ">", 0]]],
            {"fields": ["id", "name", "email", "phone"], "limit": limit},
        )

    def fetch_inventory(self, limit: int = 200) -> list[dict[str, Any]]:
        return self._execute(
            "stock.quant",
            "search_read",
            [[["location_id.usage", "=", "internal"]]],
            {"fields": ["id", "product_id", "quantity", "reserved_quantity"], "limit": limit},
        )

    def fetch_sales(self, limit: int = 500) -> list[dict[str, Any]]:
        return self._execute(
            "sale.order.line",
            "search_read",
            [[]],
            {"fields": ["id", "product_id", "product_uom_qty", "price_unit", "create_date"], "limit": limit},
        )

    def export_purchase_order_draft(self, po_payload: dict[str, Any], dry_run: bool = True) -> dict[str, Any]:
        if dry_run:
            return {"dry_run": True, "would_create": po_payload, "external_id": None}
        po_id = self._execute(
            "purchase.order",
            "create",
            [
                {
                    "partner_id": po_payload["external_supplier_id"],
                    "origin": po_payload["po_number"],
                    "order_line": [
                        (0, 0, {"product_id": line["external_product_id"], "product_qty": line["ordered_qty"], "price_unit": line["unit_cost"]})
                        for line in po_payload.get("items", [])
                    ],
                }
            ],
        )
        return {"dry_run": False, "external_id": po_id, "state": "draft"}
