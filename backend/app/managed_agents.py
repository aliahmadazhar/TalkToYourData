"""Thin async wrapper around the Managed Agents API for the web backend.

Owns one background task per live session (chat OR profiling — both are
just Managed Agents sessions) that keeps the upstream event stream open for
the session's lifetime, not just per-turn. This means: (a) custom tool
calls get answered even if no browser tab is currently connected, and (b)
any SSE endpoint just taps a queue of already-processed events rather than
managing the upstream connection itself.
"""

import asyncio
import logging
from typing import Any

import anthropic

from agents_config import PROFILING_OUTCOME_DESCRIPTION, PROFILING_OUTCOME_RUBRIC, build_orchestrator_tools
from backend.app.config import get_settings
from semantic_layer import lookup, write

logger = logging.getLogger(__name__)

_client: anthropic.AsyncAnthropic | None = None

# session_id -> fan-out queue of serialized events. Shared by chat and
# profiling sessions alike; a single local-dev process, single subscriber
# per session is assumed (see routes/chat.py's stream endpoint).
_QUEUES: dict[str, asyncio.Queue] = {}
_TASKS: dict[str, asyncio.Task] = {}


def get_client() -> anthropic.AsyncAnthropic:
    global _client
    if _client is None:
        _client = anthropic.AsyncAnthropic(api_key=get_settings().anthropic_api_key)
    return _client


def get_queue(session_id: str) -> asyncio.Queue | None:
    return _QUEUES.get(session_id)


async def get_netsuite_mcp_url() -> str | None:
    """The orchestrator Agent is the source of truth for "is NetSuite
    connected" — no separate local record of the connection state.
    """
    settings = get_settings()
    client = get_client()
    agent = await client.beta.agents.retrieve(settings.orchestrator_agent_id)
    for server in agent.mcp_servers or []:
        if server.name == "netsuite":
            return server.url
    return None


def _register(session_id: str) -> asyncio.Queue:
    queue: asyncio.Queue = asyncio.Queue()
    _QUEUES[session_id] = queue
    _TASKS[session_id] = asyncio.create_task(drive_session(session_id, queue))
    return queue


async def create_chat_session(title: str | None = None) -> str:
    settings = get_settings()
    client = get_client()
    session = await client.beta.sessions.create(
        agent=settings.orchestrator_agent_id,
        environment_id=settings.environment_id,
        vault_ids=[settings.vault_id],
        resources=[
            {"type": "memory_store", "memory_store_id": settings.memory_store_id}
        ],
        title=title or "Chat session",
    )
    _register(session.id)
    return session.id


async def create_profiling_session(netsuite_mcp_url: str) -> str:
    """A session with write_semantic_layer_draft granted (regular chat
    sessions never get it), kicked off as a graded Outcome so progress is
    observable and there's a clear "done" signal.
    """
    settings = get_settings()
    client = get_client()
    session = await client.beta.sessions.create(
        agent={
            "type": "agent_with_overrides",
            "id": settings.orchestrator_agent_id,
            "tools": build_orchestrator_tools(netsuite_mcp_url, include_write_draft=True),
        },
        environment_id=settings.environment_id,
        vault_ids=[settings.vault_id],
        title="NetSuite profiling run",
        initial_events=[
            {
                "type": "user.define_outcome",
                "description": PROFILING_OUTCOME_DESCRIPTION,
                "rubric": {"type": "text", "content": PROFILING_OUTCOME_RUBRIC},
                "max_iterations": 8,
            }
        ],
    )
    _register(session.id)
    return session.id


async def send_message(session_id: str, text: str) -> None:
    client = get_client()
    await client.beta.sessions.events.send(
        session_id=session_id,
        events=[{"type": "user.message", "content": [{"type": "text", "text": text}]}],
    )


def _serialize(event) -> dict:
    """Best-effort JSON-safe dict for an SDK event object, for the SSE wire."""
    if hasattr(event, "model_dump"):
        return event.model_dump(mode="json")
    return {"type": getattr(event, "type", "unknown")}


def _dispatch_custom_tool(tool_name: str, tool_input: dict[str, Any]) -> tuple[str, bool]:
    """Routes a custom tool call by name. Returns (result_text, is_error)."""
    try:
        if tool_name == "write_semantic_layer_draft":
            result_text = write.handle_custom_tool_use(tool_name, tool_input)
        else:
            result_text = lookup.handle_custom_tool_use(tool_name, tool_input)
        return result_text, False
    except Exception as exc:  # noqa: BLE001
        logger.exception("custom tool handler failed for %s", tool_name)
        return f"Error: {exc}", True


async def _handle_custom_tool_use(client: anthropic.AsyncAnthropic, session_id: str, event) -> None:
    result_text, is_error = _dispatch_custom_tool(event.name, event.input)
    await client.beta.sessions.events.send(
        session_id=session_id,
        events=[
            {
                "type": "user.custom_tool_result",
                "custom_tool_use_id": event.id,
                "content": [{"type": "text", "text": result_text}],
                "is_error": is_error,
            }
        ],
    )


async def drive_session(session_id: str, queue: asyncio.Queue) -> None:
    """Runs for the life of the session: forwards every event to `queue` and
    auto-answers agent.custom_tool_use events. Stops when the session
    terminates or the stream errors out.
    """
    client = get_client()
    try:
        async with client.beta.sessions.events.stream(session_id=session_id) as stream:
            async for event in stream:
                if event.type == "agent.custom_tool_use":
                    await _handle_custom_tool_use(client, session_id, event)
                await queue.put(_serialize(event))
                if event.type == "session.status_terminated":
                    break
    except Exception as exc:  # noqa: BLE001
        logger.exception("session stream for %s ended with an error", session_id)
        await queue.put({"type": "backend.stream_error", "message": str(exc)})
    finally:
        await queue.put({"type": "backend.stream_closed"})
        _QUEUES.pop(session_id, None)
        _TASKS.pop(session_id, None)
