# ADR-002: Database Strategy (PostgreSQL Primary + SQLite Local Fallback + Decimal Money)

- **Status:** Accepted
- **Date:** 2026-12-09

## Context
Production deployments require PostgreSQL with strict foreign keys, ACID transactions, and JSONB indexing, while local evaluation and automated CI tests need fast zero-configuration startup even if Docker is stopped.

## Decision
Use SQLAlchemy 2.0 ORM with Alembic migrations, storing monetary amounts in `Numeric(14, 2)` / `Decimal` and timestamps in UTC (`UTCDateTime` TypeDecorator). Provide `JSONBCompat` (`JSON().with_variant(JSONB(), "postgresql")`) and enable `PRAGMA foreign_keys=ON` on SQLite so PostgreSQL 16 is used in Docker/production and SQLite works identically for local dev/testing.

## Consequences
- **Positive:** Zero-friction local verification and CI without external DB setup; full PostgreSQL compatibility via Alembic.
- **Negative:** Must avoid PostgreSQL-only raw SQL in core queries; enforced by testing against SQLAlchemy constructs.
