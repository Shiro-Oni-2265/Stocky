# Stocky AI Copilot Design

## 1. Agent Orchestration Workflow

```mermaid
flowchart TD
    User["User Query (VI / EN)"] --> Guard["Injection & Unsafe Request Filter"]
    Guard --> Provider{"LLMProvider (None / Ollama / OpenAI)"}
    Provider -->|Tool Calls| Validate["Pydantic + RBAC + Org Isolation Check"]
    Validate --> Exec["Execute Allowlisted Tool (max 6, timeout)"]
    Exec --> Audit["Persist AgentExecution Trace"]
    Audit -->|Requires Approval| HITL["Return pending_approval Card"]
    HITL -->|Authorized User Approves| CreatePO["Create Draft Purchase Order"]
    Audit -->|Read-Only| Reply["Grounded Response + Evidence"]
```

## 2. Security & Grounding Controls
- **Zero-API Resilience:** When `LLM_PROVIDER=none` or external endpoints fail, `DeterministicFallbackProvider` routes queries to the same 13 real DB-backed tools.
- **Prompt Injection Defense:** Product descriptions and DB strings are truncated and wrapped as `<untrusted_data>`; arbitrary SQL, shell, and filesystem tools do not exist.
- **HITL Enforcement:** `create_purchase_order_draft` never creates an approved or finalized PO directly; it stages a `pending_approval` execution requiring explicit authorized confirmation (`org_admin`, `store_manager`, or `inventory_staff`).
