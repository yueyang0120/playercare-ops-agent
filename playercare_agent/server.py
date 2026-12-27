"""FastAPI HTTP wrapper for PlayerCare Ops Agent (Cloud Run / local serving)."""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException
from google.adk.runners import Runner
from google.genai import types
from pydantic import BaseModel, Field

from .agent import app as adk_app
from .config import CONFIG
from .observability import configure_observability, get_structured_logger, log_event
from .session_factory import build_memory_service, build_session_service

logger = get_structured_logger(__name__)
_runner: Runner | None = None


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    global _runner
    configure_observability()
    if adk_app is not None:
        _runner = Runner(
            app=adk_app,
            session_service=build_session_service(),
            memory_service=build_memory_service(),
        )
        log_event(logger, logging.INFO, "PlayerCare Runner initialized.", event="server_startup")
    yield


app = FastAPI(title="PlayerCare Ops Agent", version="0.1.0", lifespan=lifespan)


class ChatRequest(BaseModel):
    user_id: str = Field(..., min_length=1, max_length=64)
    session_id: str = Field(..., min_length=1, max_length=128)
    message: str = Field(..., min_length=1, max_length=4000)


class ChatResponse(BaseModel):
    session_id: str
    reply: str
    pending_approval_id: str | None = None
    invocation_id: str | None = None


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok", "app": CONFIG.app_name}


@app.post("/chat", response_model=ChatResponse)
async def chat(request: ChatRequest) -> ChatResponse:
    if _runner is None:
        raise HTTPException(status_code=503, detail="ADK App is not initialized yet.")

    session_service = _runner.session_service
    existing = await session_service.get_session(
        app_name=CONFIG.app_name,
        user_id=request.user_id,
        session_id=request.session_id,
    )
    if existing is None:
        await session_service.create_session(
            app_name=CONFIG.app_name,
            user_id=request.user_id,
            session_id=request.session_id,
        )

    user_content = types.Content(role="user", parts=[types.Part(text=request.message)])
    reply_chunks: list[str] = []
    pending_approval_id: str | None = None
    invocation_id: str | None = None

    async for event in _runner.run_async(
        user_id=request.user_id,
        session_id=request.session_id,
        new_message=user_content,
    ):
        if event.content and event.content.parts:
            for part in event.content.parts:
                if part.function_call and part.function_call.name == "adk_request_confirmation":
                    pending_approval_id = part.function_call.id
                    invocation_id = event.invocation_id
                if part.text:
                    reply_chunks.append(part.text)

    return ChatResponse(
        session_id=request.session_id,
        reply="\n".join(reply_chunks).strip(),
        pending_approval_id=pending_approval_id,
        invocation_id=invocation_id,
    )
