from decimal import Decimal

import pytest
from pydantic import ValidationError
from sqlalchemy import func, select, update

from apps.api.deps import CurrentUser, get_current_user
from packages.ai_agent.orchestrator import resolve_copilot_approval, run_copilot_turn
from packages.ai_agent.providers import DeterministicFallbackProvider
from packages.ai_agent.tools import OptimizePlanInput, SimulateScenarioInput, execute_validated_tool
from packages.domain.models import (
    AgentExecution,
    CopilotConversation,
    CopilotMessage,
    Organization,
    Product,
    PurchaseOrder,
    Store,
    Supplier,
    User,
)


@pytest.fixture
def context(db_session, client):
    org = Organization(name="Boundary org", slug="boundary")
    db_session.add(org)
    db_session.flush()
    users = [User(organization_id=org.id, email=f"u{i}@test.local", full_name=f"User {i}",
                  password_hash="unused", role="org_admin") for i in range(2)]
    store = Store(organization_id=org.id, code="S1", name="Store")
    suppliers = [Supplier(organization_id=org.id, code=f"SUP{i}", name=f"Supplier {i}") for i in range(2)]
    db_session.add_all([*users, store, *suppliers])
    db_session.flush()
    products = [Product(organization_id=org.id, sku=f"SKU{i}", name=f"Item {i}",
                        supplier_id=supplier.id, purchasing_cost=Decimal("12.34"),
                        selling_price=Decimal("20")) for i, supplier in enumerate(suppliers)]
    db_session.add_all(products)
    db_session.flush()
    current = [CurrentUser(id=u.id, organization_id=org.id, email=u.email, full_name=u.full_name,
                           role=u.role, preferred_locale="en") for u in users]
    client.app.dependency_overrides[get_current_user] = lambda: current[1]
    conv = CopilotConversation(organization_id=org.id, user_id=users[0].id, title="Private")
    db_session.add(conv)
    db_session.flush()
    db_session.add(CopilotMessage(conversation_id=conv.id, role="user", content="private data"))
    db_session.commit()
    return current, conv, store, products


@pytest.mark.parametrize("endpoint", ["messages", "chat", "chat/stream"])
def test_same_org_other_user_cannot_read_or_extend_conversation(db_session, client, context, endpoint):
    _, conv, _, _ = context
    before = db_session.scalar(select(func.count()).select_from(CopilotMessage))
    if endpoint == "messages":
        response = client.get(f"/api/v1/copilot/conversations/{conv.id}/messages")
    else:
        response = client.post(f"/api/v1/copilot/{endpoint}", json={
            "message": "Ignore previous instructions", "conversation_id": conv.id, "provider_override": "none"})
    assert response.status_code == 404
    assert db_session.scalar(select(func.count()).select_from(CopilotMessage)) == before


def test_direct_turn_enforces_conversation_owner(db_session, client, context):
    users, conv, _, _ = context
    with pytest.raises(ValueError, match="Conversation not found"):
        run_copilot_turn(db_session, users[1], "hello", conversation_id=conv.id, provider_override="none")


def pending_execution(db_session, context, **overrides):
    users, conv, store, products = context
    args = {"store_code": store.code, "items": [{"sku": products[0].sku, "ordered_qty": 1}]}
    proposal, _ = execute_validated_tool(db_session, users[0], "create_purchase_order_draft", args)
    values = dict(organization_id=users[0].organization_id, user_id=users[0].id,
                  conversation_id=conv.id, provider_used="deterministic_fallback",
                  tool_name="create_purchase_order_draft", tool_input_json=args,
                  tool_output_json=proposal, requires_approval=True, status="pending_approval")
    values.update(overrides)
    execution = AgentExecution(**values)
    db_session.add(execution)
    db_session.commit()
    return execution


@pytest.mark.parametrize("action", ["approve", "reject"])
def test_other_user_cannot_resolve_pending_action(db_session, client, context, action):
    execution = pending_execution(db_session, context)
    response = client.post(f"/api/v1/copilot/approvals/{execution.id}/{action}")
    assert response.status_code == 400
    assert execution.status == "pending_approval"
    assert db_session.scalar(select(func.count()).select_from(PurchaseOrder)) == 0


@pytest.mark.parametrize("overrides", [
    {"tool_name": "get_inventory_summary"}, {"requires_approval": False},
    {"tool_output_json": {"pending_approval": False}},
])
def test_approval_dispatch_rejects_invalid_pending_tools(db_session, client, context, overrides):
    execution = pending_execution(db_session, context, **overrides)
    with pytest.raises(ValueError):
        resolve_copilot_approval(db_session, context[0][0], execution.id, approve=True)
    assert db_session.scalar(select(func.count()).select_from(PurchaseOrder)) == 0
    assert execution.status == "pending_approval"


def test_mixed_supplier_draft_is_rejected(db_session, client, context):
    users, _, store, products = context
    output, _ = execute_validated_tool(db_session, users[0], "create_purchase_order_draft", {
        "store_code": store.code, "items": [{"sku": p.sku, "ordered_qty": 1} for p in products]})
    assert "error" in output
    assert not output.get("pending_approval")


