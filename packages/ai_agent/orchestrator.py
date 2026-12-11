import time
from typing import Any

from sqlalchemy import update
from sqlalchemy.orm import Session

from apps.api.deps import CurrentUser
from packages.ai_agent.providers import (
    DeterministicFallbackProvider,
    LLMProvider,
    OpenAICompatibleProvider,
)
from packages.ai_agent.tools import TOOL_REGISTRY, execute_validated_tool
from packages.domain.audit import record_audit_log
from packages.domain.config import get_settings
from packages.domain.db import utc_now
from packages.domain.models import (
    AgentExecution,
    CopilotConversation,
    CopilotMessage,
    Organization,
)
from packages.domain.security import UserRole
from packages.inventory.purchasing import create_draft_purchase_order


def _resolve_provider(override_provider: str | None = None, org_llm_cfg: dict[str, Any] | None = None) -> LLMProvider:
    settings = get_settings()
    cfg = org_llm_cfg or {}
    prov = override_provider or cfg.get("provider") or settings.llm_provider
    base_url = cfg.get("base_url") or settings.llm_base_url
    model = cfg.get("model") or settings.llm_model
    api_key = cfg.get("api_key") or settings.llm_api_key
    if prov == "ollama":
        return OpenAICompatibleProvider(
            base_url=base_url,
            api_key=api_key or "ollama",
            model=model,
            provider_label="ollama",
        )
    if prov == "openai" and api_key:
        return OpenAICompatibleProvider(
            base_url=base_url,
            api_key=api_key,
            model=model,
            provider_label="openai",
        )
    return DeterministicFallbackProvider()


def run_copilot_turn(
    db: Session,
    user: CurrentUser,
    message: str,
    conversation_id: str | None = None,
    locale: str = "vi",
    provider_override: str | None = None,
) -> dict[str, Any]:
    """Executes one structured AI Copilot turn with tool validation, audit logging, and HITL gating."""
    if conversation_id:
        conv = db.get(CopilotConversation, conversation_id)
        if not conv or conv.organization_id != user.organization_id or conv.user_id != user.id:
            raise ValueError("Conversation not found.")
    else:
        conv = CopilotConversation(
            organization_id=user.organization_id,
            user_id=user.id,
            title=message.strip()[:80] or "Stocky Copilot",
        )
        db.add(conv)
        db.flush()

    db.add(CopilotMessage(conversation_id=conv.id, role="user", content=message))
    db.flush()

    org = db.get(Organization, user.organization_id)
    org_llm_cfg = ((org.settings_json or {}).get("llm") or {}) if org else {}
    provider = _resolve_provider(provider_override, org_llm_cfg=org_llm_cfg)
    fallback = DeterministicFallbackProvider()
    tool_schemas = [
        {
            "name": s.name,
            "description": s.description,
            "parameters": s.schema.model_json_schema(),
        }
        for s in TOOL_REGISTRY.values()
    ]

    history: list[dict[str, str]] = []
    tool_results: list[dict[str, Any]] = []
    executed_log: list[dict[str, Any]] = []
    pending_approval_payload: dict[str, Any] | None = None

    max_tool_calls = 6
    final_answer = ""

    for _step in range(3):
        try:
            decision = provider.generate_plan_or_reply(
                user_message=message,
                history=history,
                tool_schemas=tool_schemas,
                tool_results=tool_results,
                locale=locale,
            )
        except Exception:
            # Graceful provider fallback when external LLM API is unreachable
            provider = fallback
            decision = fallback.generate_plan_or_reply(
                user_message=message,
                history=history,
                tool_schemas=tool_schemas,
                tool_results=tool_results,
                locale=locale,
            )

        if decision["type"] == "final":
            final_answer = decision["content"]
            break

        calls = decision.get("calls", [])[: max_tool_calls - len(executed_log)]
        if not calls:
            break

        for call in calls:
            tname = call.get("tool", "")
            targs = call.get("args") or {}
            t0 = time.perf_counter()
            status_val = "completed"
            err_msg = None
            requires_approval = False
            out: dict[str, Any] = {}

            try:
                out, requires_approval = execute_validated_tool(db, user, tname, targs)
                if out.get("error"):
                    status_val = "failed"
                    err_msg = str(out["error"])
                elif requires_approval and out.get("pending_approval"):
                    status_val = "pending_approval"
            except PermissionError as exc:
                status_val = "unauthorized"
                err_msg = str(exc)
                out = {"error": err_msg}
            except Exception as exc:
                status_val = "failed"
                err_msg = str(exc)
                out = {"error": err_msg}

            dur_ms = round((time.perf_counter() - t0) * 1000.0, 2)
            exec_rec = AgentExecution(
                organization_id=user.organization_id,
                conversation_id=conv.id,
                user_id=user.id,
                provider_used=provider.name,
                tool_name=tname,
                tool_input_json=targs,
                tool_output_json=out,
                status=status_val,
                requires_approval=requires_approval,
                duration_ms=dur_ms,
                error_message=err_msg,
            )
            db.add(exec_rec)
            db.flush()

            if status_val == "pending_approval":
                pending_approval_payload = {
                    "execution_id": exec_rec.id,
                    "tool_name": tname,
                    "proposal": out,
                }

            tool_results.append({"tool": tname, "status": status_val, "output": out})
            executed_log.append(
                {
                    "execution_id": exec_rec.id,
                    "tool": tname,
                    "status": status_val,
                    "duration_ms": dur_ms,
                    "requires_approval": requires_approval,
                }
            )

    if not final_answer:
        final_answer = fallback.generate_plan_or_reply(
            user_message=message,
            history=history,
            tool_schemas=tool_schemas,
            tool_results=tool_results,
            locale=locale,
        )["content"]

    assistant_msg = CopilotMessage(
        conversation_id=conv.id,
        role="assistant",
        content=final_answer,
        evidence_json=tool_results,
        tool_calls_json=executed_log,
        pending_approval_json=pending_approval_payload,
    )
    db.add(assistant_msg)
    db.commit()
    db.refresh(assistant_msg)

    return {
        "conversation_id": conv.id,
        "message_id": assistant_msg.id,
        "provider_used": provider.name,
        "content": final_answer,
        "tool_calls": executed_log,
        "evidence": tool_results,
        "pending_approval": pending_approval_payload,
    }


