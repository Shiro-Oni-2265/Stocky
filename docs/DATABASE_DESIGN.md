# Database Design: Stocky

## 1. Overview
Stocky uses a normalized relational schema managed by SQLAlchemy 2.0 ORM and Alembic migrations (`migrations/versions/`).
- **Production / Docker:** PostgreSQL 16 (`JSONB`, strict foreign keys).
- **Local Development / CI:** SQLite with `PRAGMA foreign_keys=ON` and `WAL` mode.
- **Monetary Precision:** All currency values (`selling_price`, `purchasing_cost`, `unit_price`, `revenue`, `budget_limit`, `total_amount`) use `Numeric(14, 2)` mapped to Python `Decimal`.
- **Timestamps:** All timestamps are normalized and persisted in UTC via `UTCDateTime`.

## 2. Entity Relationship Diagram

```mermaid
erDiagram
    ORGANIZATIONS ||--o{ USERS : employs
    ORGANIZATIONS ||--o{ STORES : operates
    ORGANIZATIONS ||--o{ PRODUCT_CATEGORIES : groups
    ORGANIZATIONS ||--o{ SUPPLIERS : sources_from
    ORGANIZATIONS ||--o{ PRODUCTS : owns
    PRODUCT_CATEGORIES ||--o{ PRODUCTS : classifies
    SUPPLIERS ||--o{ PRODUCTS : supplies
    STORES ||--o{ SALES_DAILY : records
    PRODUCTS ||--o{ SALES_DAILY : sold_in
    STORES ||--o{ INVENTORY_SNAPSHOTS : holds
    PRODUCTS ||--o{ INVENTORY_SNAPSHOTS : stocked_at
    STORES ||--o{ INVENTORY_BATCHES : stores
    PRODUCTS ||--o{ INVENTORY_BATCHES : tracked_in
    STORES ||--o{ PURCHASE_ORDERS : receives
    SUPPLIERS ||--o{ PURCHASE_ORDERS : fulfills
    PURCHASE_ORDERS ||--|{ PURCHASE_ORDER_ITEMS : contains
    PURCHASE_ORDERS ||--o{ PURCHASE_ORDER_RECEIPTS : logs_idempotent
    MODEL_VERSIONS ||--o{ FORECASTS : generates
    OPTIMIZATION_RUNS ||--o{ INVENTORY_RECOMMENDATIONS : outputs
    COPILOT_CONVERSATIONS ||--o{ COPILOT_MESSAGES : contains
    COPILOT_CONVERSATIONS ||--o{ AGENT_EXECUTIONS : audits
```

## 3. Core Indexing & Idempotency Constraints
- `uq_store_org_code`, `uq_product_org_sku`, `uq_supplier_org_code`: Enforce tenant-scoped business keys.
- `uq_sales_daily` (`organization_id`, `store_id`, `product_id`, `sales_date`): Prevents duplicate daily sales rows.
- `uq_import_org_type_hash`: Makes CSV/XLSX imports idempotent by SHA-256 content hash.
- `uq_po_receipt_idempotency`: Prevents duplicate inventory additions during PO receiving retries.
- `ix_notif_org_dedupe`: Supports cooldown-based notification deduplication.
