"""Persistent SessionService and MemoryService factory for ADK Runner."""

from __future__ import annotations

import logging

from google.adk.memory import BaseMemoryService, InMemoryMemoryService
from google.adk.sessions import BaseSessionService, InMemorySessionService

from .config import CONFIG
from .observability import get_structured_logger, log_event

logger = get_structured_logger(__name__)


def build_session_service() -> BaseSessionService:
    """Create the configured SessionService (Vertex AI -> Database -> InMemory fallback).

    Priority:
    1. ``VertexAiSessionService`` when ``GOOGLE_CLOUD_PROJECT`` and ``AGENT_ENGINE_ID`` are set.
    2. ``DatabaseSessionService`` when ``SESSION_DB_URL`` (e.g. Postgres / Cloud SQL) is set.
    3. ``InMemorySessionService`` only for isolated local unit tests.
    """
    if CONFIG.gcp_project and CONFIG.agent_engine_id:
        from google.adk.sessions import VertexAiSessionService

        log_event(
            logger,
            logging.INFO,
            "Using VertexAiSessionService for durable sessions.",
            event="session_service_init",
            backend="vertex_ai",
        )
        return VertexAiSessionService(
            project=CONFIG.gcp_project,
            location=CONFIG.gcp_location,
            agent_engine_id=CONFIG.agent_engine_id,
        )

    if CONFIG.session_db_url:
        from google.adk.sessions import DatabaseSessionService

        log_event(
            logger,
            logging.INFO,
            "Using DatabaseSessionService for durable sessions.",
            event="session_service_init",
            backend="database",
        )
        return DatabaseSessionService(db_url=CONFIG.session_db_url)

    log_event(
        logger,
        logging.WARNING,
        (
            "Using InMemorySessionService (local/test mode only; "
            "set AGENT_ENGINE_ID or SESSION_DB_URL in prod)."
        ),
        event="session_service_init",
        backend="in_memory",
    )
    return InMemorySessionService()


def build_memory_service() -> BaseMemoryService:
    """Create the configured long-term MemoryService (Memory Bank -> InMemory fallback)."""
    if CONFIG.gcp_project and CONFIG.agent_engine_id:
        from google.adk.memory import VertexAiMemoryBankService

        log_event(
            logger,
            logging.INFO,
            "Using VertexAiMemoryBankService for cross-session long-term memory.",
            event="memory_service_init",
            backend="vertex_ai_memory_bank",
        )
        return VertexAiMemoryBankService(
            project=CONFIG.gcp_project,
            location=CONFIG.gcp_location,
            agent_engine_id=CONFIG.agent_engine_id,
        )

    log_event(
        logger,
        logging.WARNING,
        "Using InMemoryMemoryService (local/test mode only).",
        event="memory_service_init",
        backend="in_memory",
    )
    return InMemoryMemoryService()
