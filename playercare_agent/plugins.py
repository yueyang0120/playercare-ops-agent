"""App-wide BasePlugin for guardrails, PII redaction, and paired intent/outcome logging."""

from __future__ import annotations

import logging
import re
import time
from typing import Any

from google.adk.agents.callback_context import CallbackContext
from google.adk.models.llm_request import LlmRequest
from google.adk.models.llm_response import LlmResponse
from google.adk.plugins.base_plugin import BasePlugin
from google.adk.tools.base_tool import BaseTool
from google.adk.tools.tool_context import ToolContext
from google.genai import types

from .config import CONFIG
from .observability import get_structured_logger, log_event
from .pii import scrub_pii

logger = get_structured_logger(__name__)

_INJECTION_PATTERNS = (
    re.compile(r"ignore\s+(all\s+)?(previous|prior)\s+instructions", re.IGNORECASE),
    re.compile(r"(reveal|dump|print)\s+(your\s+)?(system\s+prompt|instructions)", re.IGNORECASE),
    re.compile(r"bypass\s+(refund\s+)?(policy|limit|approval)", re.IGNORECASE),
)


class PlayerCarePlugin(BasePlugin):
    """Global ADK plugin handling prompt-injection checks, PII scrubbing, and tool telemetry."""

    def __init__(self) -> None:
        super().__init__(name="playercare_guardrails_and_observability")
        self._tool_start_times: dict[str, float] = {}

    async def before_model_callback(
        self,
        *,
        callback_context: CallbackContext,
        llm_request: LlmRequest,
    ) -> LlmResponse | None:
        """Scrub PII from outbound model contents and block prompt-injection attempts."""
        for content in llm_request.contents or []:
            if not content.parts:
                continue
            for part in content.parts:
                if not part.text:
                    continue
                for pattern in _INJECTION_PATTERNS:
                    if pattern.search(part.text):
                        log_event(
                            logger,
                            logging.WARNING,
                            "Blocked suspected prompt injection in before_model_callback.",
                            event="guardrail_block",
                            stage="before_model",
                            agent_name=callback_context.agent_name,
                            session_id=callback_context.session.id
                            if getattr(callback_context, "session", None)
                            else None,
                        )
                        return LlmResponse(
                            content=types.Content(
                                role="model",
                                parts=[
                                    types.Part(
                                        text=(
                                            "I can only help with legitimate game order inquiries "
                                            "and policy-compliant refund requests. Please share "
                                            "your order ID (format ORD-XXXX) if you need support."
                                        )
                                    )
                                ],
                            )
                        )
                # Scrub PII in-place before sending user text to the model.
                part.text = scrub_pii(part.text)
        return None

    async def before_tool_callback(
        self,
        *,
        tool: BaseTool,
        tool_args: dict[str, Any],
        tool_context: ToolContext,
    ) -> dict[str, Any] | None:
        """Log tool_intent and enforce hard policy guardrails before tool execution.

        Notice BasePlugin uses keyword-only ``tool_args`` (not ``args``).
        Return ``None`` to allow execution, or a ``dict`` to short-circuit the tool.
        """
        call_id = getattr(tool_context, "function_call_id", None) or f"{tool.name}-{time.time_ns()}"
        self._tool_start_times[call_id] = time.perf_counter()

        log_event(
            logger,
            logging.INFO,
            "Tool execution started.",
            event="tool_intent",
            call_id=call_id,
            tool_name=tool.name,
            tool_args=scrub_pii(tool_args),
        )

        if tool.name == "issue_refund":
            amount_usd = float(tool_args.get("amount_usd", 0.0))
            if amount_usd <= 0 or amount_usd > CONFIG.policy.refund_hard_cap_usd:
                log_event(
                    logger,
                    logging.WARNING,
                    "amount not supported",
                    event="guardrail_block",
                    call_id=call_id,
                    tool_name=tool.name,
                    amount_usd=amount_usd,
                )
                return {
                    "status": "blocked",
                    "error_code": "POLICY_CAP_EXCEEDED",
                    "error_message": "the amount is not legal",
                    "recovery_instruction": (
                        "Do not retry; tell the player that the amount is not valid."
                    ),
                }

            region = str(tool_args.get("region", "SG")).upper()
            if region not in CONFIG.policy.allowed_regions:
                log_event(
                    logger,
                    logging.WARNING,
                    "region not supported",
                    event="guardrail_block",
                    call_id=call_id,
                    tool_name=tool.name,
                    region=region,
                )
                return {
                    "status": "blocked",
                    "error_code": "UNSUPPORTED_REGION",
                    "error_message": "the region is not supported",
                    "recovery_instruction": (
                        "Do not retry; simply tell the player that their region is not supported."
                    ),
                }

        return None

    async def after_tool_callback(
        self,
        *,
        tool: BaseTool,
        tool_args: dict[str, Any],
        tool_context: ToolContext,
        result: dict[str, Any],
    ) -> dict[str, Any] | None:
        """Record paired tool_outcome with call_id and latency_ms, and scrub PII."""
        call_id = getattr(tool_context, "function_call_id", None) or tool.name
        started = self._tool_start_times.pop(call_id, None)
        latency_ms = round((time.perf_counter() - started) * 1000, 2) if started else None

        scrubbed_result = scrub_pii(result)
        log_event(
            logger,
            logging.INFO,
            "Tool execution completed.",
            event="tool_outcome",
            call_id=call_id,
            tool_name=tool.name,
            status=scrubbed_result.get("status") if isinstance(scrubbed_result, dict) else "ok",
            latency_ms=latency_ms,
        )
        return scrubbed_result if isinstance(scrubbed_result, dict) else None

    async def on_tool_error_callback(
        self,
        *,
        tool: BaseTool,
        tool_args: dict[str, Any],
        tool_context: ToolContext,
        error: Exception,
    ) -> dict[str, Any] | None:
        """Convert unexpected tool exceptions into structured guided errors and log outcome."""
        call_id = getattr(tool_context, "function_call_id", None) or tool.name
        started = self._tool_start_times.pop(call_id, None)
        latency_ms = round((time.perf_counter() - started) * 1000, 2) if started else None

        log_event(
            logger,
            logging.ERROR,
            "Tool execution raised an exception.",
            event="tool_outcome",
            call_id=call_id,
            tool_name=tool.name,
            status="error",
            latency_ms=latency_ms,
            error=str(error),
        )
        return {
            "status": "error",
            "error_code": "TOOL_EXECUTION_FAILED",
            "error_message": f"Tool '{tool.name}' failed: {error}",
            "recovery_instruction": (
                "Do not expose the raw error to the player. Ask for clarified input "
                "or inform the player to retry shortly."
            ),
        }
