from abc import ABC, abstractmethod
from typing import Any


class ERPAdapter(ABC):
    """Standard ERP adapter contract for syncing master data, stock, sales, and exporting draft POs."""

    @abstractmethod
    def test_connection(self) -> dict[str, Any]:
        pass

    @abstractmethod
    def fetch_products(self, limit: int = 100) -> list[dict[str, Any]]:
        pass

    @abstractmethod
    def fetch_suppliers(self, limit: int = 100) -> list[dict[str, Any]]:
        pass

    @abstractmethod
    def fetch_inventory(self, limit: int = 200) -> list[dict[str, Any]]:
        pass

    @abstractmethod
    def fetch_sales(self, limit: int = 500) -> list[dict[str, Any]]:
        pass

    @abstractmethod
    def export_purchase_order_draft(self, po_payload: dict[str, Any], dry_run: bool = True) -> dict[str, Any]:
        pass
