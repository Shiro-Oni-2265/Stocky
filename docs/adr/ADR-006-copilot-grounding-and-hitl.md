# ADR-006: AI Copilot Grounding, Provider Abstraction, and HITL Approval

- **Status:** Accepted
- **Date:** 2026-12-09

## Context
An enterprise inventory copilot must never hallucinate forecasts or order quantities, must resist prompt injection from imported product text, must work without a paid LLM API, and must never finalize purchase orders autonomously.

## Decision
Implement a provider-independent adapter (`OllamaProvider`, `OpenAICompatibleProvider`, `DeterministicFallbackProvider`) driving 13 strict Pydantic-validated, tenant-scoped, RBAC-checked tools. Database/user text is passed in untrusted data blocks, arbitrary SQL/shell/FS tools do not exist, and `create_purchase_order_draft` enters a `pending_approval` HITL state requiring explicit authorized user confirmation.

## Consequences
- **Positive:** 100% functional offline/zero-key demo mode; verifiable tool evidence attached to every answer; strong security posture.
- **Negative:** Deterministic fallback relies on structured intent/entity parsing rather than free-form prose synthesis when no LLM is connected.
