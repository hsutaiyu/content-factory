#!/usr/bin/env python3
"""Content Factory — shared stdlib loader for `factory.json`.

Centralizes desk naming, port defaults, and actor display names so every script
(`execute_specialist.py`, `factory_server.py`) and the Copy Desk UI adapt to any
author or coordinator name without editing source code.
"""

from __future__ import annotations

import json
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
CONFIG_FILE = REPO / "factory.json"

CANONICAL_ACTORS = ("author", "coordinator", "researcher", "writer", "editor")

DEFAULT_CONFIG = {
    "desk_name": "The Copy Desk",
    "port": 8765,
    "actors": {
        "author": {"name": "Author", "profile": "constitution/author-profile.md"},
        "coordinator": {"name": "Nora"},
        "researcher": {"name": "Vera"},
        "writer": {"name": "Lyra"},
        "editor": {"name": "Ada"},
    },
}

STATIC_ALIASES = {
    "editor-in-chief": "author",
    "human": "author",
    "user": "author",
    "orchestrator": "coordinator",
    "lead": "coordinator",
    "desk": "coordinator",
    "nora": "coordinator",
    "vera": "researcher",
    "lyra": "writer",
    "ada": "editor",
}


def load_config(repo: Path | None = None) -> dict:
    """Return merged factory.json config with safe defaults."""
    base = repo or REPO
    cfg_path = base / "factory.json"
    raw = {}
    if cfg_path.is_file():
        try:
            loaded = json.loads(cfg_path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                raw = loaded
        except (OSError, ValueError):
            raw = {}

    actors_out = {}
    raw_actors = raw.get("actors") if isinstance(raw.get("actors"), dict) else {}
    for key, defaults in DEFAULT_CONFIG["actors"].items():
        entry = raw_actors.get(key) if isinstance(raw_actors.get(key), dict) else {}
        merged = dict(defaults)
        if isinstance(entry.get("name"), str) and entry["name"].strip():
            merged["name"] = entry["name"].strip()
        if key == "author" and isinstance(entry.get("profile"), str) and entry["profile"].strip():
            merged["profile"] = entry["profile"].strip()
        actors_out[key] = merged

    desk_name = raw.get("desk_name")
    if not isinstance(desk_name, str) or not desk_name.strip():
        desk_name = DEFAULT_CONFIG["desk_name"]
    else:
        desk_name = desk_name.strip()

    try:
        port = int(raw.get("port", DEFAULT_CONFIG["port"]))
    except (TypeError, ValueError):
        port = DEFAULT_CONFIG["port"]

    return {
        "desk_name": desk_name,
        "port": port,
        "actors": actors_out,
    }


def save_config(cfg: dict, repo: Path | None = None) -> Path:
    base = repo or REPO
    cfg_path = base / "factory.json"
    cfg_path.write_text(json.dumps(cfg, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return cfg_path


def actor_name(key: str, cfg: dict | None = None) -> str:
    c = cfg or load_config()
    norm = normalize_actor(key, c)
    info = (c.get("actors") or {}).get(norm)
    if isinstance(info, dict) and info.get("name"):
        return str(info["name"])
    return norm[:1].upper() + norm[1:] if norm else "Unknown"


def normalize_actor(raw, cfg: dict | None = None) -> str:
    if raw is None:
        return "unknown"
    key = str(raw).strip().lower()
    if not key:
        return "unknown"
    if key in CANONICAL_ACTORS:
        return key
    c = cfg or load_config()
    for canonical, info in (c.get("actors") or {}).items():
        if isinstance(info, dict):
            disp = str(info.get("name") or "").strip().lower()
            if disp and key == disp:
                return canonical
    return STATIC_ALIASES.get(key, key)


def author_profile_relpath(cfg: dict | None = None) -> str:
    c = cfg or load_config()
    return str(((c.get("actors") or {}).get("author") or {}).get("profile") or "constitution/author-profile.md")


def actor_tuples(cfg: dict | None = None) -> list[tuple[str, str, str]]:
    c = cfg or load_config()
    author_nm = actor_name("author", c)
    coord_nm = actor_name("coordinator", c)
    res_nm = actor_name("researcher", c)
    wr_nm = actor_name("writer", c)
    ed_nm = actor_name("editor", c)
    return [
        ("author", author_nm, "Author & editor-in-chief: sets briefs and marks proofs stet or dele"),
        ("coordinator", coord_nm, "Coordinator: preps context, passes handoffs, and tracks rounds"),
        ("researcher", res_nm, "Researcher: finds primary sources and verifies claims"),
        ("writer", wr_nm, f"Writer: drafts and revises as {author_nm}"),
        ("editor", ed_nm, "Editor: independently verifies claims and reviews craft"),
    ]
