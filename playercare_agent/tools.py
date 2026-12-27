"""Domain tools for PlayerCare Ops Agent with strict schemas and guided errors."""

from __future__ import annotations

from typing import Any

from google.adk.tools import FunctionTool
from pydantic import ValidationError

from .config import CONFIG
from .mock_store import REFUND_LOG, SYNTHETIC_ORDERS
from .schemas import OrderIdInput, RefundRequestInput, RegionCode, RiskTier


def _validation_error(message: str, recovery_hint: str) -> dict[str, Any]:
    return {
        "status": "error",
        "error_code": "INVALID_ARGUMENT",
        "error_message": message,
        "recovery_instruction": recovery_hint,
    }


def _not_found_error(order_id: str) -> dict[str, Any]:
    return {
        "status": "error",
        "error_code": "ORDER_NOT_FOUND",
        "error_message": f"Order '{order_id}' was not found in the synthetic store.",
        "recovery_instruction": (
            "Ask the player to double-check the order ID from their receipt "
            "(expected format: ORD-XXXX, e.g. ORD-8801)."
        ),
    }


def needs_manager_approval(
    order_id: str,
    amount_usd: float,
    region: str = "SG",
    reason: str = "",
) -> bool:
    """Return True only when an *eligible* refund requires manager confirmation.

    Hard-blocked or policy-ineligible orders (e.g. ``chargeback_flagged``,
    already refunded, expired, consumed, or amount-mismatched) return ``False``
    so they fail fast inside ``issue_refund`` without wasting a manager's time
    on a bogus HITL approval prompt.
    """
    _ = region, reason
    order = SYNTHETIC_ORDERS.get(order_id.strip().upper())
    if not order:
        return False
    if (
        order.status in {"refunded", "chargeback_flagged"}
        or order.hours_since_purchase > CONFIG.policy.refund_window_hours
        or order.consumed
        or abs(amount_usd - order.amount_usd) > 0.01
    ):
        return False
    if order.prior_refunds_90d >= 2:
        return True
    return amount_usd >= CONFIG.policy.refund_hitl_threshold_usd


def get_order_status(order_id: str) -> dict[str, Any]:
    """Fetch purchase details and current status for a game store order.

    Use this tool whenever a player supplies an order ID and asks about a
    purchase, receipt, or refund request.

    Args:
        order_id: Game store order identifier in ``ORD-XXXX`` format.

    Returns:
        Structured dictionary containing order status, item name, amount in USD,
        store region, and hours elapsed since purchase — or a structured error
        with ``recovery_instruction`` if the ID is invalid or missing.
    """
    try:
        validated = OrderIdInput(order_id=order_id.strip().upper())
    except ValidationError as exc:
        return _validation_error(
            str(exc.errors()[0]["msg"]),
            "Ask the player for a valid order ID formatted like ORD-8801 before retrying.",
        )

    order = SYNTHETIC_ORDERS.get(validated.order_id)
    if not order:
        return _not_found_error(validated.order_id)

    return {
        "status": "ok",
        "order_id": order.order_id,
        "player_id": order.player_id,
        "item_name": order.item_name,
        "amount_usd": order.amount_usd,
        "region": order.region,
        "hours_since_purchase": order.hours_since_purchase,
        "order_status": order.status,
    }


def check_item_consumption(order_id: str) -> dict[str, Any]:
    """Check whether virtual currency or bundle items from an order were consumed.

    Use this tool in parallel with ``get_order_status`` and ``check_refund_policy``
    to verify refund eligibility before making any refund recommendation.

    Args:
        order_id: Game store order identifier in ``ORD-XXXX`` format.

    Returns:
        Dictionary with ``consumed`` boolean, ``consumed_pct`` (0-100), and
        ``inventory_note`` — or a structured error dict with recovery guidance.
    """
    try:
        validated = OrderIdInput(order_id=order_id.strip().upper())
    except ValidationError as exc:
        return _validation_error(
            str(exc.errors()[0]["msg"]),
            "Verify the order ID format (ORD-XXXX) with the player and retry.",
        )

    order = SYNTHETIC_ORDERS.get(validated.order_id)
    if not order:
        return _not_found_error(validated.order_id)

    return {
        "status": "ok",
        "order_id": order.order_id,
        "consumed": order.consumed,
        "consumed_pct": order.consumed_pct,
        "inventory_note": (
            "Item has been opened or spent." if order.consumed else "Item remains unopened."
        ),
    }


