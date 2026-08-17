"""Terminal chat loop against the orchestrator agent — the fastest way to
verify the Managed Agents + NetSuite MCP loop works before any web backend
or UI exists.

Usage:
    python scripts/test_chat_cli.py                  # interactive
    python scripts/test_chat_cli.py "your question"  # single turn, then exit
"""

import os
import sys

import anthropic
from dotenv import load_dotenv

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from semantic_layer.lookup import handle_custom_tool_use  # noqa: E402

load_dotenv()

REQUIRED_ENV_VARS = [
    "ANTHROPIC_API_KEY",
    "MANAGED_AGENTS_ENVIRONMENT_ID",
    "MANAGED_AGENTS_ORCHESTRATOR_AGENT_ID",
    "MANAGED_AGENTS_VAULT_ID",
    "MANAGED_AGENTS_MEMORY_STORE_ID",
]


def _check_env() -> None:
    missing = [name for name in REQUIRED_ENV_VARS if not os.environ.get(name)]
    if missing:
        print(
            "Missing required env vars: "
            + ", ".join(missing)
            + "\nRun `python scripts/setup_agents.py` first.",
            file=sys.stderr,
        )
        sys.exit(1)


def _run_turn(client: anthropic.Anthropic, session_id: str, user_text: str) -> None:
    with client.beta.sessions.events.stream(session_id=session_id) as stream:
        client.beta.sessions.events.send(
            session_id=session_id,
            events=[
                {
                    "type": "user.message",
                    "content": [{"type": "text", "text": user_text}],
                }
            ],
        )

        printed_prefix = False
        for event in stream:
            if event.type == "agent.message":
                if not printed_prefix:
                    print("\nassistant> ", end="", flush=True)
                    printed_prefix = True
                for block in event.content:
                    if block.type == "text":
                        print(block.text, end="", flush=True)

            elif event.type == "agent.thread_message_sent":
                print(f"\n[delegating to {event.to_agent_name}...]", flush=True)

            elif event.type == "agent.custom_tool_use":
                print(
                    f"\n[tool call: {event.name}({event.input})]",
                    flush=True,
                )
                try:
                    result_text = handle_custom_tool_use(event.name, event.input)
                    is_error = False
                except Exception as exc:  # noqa: BLE001
                    result_text = f"Error: {exc}"
                    is_error = True
                client.beta.sessions.events.send(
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

            elif event.type == "session.error":
                print(f"\n[session error: {event.error}]", file=sys.stderr)
                break

            elif event.type == "session.status_idle":
                if event.stop_reason.type != "requires_action":
                    break

            elif event.type == "session.status_terminated":
                print("\n[session terminated]", flush=True)
                break

        print()  # trailing newline after the streamed answer


def main() -> None:
    _check_env()
    client = anthropic.Anthropic()

    session = client.beta.sessions.create(
        agent=os.environ["MANAGED_AGENTS_ORCHESTRATOR_AGENT_ID"],
        environment_id=os.environ["MANAGED_AGENTS_ENVIRONMENT_ID"],
        vault_ids=[os.environ["MANAGED_AGENTS_VAULT_ID"]],
        resources=[
            {
                "type": "memory_store",
                "memory_store_id": os.environ["MANAGED_AGENTS_MEMORY_STORE_ID"],
            }
        ],
        title="CLI test session",
    )
    print(f"session_id = {session.id}")
    print(
        "trace: https://platform.claude.com/workspaces/default/sessions/"
        f"{session.id}  (swap 'default' for your workspace ID if needed)\n"
    )

    if len(sys.argv) > 1:
        _run_turn(client, session.id, " ".join(sys.argv[1:]))
        return

    print("Interactive mode — type a question, or 'exit' to quit.\n")
    while True:
        try:
            user_text = input("you> ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            break
        if not user_text:
            continue
        if user_text.lower() in {"exit", "quit"}:
            break
        _run_turn(client, session.id, user_text)


if __name__ == "__main__":
    main()
