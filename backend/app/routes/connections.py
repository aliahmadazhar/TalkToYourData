"""Data-source connection management.

Connecting NetSuite from the UI does two things: (1) stores the OAuth
credential in the Vault, and (2) wires the NetSuite MCP server onto the
orchestrator Agent (mcp_servers + mcp_toolset) if it isn't already there —
so connecting is a single UI action, no re-running scripts/setup_agents.py
or restarting the backend required. The Agent object itself is the source
of truth for "is NetSuite connected" — nothing about the connection is
stored locally.

NOTE: this accepts NetSuite MCP OAuth credentials you've already obtained
(via NetSuite's AI Connector Service setup — enable the MCP Standard Tools
SuiteApp for a role, register an OAuth client). It does NOT implement the
interactive OAuth authorization-code redirect dance (browser redirect ->
NetSuite consent -> callback) — that needs a registered OAuth client with a
callback URL in NetSuite first. Paste in the access token (and ideally
refresh credentials) you already have; swap in a redirect flow later once
a NetSuite OAuth client exists to test against.
"""

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from backend.app.config import get_settings
from backend.app.managed_agents import get_client, get_netsuite_mcp_url

router = APIRouter(prefix="/connections", tags=["connections"])


class NetSuiteCredentialRequest(BaseModel):
    mcp_url: str
    access_token: str
    refresh_token: str | None = None
    client_id: str | None = None
    client_secret: str | None = None
    token_endpoint: str | None = None


@router.get("/netsuite")
async def netsuite_status() -> dict:
    url = await get_netsuite_mcp_url()
    return {"connected": url is not None, "mcp_url": url}


@router.post("/netsuite")
async def connect_netsuite(body: NetSuiteCredentialRequest) -> dict:
    settings = get_settings()
    client = get_client()

    # 1. Store/rotate the credential in the vault.
    auth: dict = {
        "type": "mcp_oauth",
        "mcp_server_url": body.mcp_url,
        "access_token": body.access_token,
    }
    if body.refresh_token and body.token_endpoint and body.client_id:
        refresh: dict = {
            "refresh_token": body.refresh_token,
            "client_id": body.client_id,
            "token_endpoint": body.token_endpoint,
        }
        refresh["token_endpoint_auth"] = (
            {"type": "client_secret_post", "client_secret": body.client_secret}
            if body.client_secret
            else {"type": "none"}
        )
        auth["refresh"] = refresh

    try:
        await client.beta.vaults.credentials.create(
            settings.vault_id, display_name="NetSuite MCP", auth=auth
        )
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=502, detail=f"Failed to store credential: {exc}") from exc

    # 2. Wire the MCP server onto the orchestrator agent, if not already there.
    agent = await client.beta.agents.retrieve(settings.orchestrator_agent_id)
    existing_mcp_servers = agent.mcp_servers or []
    already_wired = any(s.name == "netsuite" for s in existing_mcp_servers)

    if not already_wired:
        new_mcp_servers = [
            *[s.model_dump(mode="json") for s in existing_mcp_servers],
            {"type": "url", "name": "netsuite", "url": body.mcp_url},
        ]
        existing_tools = [t.model_dump(mode="json") for t in (agent.tools or [])]
        has_toolset = any(t.get("type") == "mcp_toolset" and t.get("mcp_server_name") == "netsuite" for t in existing_tools)
        new_tools = existing_tools if has_toolset else [
            *existing_tools,
            {"type": "mcp_toolset", "mcp_server_name": "netsuite"},
        ]
        try:
            await client.beta.agents.update(
                settings.orchestrator_agent_id,
                version=agent.version,
                mcp_servers=new_mcp_servers,
                tools=new_tools,
            )
        except Exception as exc:  # noqa: BLE001
            raise HTTPException(
                status_code=502,
                detail=(
                    "Credential stored, but failed to wire the MCP server "
                    f"onto the orchestrator agent: {exc}"
                ),
            ) from exc

    return {
        "status": "connected",
        "mcp_server_wired": True,
        "was_already_wired": already_wired,
    }