def resolve_copilot_approval(
    db: Session,
    user: CurrentUser,
    execution_id: str,
    approve: bool,
) -> dict[str, Any]:
    if user.role not in (UserRole.ORG_ADMIN.value, UserRole.STORE_MANAGER.value, UserRole.INVENTORY_STAFF.value):
        raise PermissionError("Insufficient permissions to approve or reject Copilot actions.")

    exec_rec = db.get(AgentExecution, execution_id)
    if (
        not exec_rec
        or exec_rec.organization_id != user.organization_id
        or exec_rec.user_id != user.id
    ):
        raise ValueError("Agent execution not found.")
    conv = db.get(CopilotConversation, exec_rec.conversation_id) if exec_rec.conversation_id else None
    if not conv or conv.organization_id != user.organization_id or conv.user_id != user.id:
        raise ValueError("Agent execution not found.")
    if exec_rec.status != "pending_approval":
        raise ValueError(f"Execution is already in status '{exec_rec.status}'.")
    proposal = exec_rec.tool_output_json or {}
    if (
        exec_rec.tool_name != "create_purchase_order_draft"
        or not exec_rec.requires_approval
        or proposal.get("pending_approval") is not True
        or proposal.get("error")
    ):
        raise ValueError("Execution is not an approvable purchase order proposal.")

    if approve:
        validated, requires_approval = execute_validated_tool(
            db, user, exec_rec.tool_name, exec_rec.tool_input_json
        )
        if not requires_approval or validated != proposal:
            raise ValueError("Purchase order proposal has changed; request a new proposal before approval.")

    # Claim the pending execution in the same transaction as the PO and audit.
    # A competing or stale request must not consume the same approval twice.
    claimed = db.execute(
        update(AgentExecution)
        .where(
            AgentExecution.id == execution_id,
            AgentExecution.organization_id == user.organization_id,
            AgentExecution.user_id == user.id,
            AgentExecution.status == "pending_approval",
        )
        .values(status="processing")
        .execution_options(synchronize_session=False)
    )
    if claimed.rowcount != 1:
        raise ValueError("Execution is no longer pending approval.")

    if not approve:
        exec_rec.status = "rejected"
        exec_rec.approved_by = user.id
        exec_rec.approved_at = utc_now()
        record_audit_log(
            db,
            organization_id=user.organization_id,
            user_id=user.id,
            action="copilot.action_rejected",
            entity_type="agent_execution",
            entity_id=exec_rec.id,
        )
        db.commit()
        return {"execution_id": exec_rec.id, "status": "rejected", "purchase_order_id": None}

    po = create_draft_purchase_order(
        db=db,
        organization_id=user.organization_id,
        store_id=proposal["store_id"],
        supplier_id=proposal.get("supplier_id"),
        items_payload=[
            {"product_id": it["product_id"], "ordered_qty": it["ordered_qty"]}
            for it in proposal.get("items", [])
        ],
        user_id=user.id,
        notes=proposal.get("notes"),
        commit=False,
    )
    exec_rec.status = "approved"
    exec_rec.approved_by = user.id
    exec_rec.approved_at = utc_now()
    record_audit_log(
        db,
        organization_id=user.organization_id,
        user_id=user.id,
        action="copilot.action_approved",
        entity_type="agent_execution",
        entity_id=exec_rec.id,
        details={"po_id": po.id, "po_number": po.po_number},
    )
    db.commit()
    return {
        "execution_id": exec_rec.id,
        "status": "approved",
        "purchase_order_id": po.id,
        "po_number": po.po_number,
    }
