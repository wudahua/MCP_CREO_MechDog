"""Lazy-loaded engineering process recipes for complex Creo operations.

Keeps default MCP system instructions and tool descriptions compact while
serving complete surface/sweep/IR recipes on demand via ``creo_get_recipe``
and MCP resource URIs ``creo://recipes/{topic}``.
"""

from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path
from typing import Any

RECIPES_DIR = Path(__file__).resolve().parent / "recipes"
INDEX_FILE = RECIPES_DIR / "index.json"
_TOPIC_RE = re.compile(r"^[a-z0-9_]{1,64}$")


@lru_cache(maxsize=1)
def _load_index_raw() -> dict[str, Any]:
    return json.loads(INDEX_FILE.read_text(encoding="utf-8"))


def list_recipes() -> dict[str, Any]:
    """Return the compact directory of all available lazy-loaded process recipes."""
    data = _load_index_raw()
    entries = [
        {
            "topic": item["topic"],
            "title": item["title"],
            "summary": item["summary"],
            "applies_to_tools": list(item.get("applies_to_tools") or ()),
            "resource_uri": f"creo://recipes/{item['topic']}",
        }
        for item in data.get("recipes") or ()
    ]
    return {
        "schema_version": data.get("schema_version", "creo-recipes/1.0"),
        "recipe_count": len(entries),
        "recipes": entries,
    }


def available_topics() -> tuple[str, ...]:
    """Return all whitelisted recipe topic names."""
    return tuple(item["topic"] for item in _load_index_raw().get("recipes") or ())


@lru_cache(maxsize=32)
def get_recipe(topic: str) -> dict[str, Any]:
    """Load one whitelisted recipe by topic name (or same-source ``skill:<rel>`` doc)."""
    if isinstance(topic, str) and topic.startswith("skill:"):
        from creo_mechdog.skill_sync import read_skill_document

        return read_skill_document(topic[len("skill:") :])
    if not isinstance(topic, str) or not _TOPIC_RE.match(topic):
        raise ValueError(
            f"Invalid recipe topic {topic!r}; available topics: {list(available_topics())}"
        )
    index = {item["topic"]: item for item in _load_index_raw().get("recipes") or ()}
    entry = index.get(topic)
    if entry is None:
        raise ValueError(
            f"Unknown recipe topic {topic!r}; available topics: {sorted(index.keys())}"
        )
    filename = entry["file"]
    target = (RECIPES_DIR / filename).resolve()
    if target.parent != RECIPES_DIR.resolve() or not target.is_file():
        raise ValueError(f"Recipe file for topic {topic!r} is unavailable")
    content = target.read_text(encoding="utf-8")
    return {
        "topic": entry["topic"],
        "title": entry["title"],
        "summary": entry["summary"],
        "applies_to_tools": list(entry.get("applies_to_tools") or ()),
        "resource_uri": f"creo://recipes/{entry['topic']}",
        "content_markdown": content,
    }
