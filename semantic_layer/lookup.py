"""Loads semantic_layer/*.yaml and answers the orchestrator agent's
lookup_schema / lookup_metric / lookup_glossary_term custom tool calls.

Files are re-read on every call rather than cached — they're small, and this
keeps hand-edits during dev visible immediately without a restart.
"""

import json
from pathlib import Path
from typing import Any

import yaml

_DIR = Path(__file__).parent


def _load(filename: str) -> dict[str, Any]:
    path = _DIR / filename
    data = yaml.safe_load(path.read_text()) or {}
    if not isinstance(data, dict):
        raise ValueError(f"{path} must contain a YAML mapping at the top level")
    return data


def get_table(name: str) -> dict[str, Any] | None:
    return _load("tables.yaml").get(name)


def get_metric(name: str) -> dict[str, Any] | None:
    return _load("metrics.yaml").get(name)


def get_glossary_term(name: str) -> dict[str, Any] | None:
    return _load("glossary.yaml").get(name)


def get_all(category: str) -> dict[str, Any]:
    """category is 'tables' | 'metrics' | 'glossary'."""
    return _load(f"{category}.yaml")


def handle_custom_tool_use(tool_name: str, tool_input: dict[str, Any]) -> str:
    """Returns the text to send back as the tool_result content."""
    if tool_name == "lookup_schema":
        table = tool_input.get("table", "")
        result = get_table(table)
        if result is None:
            return (
                f"No entry for table '{table}' in the semantic layer yet. "
                "Ask the user for details, or note that this table hasn't "
                "been profiled yet."
            )
        return json.dumps(result)

    if tool_name == "lookup_metric":
        metric = tool_input.get("metric", "")
        result = get_metric(metric)
        if result is None:
            return (
                f"No entry for metric '{metric}' in the semantic layer yet. "
                "Ask the user to define it, or state your assumed "
                "definition explicitly before using it."
            )
        return json.dumps(result)

    if tool_name == "lookup_glossary_term":
        term = tool_input.get("term", "")
        result = get_glossary_term(term)
        if result is None:
            return (
                f"No glossary entry for '{term}' yet. Ask the user what "
                "they mean, or state your assumed definition explicitly."
            )
        return json.dumps(result)

    raise ValueError(f"Unknown custom tool: {tool_name}")
