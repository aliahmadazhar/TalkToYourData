"""Loads and validates the env vars the backend needs. Raises at import time
with a clear message if something required is missing, instead of failing
deep inside a request handler.
"""

import os

from dotenv import load_dotenv

load_dotenv()

REQUIRED = [
    "ANTHROPIC_API_KEY",
    "MANAGED_AGENTS_ENVIRONMENT_ID",
    "MANAGED_AGENTS_ORCHESTRATOR_AGENT_ID",
    "MANAGED_AGENTS_VAULT_ID",
    "MANAGED_AGENTS_MEMORY_STORE_ID",
]


def _require(name: str) -> str:
    value = os.environ.get(name)
    if not value:
        raise RuntimeError(
            f"{name} is not set. Run `python scripts/setup_agents.py` first, "
            "or set it in .env."
        )
    return value


class Settings:
    def __init__(self) -> None:
        self.anthropic_api_key = _require("ANTHROPIC_API_KEY")
        self.environment_id = _require("MANAGED_AGENTS_ENVIRONMENT_ID")
        self.orchestrator_agent_id = _require("MANAGED_AGENTS_ORCHESTRATOR_AGENT_ID")
        self.vault_id = _require("MANAGED_AGENTS_VAULT_ID")
        self.memory_store_id = _require("MANAGED_AGENTS_MEMORY_STORE_ID")


_settings: Settings | None = None


def get_settings() -> Settings:
    global _settings
    if _settings is None:
        _settings = Settings()
    return _settings
