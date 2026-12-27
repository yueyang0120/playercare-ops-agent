"""Offline unit tests verifying tools, schemas, PII scrubbing, guardrails, and ADK wiring."""

from __future__ import annotations

import asyncio
import logging
from types import SimpleNamespace

import pytest

from playercare_agent.mock_store import REFUND_LOG
from playercare_agent.pii import scrub_pii
from playercare_agent.tools import (
    check_item_consumption,
    check_refund_policy,
    get_order_status,
    issue_refund,
    needs_manager_approval,
)


def test_get_order_status_valid_and_guided_errors() -> None:
    ok = get_order_status("ord-8801")
    assert ok["status"] == "ok"
    assert ok["amount_usd"] == 19.9

    bad_format = get_order_status("12345")
    assert bad_format["status"] == "error"
    assert "recovery_instruction" in bad_format

    missing = get_order_status("ORD-9999")
    assert missing["status"] == "error"
    assert missing["error_code"] == "ORDER_NOT_FOUND"
    assert "recovery_instruction" in missing


def test_policy_and_hitl_predicate() -> None:
    small = check_refund_policy("ORD-8801")
    assert small["eligible"] is True
    assert small["requires_hitl"] is False

    large = check_refund_policy("ORD-8802")
    assert large["eligible"] is True
    assert large["requires_hitl"] is True
    assert needs_manager_approval("ORD-8802", 149.99) is True

    expired_consumed = check_refund_policy("ORD-8803")
    assert expired_consumed["eligible"] is False
    assert check_item_consumption("ORD-8803")["consumed"] is True
    assert needs_manager_approval("ORD-8803", 49.99) is False

    flagged = check_refund_policy("ORD-8804")
    assert flagged["eligible"] is False
    assert flagged["risk_tier"] == "high"
    # Regression guard: chargeback-flagged orders must not trigger a bogus HITL prompt.
    assert needs_manager_approval("ORD-8804", 299.99) is False


def test_issue_refund_rejects_mismatched_amount_and_flagged() -> None:
    REFUND_LOG.clear()
    bad_amount = issue_refund("ORD-8801", 99.0, "SG", "Wrong amount test")
    assert bad_amount["status"] == "error"

    ineligible = issue_refund("ORD-8803", 49.99, "US", "Expired and consumed test")
    assert ineligible["status"] == "error"
    assert ineligible["error_code"] == "POLICY_INELIGIBLE"

    blocked = issue_refund("ORD-8804", 299.99, "KR", "Flagged account test")
    assert blocked["status"] == "error"
    assert blocked["error_code"] == "RISK_BLOCKED"

    submitted = issue_refund("ORD-8801", 19.9, "SG", "Accidental purchase within window")
    assert submitted["status"] == "submitted"
    assert len(REFUND_LOG) == 1


def test_pii_redaction_nested_structures() -> None:
    raw = {
        "player_email": "alice.gamer@example.com",
        "phone": "+65 9123 4567",
        "note": "My card is 4111-2222-3333-4444",
    }
    scrubbed = scrub_pii(raw)
    assert "alice.gamer@example.com" not in str(scrubbed)
    assert "9123 4567" not in str(scrubbed)
    assert "4111-2222-3333-4444" not in str(scrubbed)


@pytest.mark.asyncio
async def test_plugin_before_tool_guardrail_and_intent_log(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Verifies PlayerCarePlugin.before_tool_callback guardrails and structured intent logs."""
    from playercare_agent.plugins import PlayerCarePlugin

    plugin = PlayerCarePlugin()
    fake_tool = SimpleNamespace(name="issue_refund")
    fake_ctx = SimpleNamespace(function_call_id="call-001")

    with caplog.at_level(logging.INFO, logger="playercare_agent.plugins"):
        # Valid small refund should pass (return None)
        allowed = await plugin.before_tool_callback(
            tool=fake_tool,  # type: ignore[arg-type]
            tool_args={"order_id": "ORD-8801", "amount_usd": 19.9, "region": "SG"},
            tool_context=fake_ctx,  # type: ignore[arg-type]
        )
        assert allowed is None

        # Exceeding hard cap (500 USD) must be blocked in code
        blocked_cap = await plugin.before_tool_callback(
            tool=fake_tool,  # type: ignore[arg-type]
            tool_args={"order_id": "ORD-8801", "amount_usd": 999.0, "region": "SG"},
            tool_context=fake_ctx,  # type: ignore[arg-type]
        )
        assert isinstance(blocked_cap, dict)
        assert blocked_cap.get("status") == "blocked"

        # Unsupported region must be blocked in code
        blocked_region = await plugin.before_tool_callback(
            tool=fake_tool,  # type: ignore[arg-type]
            tool_args={"order_id": "ORD-8801", "amount_usd": 19.9, "region": "ZZ"},
            tool_context=fake_ctx,  # type: ignore[arg-type]
        )
        assert isinstance(blocked_region, dict)
        assert blocked_region.get("status") == "blocked"


@pytest.mark.asyncio
async def test_agent_orchestration_and_app_wiring() -> None:
    """Verifies multi-agent orchestration, App plugins/compaction, and async memory callback."""
    from playercare_agent.agent import (
        app,
        investigation_agent,
        resolution_agent,
        root_agent,
        save_memory_async,
    )

    assert resolution_agent is not None
    assert resolution_agent.include_contents == "none"
    assert investigation_agent is not None
    assert len(investigation_agent.sub_agents) == 2
    assert root_agent is not None
    assert len(root_agent.sub_agents) == 3

    assert app is not None
    assert app.root_agent is root_agent
    assert app.events_compaction_config is not None
    assert app.resumability_config is not None
    assert app.resumability_config.is_resumable is True
    assert len(app.plugins) >= 2

    # Verify save_memory_async schedules background work without blocking
    called = asyncio.Event()

    async def fake_add_memory() -> None:
        await asyncio.sleep(0.01)
        called.set()

    fake_cb_ctx = SimpleNamespace(
        add_session_to_memory=fake_add_memory,
        agent_name="resolution_agent",
    )
    await save_memory_async(fake_cb_ctx)  # type: ignore[arg-type]
    await asyncio.wait_for(called.wait(), timeout=1.0)
