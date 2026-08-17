"""Runs a one-off NetSuite profiling session from the terminal — the same
underlying flow as the web UI's Profiling tab (backend/app/managed_agents.py
create_profiling_session/drive_session), just watched by printing the event
queue instead of relaying it over SSE. Useful for scripting/automation;
the UI is the normal way to trigger this day-to-day.

Usage:
    python scripts/run_profiling.py
"""

import asyncio
import os
import sys

from dotenv import load_dotenv

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from backend.app import managed_agents  # noqa: E402
from backend.app.config import get_settings  # noqa: E402

load_dotenv()


async def main() -> None:
    try:
        get_settings()
    except RuntimeError as exc:
        print(str(exc), file=sys.stderr)
        sys.exit(1)

    netsuite_mcp_url = await managed_agents.get_netsuite_mcp_url()
    if netsuite_mcp_url is None:
        print(
            "NetSuite isn't connected on the orchestrator agent yet. "
            "Connect it first (web UI Connections tab, or POST "
            "/api/connections/netsuite) — profiling needs the NetSuite MCP "
            "tools to do real discovery.",
            file=sys.stderr,
        )
        sys.exit(1)

    session_id = await managed_agents.create_profiling_session(netsuite_mcp_url)
    print(f"session_id = {session_id}")
    print(
        "trace: https://platform.claude.com/workspaces/default/sessions/"
        f"{session_id}\n"
    )

    queue = managed_agents.get_queue(session_id)
    while True:
        event = await queue.get()
        etype = event.get("type")

        if etype == "agent.message":
            for block in event.get("content", []):
                if block.get("type") == "text":
                    print(block["text"], end="", flush=True)

        elif etype == "agent.custom_tool_use":
            print(f"\n[tool: {event.get('name')}({event.get('input')})]", flush=True)

        elif etype == "span.outcome_evaluation_end":
            print(f"\n\n[grader: {event.get('result')}] {event.get('explanation')}\n", flush=True)

        elif etype == "session.error":
            print(f"\n[session error: {event.get('error')}]", file=sys.stderr)

        elif etype in ("backend.stream_error", "backend.stream_closed"):
            break

    print(
        "\nDone. Draft entries are in semantic_layer/draft/*.yaml — run "
        "scripts/review_draft.py (or the web UI's Profiling & Review tab) "
        "to review and merge them into the live semantic layer."
    )


if __name__ == "__main__":
    asyncio.run(main())