def check_refund_policy(order_id: str) -> dict[str, Any]:
    """Evaluate deterministic refund eligibility and risk tier against store policy.

    Use this tool BEFORE calling ``issue_refund`` so policy window, consumption
    rules, chargeback flags, and HITL approval requirements are checked first.

    Args:
        order_id: Game store order identifier in ``ORD-XXXX`` format.

    Returns:
        Eligibility verdict (``eligible`` bool), ``risk_tier``, ``requires_hitl``
        flag, ``reasons`` list, and ``estimated_eta_days`` — or a structured
        error dict with recovery guidance.
    """
    try:
        validated = OrderIdInput(order_id=order_id.strip().upper())
    except ValidationError as exc:
        return _validation_error(
            str(exc.errors()[0]["msg"]),
            "Request a valid order ID formatted as ORD-XXXX before evaluating policy.",
        )

    order = SYNTHETIC_ORDERS.get(validated.order_id)
    if not order:
        return _not_found_error(validated.order_id)

    reasons: list[str] = []
    eligible = True
    risk_tier = RiskTier.LOW

    if order.status == "refunded":
        eligible = False
        reasons.append("Order was already refunded.")
    if order.status == "chargeback_flagged":
        eligible = False
        risk_tier = RiskTier.HIGH
        reasons.append("Account has an active chargeback risk flag; escalate to Trust & Safety.")
    if order.hours_since_purchase > CONFIG.policy.refund_window_hours:
        eligible = False
        reasons.append(
            f"Purchase exceeds the {CONFIG.policy.refund_window_hours}-hour refund window "
            f"({order.hours_since_purchase}h elapsed)."
        )
    if order.consumed:
        eligible = False
        reasons.append(f"Virtual items are already consumed ({order.consumed_pct}%).")
    if order.amount_usd > CONFIG.policy.refund_hard_cap_usd:
        eligible = False
        risk_tier = RiskTier.HIGH
        reasons.append(
            f"Amount exceeds automated refund cap ({CONFIG.policy.refund_hard_cap_usd:.2f} USD)."
        )

    requires_hitl = eligible and needs_manager_approval(
        order_id=order.order_id,
        amount_usd=order.amount_usd,
        region=order.region,
    )
    if requires_hitl and risk_tier == RiskTier.LOW:
        risk_tier = RiskTier.MEDIUM

    if not reasons:
        reasons.append(
            f"Within {CONFIG.policy.refund_window_hours}h window and items remain unopened."
        )

    return {
        "status": "ok",
        "order_id": order.order_id,
        "eligible": eligible,
        "risk_tier": risk_tier.value,
        "requires_hitl": requires_hitl,
        "estimated_eta_days": "3-5 business days" if eligible else None,
        "reasons": reasons,
    }


def issue_refund(
    order_id: str,
    amount_usd: float,
    region: str = "SG",
    reason: str = "Unopened purchase within refund window",
) -> dict[str, Any]:
    """Submit a refund transaction in the synthetic game billing ledger.

    High-stakes write tool. Always call ``check_refund_policy`` first. Refunds
    at or above ``REFUND_HITL_THRESHOLD_USD`` (default 100.0 USD) or for repeat
    refund accounts pause automatically for explicit manager confirmation.

    Args:
        order_id: Game store order identifier in ``ORD-XXXX`` format.
        amount_usd: Positive refund amount in USD (must match order total).
        region: Store region code (one of SG, JP, KR, TW, US, EU).
        reason: Concise factual explanation for the audit trail.

    Returns:
        Confirmation dict with ``refund_id``, ``amount_usd``, and
        ``estimated_eta_days`` — or a structured error dict explaining how to
        recover.
    """
    try:
        validated = RefundRequestInput(
            order_id=order_id.strip().upper(),
            amount_usd=amount_usd,
            region=RegionCode(region.strip().upper()),
            reason=reason.strip(),
        )
    except (ValidationError, ValueError) as exc:
        return _validation_error(
            str(exc),
            "Fix the invalid field (order_id=ORD-XXXX, 0 < amount_usd <= 500, "
            "valid region code, reason length 4-240 chars) and retry.",
        )

    order = SYNTHETIC_ORDERS.get(validated.order_id)
    if not order:
        return _not_found_error(validated.order_id)

    if abs(validated.amount_usd - order.amount_usd) > 0.01:
        return _validation_error(
            f"Requested amount {validated.amount_usd:.2f} USD does not match "
            f"order total {order.amount_usd:.2f} USD.",
            f"Pass the exact order amount ({order.amount_usd:.2f}) instead of estimating.",
        )

    if order.status == "chargeback_flagged":
        return {
            "status": "error",
            "error_code": "RISK_BLOCKED",
            "error_message": "Refund blocked due to active chargeback risk flag.",
            "recovery_instruction": (
                "Do not retry issue_refund. Inform the player their case is escalated "
                "to the Trust & Safety team for manual review."
            ),
        }

    if order.status == "refunded" or order.consumed or (
        order.hours_since_purchase > CONFIG.policy.refund_window_hours
    ):
        return {
            "status": "error",
            "error_code": "POLICY_INELIGIBLE",
            "error_message": (
                f"Order '{order.order_id}' is ineligible for automated refund "
                f"(status={order.status}, hours={order.hours_since_purchase}, "
                f"consumed={order.consumed})."
            ),
            "recovery_instruction": (
                "Do not retry issue_refund. Explain the exact policy rejection reasons "
                "from check_refund_policy to the player."
            ),
        }

    refund_id = f"RF-{validated.order_id.split('-')[1]}-{len(REFUND_LOG) + 1:03d}"
    record: dict[str, object] = {
        "refund_id": refund_id,
        "order_id": validated.order_id,
        "amount_usd": validated.amount_usd,
        "region": validated.region.value,
        "reason": validated.reason,
    }
    REFUND_LOG.append(record)

    return {
        "status": "submitted",
        "refund_id": refund_id,
        "order_id": validated.order_id,
        "amount_usd": validated.amount_usd,
        "estimated_eta_days": "3-5 business days",
    }


issue_refund_tool = FunctionTool(
    func=issue_refund,
    require_confirmation=needs_manager_approval,
)
