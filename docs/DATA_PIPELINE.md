# Data Pipeline Documentation

## 1. Ingestion Architecture

```mermaid
flowchart TD
    Upload["CSV / XLSX Upload (<=15 MB)"] --> Hash["SHA-256 Deduplication Check"]
    Hash -->|Already Imported| ReturnExisting["Return Existing ImportJob"]
    Hash -->|New Content| Parse["Tabular Parser (csv / openpyxl)"]
    Parse --> Validate["Pydantic Row Schema Validation"]
    Validate -->|Valid Rows| Upsert["Idempotent Tenant-Scoped Upsert"]
    Validate -->|Invalid Rows| ErrorLog["Row-Level Error Report (errors_json)"]
    Upsert --> Audit["AuditLog + ImportJob Summary"]
    ErrorLog --> Audit
```

## 2. Supported Datasets & Rules
- `suppliers`: Upserted by `(organization_id, code)`.
- `products`: Upserted by `(organization_id, sku)`, auto-creating missing category codes.
- `sales`: Upserted by `(organization_id, store_id, product_id, sales_date)`; computes exact `Decimal` revenue.
- `inventory`: Updates `InventorySnapshot`, records `InventoryMovement` delta, and optionally upserts `InventoryBatch` with FEFO expiration date.
- `promotions` & `purchase_orders`: Validated date intervals, positive quantities, and `Decimal` unit costs.

## 3. File Security & Integrity
- Rejects non-`.csv`/`.xlsx` extensions and payloads exceeding 15 MB.
- In-file duplicate keys are counted as `skipped_rows` rather than failing the entire batch.
