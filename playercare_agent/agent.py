"""Multi-agent orchestration and ADK App assembly for PlayerCare Ops Agent."""

from __future__ import annotations

import asyncio
import logging

from google.adk.agents import LlmAgent, ParallelAgent, SequentialAgent
from google.adk.agents.callback_context import CallbackContext
from google.adk.apps.app import App, EventsCompactionConfig, ResumabilityConfig
from google.adk.plugins.logging_plugin import LoggingPlugin
from google.adk.tools.preload_memory_tool import PreloadMemoryTool
from google.genai import types

from .config import CONFIG
from .observability import configure_observability, get_structured_logger, log_event
from .plugins import PlayerCarePlugin
from .prompt import (
    GLOBAL_CONSTITUTION,
    ORDER_INVESTIGATOR_INSTRUCTION,
    POLICY_INVESTIGATOR_INSTRUCTION,
    RESOLUTION_INSTRUCTION,
    TRIAGE_INSTRUCTION,
)
from .schemas import TriageSummary
from .tools import (
    check_item_consumption,
    check_refund_policy,
    get_order_status,
    issue_refund_tool,
)

logger = get_structured_logger(__name__)
configure_observability()

_SAFETY_SETTINGS = [
    types.SafetySetting(
        category=types.HarmCategory.HARM_CATEGORY_DANGEROUS_CONTENT,
        threshold=types.HarmBlockThreshold.BLOCK_LOW_AND_ABOVE,
    ),
    types.SafetySetting(
        category=types.HarmCategory.HARM_CATEGORY_HARASSMENT,
        threshold=types.HarmBlockThreshold.BLOCK_MEDIUM_AND_ABOVE,
    ),
]

_SAFE_GEN_CONFIG = types.GenerateContentConfig(
    temperature=0.1,
    safety_settings=_SAFETY_SETTINGS,
)


async def save_memory_async(callback_context: CallbackContext) -> None:
    """Persist session facts to long-term Memory Bank asynchronously off the request path."""
    add_fn = getattr(callback_context, "add_session_to_memory", None)
    if not callable(add_fn):
        return

    async def write_memory() -> None:
        try:
            await add_fn()
        except Exception as exc:  # noqa: BLE001
            log_event(
                logger,
                logging.WARNING,
                "Background memory consolidation failed.",
                event="memory_consolidation_error",
                agent_name=getattr(callback_context, "agent_name", None),
                error=str(exc),
            )

    try:
        asyncio.create_task(write_memory())
    except Exception as exc:  # noqa: BLE001
        log_event(
            logger,
            logging.WARNING,
            "Background memory consolidation scheduling failed.",
            event="memory_consolidation_scheduling_error",
            agent_name=getattr(callback_context, "agent_name", None),
            error=str(exc),
        )
        return

    log_event(
        logger,
        logging.INFO,
        "Background memory consolidation scheduled.",
        event="memory_consolidation_scheduled",
        agent_name=getattr(callback_context, "agent_name", None),
    )


# --- Tier 1 (Fast/Cheap): Intake Triage Agent ---
triage_agent = LlmAgent(
    name="triage_agent",
    model=CONFIG.models.triage,
    instruction=f"{GLOBAL_CONSTITUTION}\n\n{TRIAGE_INSTRUCTION}",
    output_schema=TriageSummary,
    output_key="triage_summary",
    generate_content_config=_SAFE_GEN_CONFIG,
)

# --- Tier 2 (Balanced): Parallel Investigation Specialists ---
order_investigator = LlmAgent(
    name="order_investigator",
    model=CONFIG.models.investigate,
    instruction=f"{GLOBAL_CONSTITUTION}\n\n{ORDER_INVESTIGATOR_INSTRUCTION}",
    tools=[get_order_status, check_item_consumption],
    output_key="order_findings",
    generate_content_config=_SAFE_GEN_CONFIG,
)

policy_investigator = LlmAgent(
    name="policy_investigator",
    model=CONFIG.models.investigate,
    instruction=f"{GLOBAL_CONSTITUTION}\n\n{POLICY_INVESTIGATOR_INSTRUCTION}",
    tools=[check_refund_policy],
    output_key="policy_findings",
    generate_content_config=_SAFE_GEN_CONFIG,
)


# --- Tier 3 (Reasoning/Synthesis): Stateless Resolution Specialist ---
resolution_agent = LlmAgent(
    name="resolution_agent",
    model=CONFIG.models.resolve,
    include_contents="none",
    instruction=f"{GLOBAL_CONSTITUTION}\n\n{RESOLUTION_INSTRUCTION}",
    tools=[issue_refund_tool, PreloadMemoryTool()],
    after_agent_callback=save_memory_async,
    generate_content_config=_SAFE_GEN_CONFIG,
)

investigation_agent = ParallelAgent(
    name="investigation_agent",
    sub_agents=[order_investigator, policy_investigator],
)

root_agent = SequentialAgent(
    name="playercare_ops_coordinator",
    sub_agents=[triage_agent, investigation_agent, resolution_agent],
)

app = App(
    name=CONFIG.app_name,
    root_agent=root_agent,
    events_compaction_config=EventsCompactionConfig(
        token_threshold=CONFIG.compaction_token_threshold,
        event_retention_size=CONFIG.compaction_event_retention_size,
    ),
    resumability_config=ResumabilityConfig(is_resumable=True),
    plugins=[LoggingPlugin(), PlayerCarePlugin()],
)
