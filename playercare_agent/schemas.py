"""Explicit Pydantic schemas and enums for PlayerCare Ops Agent."""

from __future__ import annotations

from enum import Enum
from typing import Literal

from pydantic import BaseModel, Field


class RegionCode(str, Enum):
    """Supported game publishing regions."""

    SG = "SG"
    JP = "JP"
    KR = "KR"
    TW = "TW"
    US = "US"
    EU = "EU"


class CaseIntent(str, Enum):
    """High-level player support intents classified by triage_agent."""

    REFUND_REQUEST = "refund_request"
    ORDER_INQUIRY = "order_inquiry"
    POLICY_QUESTION = "policy_question"
    OUT_OF_SCOPE = "out_of_scope"


class RiskTier(str, Enum):
    """Account/order refund risk tier."""

    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"


class OrderIdInput(BaseModel):
    """Validated order ID wrapper matching ``ORD-XXXX`` format."""

    order_id: str = Field(
        ...,
        pattern=r"^ORD-\d{4,8}$",
        description="Game store order ID in format ORD-XXXX (e.g. ORD-8801).",
    )


class RefundRequestInput(BaseModel):
    """Validated refund execution payload."""

    order_id: str = Field(
        ...,
        pattern=r"^ORD-\d{4,8}$",
        description="Game store order ID in format ORD-XXXX (e.g. ORD-8801).",
    )
    amount_usd: float = Field(
        ...,
        gt=0.0,
        le=500.0,
        description="Refund amount in USD; must be positive and <= policy cap.",
    )
    region: RegionCode = Field(
        ...,
        description="Player store region code used for regional compliance checks.",
    )
    reason: str = Field(
        ...,
        min_length=4,
        max_length=240,
        description="Short factual summary of why the player requested the refund.",
    )


class TriageSummary(BaseModel):
    """Structured output produced by triage_agent and stored in session.state."""

    intent: CaseIntent = Field(description="Classified player support intent.")
    order_id: str | None = Field(
        default=None,
        description="Extracted order ID in ORD-XXXX format if present, else null.",
    )
    region: RegionCode = Field(
        default=RegionCode.SG,
        description="Player region inferred from input or session state.",
    )
    player_language: Literal["en", "zh", "ja", "ko"] = Field(
        default="zh",
        description="Preferred response language detected from player message.",
    )
    summary: str = Field(description="One-sentence summary of the player request.")
