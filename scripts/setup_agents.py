"""One-time setup: creates the Managed Agents Environment, Agents (orchestrator +
NetSuite query planner), Vault (+ NetSuite MCP credential), and Memory Store.

Run once per environment (local dev, staging, ...). Re-running is safe but will
create duplicate resources — delete/archive the old ones first if you want a
clean slate, or just keep the printed IDs from the first run.

Usage:
    python scripts/setup_agents.py
"""

import os
import sys

import anthropic
from dotenv import find_dotenv, load_dotenv, set_key

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from agents_config import (  # noqa: E402
    NETSUITE_PLANNER_SYSTEM_PROMPT,
    ORCHESTRATOR_SYSTEM_PROMPT,
    build_orchestrator_tools,
)

ENV_PATH = find_dotenv(usecwd=True) or ".env"
load_dotenv(ENV_PATH)


def main() -> None:
    if not os.environ.get("ANTHROPIC_API_KEY"):
        print(
            "ANTHROPIC_API_KEY is not set. Set it in .env (see .env.example) "
            "or export it before running this script.",
            file=sys.stderr,
        )
        sys.exit(1)

    client = anthropic.Anthropic()

    print("Creating environment...")
    environment = client.beta.environments.create(
        name="talktoyourdata-dev",
        config={
            "type": "cloud",
            "networking": {"type": "limited", "allow_mcp_servers": True},
        },
    )
    print(f"  environment_id = {environment.id}")

    print("Creating NetSuite Query Planner subagent...")
    planner = client.beta.agents.create(
        name="NetSuite Query Planner",
        description=(
            "Turns a question + schema/glossary context into a SuiteQL query "
            "or saved-search plan. Give it the exact question and all "
            "relevant context in one message — it has no other tools."
        ),
        model="claude-haiku-4-5",
        system=NETSUITE_PLANNER_SYSTEM_PROMPT,
    )
    print(f"  agent_id = {planner.id}")

    netsuite_mcp_url = os.environ.get("NETSUITE_MCP_URL")
    if not netsuite_mcp_url:
        print(
            "  NOTE: NETSUITE_MCP_URL is not set — creating the orchestrator "
            "WITHOUT the NetSuite MCP server wired in. Set NETSUITE_MCP_URL "
            "and NETSUITE_MCP_* credentials in .env, then re-run this "
            "script (or update the agent directly) once you have a NetSuite "
            "account with the AI Connector Service / MCP Standard Tools "
            "SuiteApp enabled.",
        )

    print("Creating orchestrator agent...")
    orchestrator_kwargs = dict(
        name="Orchestrator",
        description="Top-level data assistant. Answers user questions using NetSuite data.",
        model="claude-opus-5",
        system=ORCHESTRATOR_SYSTEM_PROMPT,
        tools=build_orchestrator_tools(netsuite_mcp_url),
        multiagent={"type": "coordinator", "agents": [planner.id]},
    )
    if netsuite_mcp_url:
        orchestrator_kwargs["mcp_servers"] = [
            {"type": "url", "name": "netsuite", "url": netsuite_mcp_url}
        ]

    orchestrator = client.beta.agents.create(**orchestrator_kwargs)
    print(f"  agent_id = {orchestrator.id}")

    print("Creating vault...")
    vault = client.beta.vaults.create(display_name="talktoyourdata-dev")
    print(f"  vault_id = {vault.id}")

    if netsuite_mcp_url and os.environ.get("NETSUITE_MCP_ACCESS_TOKEN"):
        print("Adding NetSuite MCP credential to vault...")
        auth = {
            "type": "mcp_oauth",
            "mcp_server_url": netsuite_mcp_url,
            "access_token": os.environ["NETSUITE_MCP_ACCESS_TOKEN"],
        }
        refresh_token = os.environ.get("NETSUITE_MCP_REFRESH_TOKEN")
        token_endpoint = os.environ.get("NETSUITE_MCP_TOKEN_ENDPOINT")
        client_id = os.environ.get("NETSUITE_MCP_CLIENT_ID")
        client_secret = os.environ.get("NETSUITE_MCP_CLIENT_SECRET")
        if refresh_token and token_endpoint and client_id:
            refresh = {
                "refresh_token": refresh_token,
                "client_id": client_id,
                "token_endpoint": token_endpoint,
            }
            if client_secret:
                refresh["token_endpoint_auth"] = {
                    "type": "client_secret_post",
                    "client_secret": client_secret,
                }
            else:
                refresh["token_endpoint_auth"] = {"type": "none"}
            auth["refresh"] = refresh
        else:
            print(
                "  NOTE: no refresh token/endpoint/client_id provided — "
                "credential will work until the access token expires, then "
                "needs to be rotated manually."
            )
        client.beta.vaults.credentials.create(
            vault.id, display_name="NetSuite MCP", auth=auth
        )
    else:
        print(
            "  Skipping NetSuite MCP credential (NETSUITE_MCP_URL / "
            "NETSUITE_MCP_ACCESS_TOKEN not set) — add it later with "
            "client.beta.vaults.credentials.create(...)."
        )

    print("Creating memory store...")
    memory_store = client.beta.memory_stores.create(
        name="TalkToYourData notes",
        description=(
            "Learned corrections and in-progress notes about how to answer "
            "questions correctly (e.g. business rules, deprecated saved "
            "searches). Check this before answering; update it when the "
            "user corrects you or teaches you something new."
        ),
    )
    print(f"  memory_store_id = {memory_store.id}")

    print("\nWriting IDs to", ENV_PATH)
    set_key(ENV_PATH, "MANAGED_AGENTS_ENVIRONMENT_ID", environment.id)
    set_key(ENV_PATH, "MANAGED_AGENTS_ORCHESTRATOR_AGENT_ID", orchestrator.id)
    set_key(ENV_PATH, "MANAGED_AGENTS_NETSUITE_PLANNER_AGENT_ID", planner.id)
    set_key(ENV_PATH, "MANAGED_AGENTS_VAULT_ID", vault.id)
    set_key(ENV_PATH, "MANAGED_AGENTS_MEMORY_STORE_ID", memory_store.id)

    print("\nDone. Run scripts/test_chat_cli.py to try it out.")


if __name__ == "__main__":
    main()
