# Stocky Live Demo Script

## Purchase Order Workflow Sequence

```mermaid
sequenceDiagram
    participant User
    participant API as FastAPI + OR-Tools
    participant DB as Database
    User->>API: POST /optimization/run (5,000,000 VND)
    API-->>User: Validated Plan + Recommendations
    User->>API: POST /purchase-orders/from-optimization
    API->>DB: Create Draft PO (status=draft)
    User->>API: POST /purchase-orders/{id}/status (approved -> ordered)
    API->>DB: Increment incoming_qty + AuditLog
    User->>API: POST /purchase-orders/{id}/receive (idempotency_key)
    API->>DB: Atomic on_hand += qty, incoming -= qty, InventoryMovement
```

## Step-by-Step Walkthrough (5 Minutes)
1. **Sign In (`/login`):** Click **Quick Demo Access (Org Admin)** and toggle `VI` / `EN` or Light/Dark mode.
2. **Executive Dashboard (`/`):** Show real computed KPIs, observed 30d revenue, 14d P10–P90 forecast band, stockout risks, and synthetic demo badge.
3. **Demand Forecasting (`/forecasting`):** Switch between 7d / 14d / 28d horizons, inspect LightGBM vs Naive/Seasonal Naive/MA backtest table and gain feature importance.
4. **Anomaly Center (`/anomalies`):** Inspect flagged demand spikes/drops with expected bounds and acknowledge/resolve an alert.
5. **Purchasing Intelligence (`/purchasing`):** Run OR-Tools MILP with `5,000,000 VND`, inspect the independent constraint validation badge (`PASS`), and click **Create Draft Purchase Orders**.
6. **Digital Twin Simulator (`/simulator`) & AI Copilot (`/copilot`):** Compare all 5 replenishment policies and ask Stocky AI Copilot to propose a draft PO with HITL approval.
7. **Purchase Orders (`/purchase-orders`):** Approve, mark ordered, and receive delivery, then verify updated stock on `/inventory`.
