"""Handles write_semantic_layer_draft tool calls, plus the shared
draft-review logic used by both scripts/review_draft.py (CLI) and
backend/app/routes/semantic_layer.py (UI). Draft writes only ever touch
semantic_layer/draft/*.yaml — approve()/decline() are the only paths that
touch the live semantic_layer/*.yaml files.
"""

from pathlib import Path
from typing import Any

import yaml

from semantic_layer.lookup import get_all as get_all_live

_DIR = Path(__file__).parent
_DRAFT_DIR = _DIR / "draft"
CATEGORIES = ("tables", "metrics", "glossary")


def _live_path(category: str) -> Path:
    return _DIR / f"{category}.yaml"


def _draft_path(category: str) -> Path:
    if category not in CATEGORIES:
        raise ValueError(f"Unknown category '{category}', must be one of {CATEGORIES}")
    return _DRAFT_DIR / f"{category}.yaml"


def _load(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    data = yaml.safe_load(path.read_text())
    return data if isinstance(data, dict) else {}


def _save(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(yaml.safe_dump(data, sort_keys=True, allow_unicode=True))


def write_draft(category: str, key: str, value: dict[str, Any]) -> str:
    path = _draft_path(category)
    data = _load(path)
    data[key] = value
    _save(path, data)
    return f"Wrote draft entry '{key}' to {category}.yaml (pending human review, not yet live)."


def handle_custom_tool_use(tool_name: str, tool_input: dict[str, Any]) -> str:
    if tool_name != "write_semantic_layer_draft":
        raise ValueError(f"Unknown custom tool: {tool_name}")
    return write_draft(
        category=tool_input["category"],
        key=tool_input["key"],
        value=tool_input["value"],
    )


def list_pending() -> dict[str, dict[str, dict[str, Any]]]:
    """Returns, per category, every draft entry whose value differs from
    (or is absent from) live: {category: {key: {"live": ..|None, "draft": ..}}}.
    Entries already identical to live are dropped silently as a side effect
    (nothing to review), mirroring review_draft.py's old auto-clear behavior.
    """
    pending: dict[str, dict[str, dict[str, Any]]] = {}
    for category in CATEGORIES:
        draft_path = _draft_path(category)
        draft = _load(draft_path)
        live = get_all_live(category)
        changed = False
        category_pending: dict[str, dict[str, Any]] = {}
        for key in list(draft.keys()):
            if draft[key] == live.get(key):
                del draft[key]
                changed = True
                continue
            category_pending[key] = {"live": live.get(key), "draft": draft[key]}
        if changed:
            _save(draft_path, draft)
        if category_pending:
            pending[category] = category_pending
    return pending


def approve(category: str, key: str) -> None:
    draft_path = _draft_path(category)
    live_path = _live_path(category)
    draft = _load(draft_path)
    if key not in draft:
        raise KeyError(f"No draft entry '{key}' in {category}")
    live = _load(live_path)
    live[key] = draft.pop(key)
    _save(live_path, live)
    _save(draft_path, draft)


def decline(category: str, key: str) -> None:
    draft_path = _draft_path(category)
    draft = _load(draft_path)
    if key not in draft:
        raise KeyError(f"No draft entry '{key}' in {category}")
    del draft[key]
    _save(draft_path, draft)
