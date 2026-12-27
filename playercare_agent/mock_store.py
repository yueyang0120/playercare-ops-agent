"""Synthetic in-memory game commerce dataset for PlayerCare Ops Agent.

All players, orders, SKUs, and balances are strictly fictional toy data.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class SyntheticOrder:
    """Synthetic in-app purchase record."""

    order_id: str
    player_id: str
    item_name: str
    amount_usd: float
    region: str
    hours_since_purchase: int
    consumed: bool
    consumed_pct: int
    status: str  # "completed" | "refunded" | "chargeback_flagged"
    prior_refunds_90d: int


SYNTHETIC_ORDERS: dict[str, SyntheticOrder] = {
    "ORD-8801": SyntheticOrder(
        order_id="ORD-8801",
        player_id="player_001",
        item_name="Starter Diamond Pack (1,280 Gems)",
        amount_usd=19.90,
        region="SG",
        hours_since_purchase=6,
        consumed=False,
        consumed_pct=0,
        status="completed",
        prior_refunds_90d=0,
    ),
    "ORD-8802": SyntheticOrder(
        order_id="ORD-8802",
        player_id="player_002",
        item_name="Mythic Battle Pass Bundle",
        amount_usd=149.99,
        region="JP",
        hours_since_purchase=12,
        consumed=False,
        consumed_pct=0,
        status="completed",
        prior_refunds_90d=1,
    ),
    "ORD-8803": SyntheticOrder(
        order_id="ORD-8803",
        player_id="player_003",
        item_name="Season Summon Crate (x30)",
        amount_usd=49.99,
        region="US",
        hours_since_purchase=96,
        consumed=True,
        consumed_pct=100,
        status="completed",
        prior_refunds_90d=0,
    ),
    "ORD-8804": SyntheticOrder(
        order_id="ORD-8804",
        player_id="player_004",
        item_name="Whale Legend Vault",
        amount_usd=299.99,
        region="KR",
        hours_since_purchase=4,
        consumed=False,
        consumed_pct=0,
        status="chargeback_flagged",
        prior_refunds_90d=3,
    ),
}

REFUND_LOG: list[dict[str, object]] = []
