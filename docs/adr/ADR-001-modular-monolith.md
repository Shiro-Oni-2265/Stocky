# ADR-001: Modular Monolith Architecture

- **Status:** Accepted
- **Date:** 2026-12-09

## Context
Stocky requires tight coordination across data ingestion, ML forecasting, anomaly detection, mathematical optimization, digital twin simulation, purchasing workflows, and an AI Copilot while remaining runnable on an ordinary laptop without distributed operational overhead.

## Decision
Build Stocky as a **Modular Monolith** under `apps/api`, `apps/web`, `workers`, and cleanly decoupled `packages/*` libraries (`domain`, `data_pipeline`, `forecasting`, `anomaly_detection`, `inventory`, `optimization`, `simulation`, `ai_agent`, `erp_integration`).

## Consequences
- **Positive:** Single-command local setup, shared domain types/schemas, transactional ACID consistency for PO receiving and inventory movements, zero inter-service RPC latency.
- **Negative:** Heavy ML training or large simulations can contend with API threads if run synchronously; mitigated via the `workers` background job abstraction (Celery + Redis in Docker, thread worker locally).