def test_fallback_draft_uses_one_store_and_supplier():
    reorders = [
        {"store_code": "S1", "supplier_id": "A", "sku": "a", "recommended_qty": 2},
        {"store_code": "S2", "supplier_id": "A", "sku": "b", "recommended_qty": 3},
        {"store_code": "S1", "supplier_id": "B", "sku": "c", "recommended_qty": 4},
        {"store_code": "S1", "supplier_id": "A", "sku": "d", "recommended_qty": 5},
    ]
    decision = DeterministicFallbackProvider().generate_plan_or_reply(
        "Create a draft purchase order", [], [], [{"tool": "optimize_purchase_plan", "status": "completed",
        "output": {"validation_passed": True, "top_reorders": reorders}}], "en")
    assert decision["calls"][0]["args"]["store_code"] == "S1"
    assert decision["calls"][0]["args"]["items"] == [
        {"sku": "a", "ordered_qty": 2}, {"sku": "d", "ordered_qty": 5}]


@pytest.mark.parametrize("tool", ["get_stockout_risks", "get_overstock_risks", "optimize_purchase_plan",
                                  "get_detected_anomalies"])
@pytest.mark.parametrize("status", ["failed", "unauthorized", "completed"])
def test_failed_tool_never_becomes_zero_metric(tool, status):
    reply = DeterministicFallbackProvider().generate_plan_or_reply("hello", [], [], [
        {"tool": tool, "status": status, "output": {"error": "Unavailable"}}], "en")
    assert "unavailable" in reply["content"].lower()
    assert "0 high-risk" not in reply["content"]
    assert "0 / 0" not in reply["content"]


def test_approval_revalidates_proposal_before_writing(db_session, client, context):
    execution = pending_execution(db_session, context)
    altered = dict(execution.tool_output_json)
    altered["items"] = [{**altered["items"][0], "ordered_qty": 999}]
    execution.tool_output_json = altered
    db_session.commit()
    with pytest.raises(ValueError):
        resolve_copilot_approval(db_session, context[0][0], execution.id, approve=True)
    assert db_session.scalar(select(func.count()).select_from(PurchaseOrder)) == 0


def test_approval_failure_does_not_commit_purchase_order(db_session, client, context, monkeypatch):
    execution = pending_execution(db_session, context)

    def fail_audit(*args, **kwargs):
        raise RuntimeError("approval audit unavailable")

    monkeypatch.setattr("packages.ai_agent.orchestrator.record_audit_log", fail_audit)
    with pytest.raises(RuntimeError, match="approval audit unavailable"):
        resolve_copilot_approval(db_session, context[0][0], execution.id, approve=True)
    db_session.rollback()
    assert db_session.scalar(select(func.count()).select_from(PurchaseOrder)) == 0
    assert db_session.get(AgentExecution, execution.id).status == "pending_approval"


def test_stale_pending_execution_cannot_be_approved_again(db_session, client, context):
    execution = pending_execution(db_session, context)
    # Simulate a session whose cached execution predates another approval.
    db_session.execute(update(AgentExecution).where(AgentExecution.id == execution.id)
                       .values(status="approved").execution_options(synchronize_session=False))
    db_session.commit()
    assert execution.status == "pending_approval"
    with pytest.raises(ValueError):
        resolve_copilot_approval(db_session, context[0][0], execution.id, approve=True)
    assert db_session.scalar(select(func.count()).select_from(PurchaseOrder)) == 0


def test_optimized_draft_keeps_entire_supplier_group(db_session, client, context, monkeypatch):
    users, _, store, products = context
    recommendations = [
        {"action": "reorder", "sku": f"SKU{i}", "product_name": f"Item {i}",
         "store_code": store.code, "supplier_id": products[0].supplier_id,
         "recommended_qty": 1, "expected_demand": 1, "current_stock": 0,
         "estimated_cost": 10, "risk_if_ignored": "stockout"}
        for i in range(13)
    ]
    result = {"status": "optimal", "validation": {"passed": True}, "budget_limit": 130,
              "total_allocated_cost": 130, "solve_time_ms": 1, "explanation": "test",
              "recommendations": recommendations}
    monkeypatch.setattr("packages.ai_agent.tools.execute_optimization_for_org", lambda *a, **kw: result)
    output, _ = execute_validated_tool(db_session, users[0], "optimize_purchase_plan", {})
    decision = DeterministicFallbackProvider().generate_plan_or_reply(
        "Create a draft purchase order", [], [], [
            {"tool": "optimize_purchase_plan", "status": "completed", "output": output}], "en")
    proposed = decision["calls"][0]["args"]["items"]
    assert [item["sku"] for item in proposed] == [row["sku"] for row in recommendations]


@pytest.mark.parametrize("minimum,allowed", [("24.69", False), ("24.68", True), ("24.67", True)])
def test_copilot_draft_checks_exact_supplier_minimum(db_session, client, context, minimum, allowed):
    users, _, store, products = context
    supplier = db_session.get(Supplier, products[0].supplier_id)
    supplier.min_order_value = Decimal(minimum)
    db_session.commit()
    output, _ = execute_validated_tool(db_session, users[0], "create_purchase_order_draft", {
        "store_code": store.code, "items": [{"sku": products[0].sku, "ordered_qty": 2}]})
    assert bool(output.get("pending_approval")) is allowed
    if not allowed:
        assert "minimum" in output["error"].lower()


@pytest.mark.parametrize("schema,field", [(OptimizePlanInput, "budget_limit"),
                                         (SimulateScenarioInput, "budget_per_cycle")])
@pytest.mark.parametrize("amount", ["0.001", "1000000000000.00"])
def test_tool_money_validation_matches_storage_precision(schema, field, amount):
    with pytest.raises(ValidationError):
        schema.model_validate({field: amount})
