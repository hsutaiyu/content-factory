#!/usr/bin/env python3
"""Content Factory — append-only, thread-safe event log (the message board).

Events live in `events.jsonl` at the repo root, one JSON object per line:

  {"id": 12, "ts": "2027-01-01T10:02:11.000Z", "actor": "writer",
   "type": "handoff", "task_id": "t002-state-expiry-explainer", "to": "editor",
   "summary": "Draft v2 ready", "content": "...", "meta": {"artifact": "draft-v2.md"}}

Writers (the specialist adapter, coordinator, and server) append directly to the
file; readers (the server / Copy Desk UI) tail it. No database or broker needed.

Stdlib only. Python 3.9+ compatible. Usable as a module or CLI:

  python3 scripts/factory_events.py append --actor coordinator --type note --summary "hello" --content ""
  python3 scripts/factory_events.py read --since 0
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import threading
from datetime import datetime, timezone
from pathlib import Path

try:
    import fcntl  # POSIX advisory file locks; absent on Windows.
except ImportError:  # pragma: no cover
    fcntl = None

REPO = Path(__file__).resolve().parent.parent
EVENTS_FILE = REPO / "events.jsonl"

_LOCK = threading.Lock()

EVENT_TYPES = (
    "status", "handoff", "artifact", "question", "answer",
    "decision", "note", "flag", "call", "archive",
)

META_KEYS = frozenset({
    "artifact", "round", "words", "cap", "lint", "lint_errors",
    "duration_s", "verdict", "counts", "reply_to", "flag",
    "basis", "archived", "notes", "target",
})

FLAG_CATEGORIES = ("factual", "org", "publishing", "sensitive")
MAX_SUMMARY_CHARS = 120
MAX_META_BYTES = 2048


def _now_iso() -> str:
    """UTC timestamp, ISO 8601 with milliseconds and a Z suffix."""
    return (
        datetime.now(timezone.utc)
        .isoformat(timespec="milliseconds")
        .replace("+00:00", "Z")
    )


def _parse_line(raw: str):
    """Parse one JSONL line into a dict, or None if blank/corrupt."""
    raw = raw.strip()
    if not raw:
        return None
    try:
        obj = json.loads(raw)
    except (ValueError, TypeError):
        return None
    if not isinstance(obj, dict):
        return None
    return obj


def _read_raw(path: Path) -> list[dict]:
    """Return every parseable event in the file, in file order."""
    events = []
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as fh:
            for line in fh:
                obj = _parse_line(line)
                if obj is not None:
                    events.append(obj)
    except FileNotFoundError:
        pass
    return events


def _coerce_id(evt: dict) -> int:
    try:
        return int(evt.get("id"))
    except (TypeError, ValueError):
        return 0


def _next_id(events: list[dict]) -> int:
    return max((_coerce_id(e) for e in events), default=0) + 1


def _validate_summary(summary) -> str | None:
    if summary is None:
        return None
    if not isinstance(summary, str):
        raise ValueError("summary must be a string")
    cleaned = " ".join(summary.strip().splitlines()).strip()
    if not cleaned:
        return None
    if len(cleaned) > MAX_SUMMARY_CHARS:
        raise ValueError(
            f"summary exceeds {MAX_SUMMARY_CHARS} chars (got {len(cleaned)})"
        )
    return cleaned


def _validate_meta(meta) -> dict | None:
    if meta is None:
        return None
    if not isinstance(meta, dict):
        raise ValueError("meta must be a JSON object")
    if not meta:
        return None
    bad_keys = sorted(k for k in meta if k not in META_KEYS)
    if bad_keys:
        raise ValueError(f"unsupported meta key(s): {', '.join(bad_keys)}")
    if "flag" in meta and meta["flag"] is not None:
        if meta["flag"] not in FLAG_CATEGORIES:
            raise ValueError(
                f"meta.flag must be one of {FLAG_CATEGORIES}, got {meta['flag']!r}"
            )
    try:
        encoded = json.dumps(meta, ensure_ascii=False).encode("utf-8")
    except (TypeError, ValueError) as exc:
        raise ValueError(f"meta is not JSON-serialisable: {exc}")
    if len(encoded) > MAX_META_BYTES:
        raise ValueError(f"meta exceeds {MAX_META_BYTES} bytes (got {len(encoded)})")
    return meta


def append_event(
    actor: str,
    type: str,
    content: str = "",
    task_id: str | None = None,
    event_id: int | None = None,
    to: str | None = None,
    summary: str | None = None,
    meta: dict | None = None,
) -> dict:
    """Append one event to `events.jsonl` and return the stored dict."""
    if not actor or not str(actor).strip():
        raise ValueError("actor is required")
    if not type or not str(type).strip():
        raise ValueError("type is required")
    if content is None:
        content = ""
    if not isinstance(content, str):
        content = str(content)

    clean_summary = _validate_summary(summary)
    clean_meta = _validate_meta(meta)

    path = EVENTS_FILE
    path.parent.mkdir(parents=True, exist_ok=True)

    with _LOCK:
        fd = os.open(str(path), os.O_RDWR | os.O_CREAT | os.O_APPEND, 0o644)
        try:
            if fcntl is not None:
                fcntl.flock(fd, fcntl.LOCK_EX)
            try:
                with open(path, "r", encoding="utf-8", errors="replace") as fh:
                    existing = [e for e in (_parse_line(ln) for ln in fh) if e is not None]
                new_id = _next_id(existing) if event_id is None else int(event_id)
                if event_id is not None:
                    new_id = max(new_id, _next_id(existing))
                event = {
                    "id": new_id,
                    "ts": _now_iso(),
                    "actor": str(actor).strip(),
                    "type": str(type).strip(),
                    "task_id": (str(task_id).strip() if task_id not in (None, "") else None),
                    "content": content,
                }
                if to not in (None, ""):
                    event["to"] = str(to).strip()
                if clean_summary is not None:
                    event["summary"] = clean_summary
                if clean_meta is not None:
                    event["meta"] = clean_meta
                payload = (json.dumps(event, ensure_ascii=False) + "\n").encode("utf-8")
                written = 0
                while written < len(payload):
                    written += os.write(fd, payload[written:])
                os.fsync(fd)
                return event
            finally:
                if fcntl is not None:
                    fcntl.flock(fd, fcntl.LOCK_UN)
        finally:
            os.close(fd)


def read_events(since: int = 0) -> list[dict]:
    """Return events with `id >= since`, ascending by id."""
    try:
        threshold = int(since)
    except (TypeError, ValueError):
        threshold = 0
    events = _read_raw(EVENTS_FILE)
    events = [e for e in events if _coerce_id(e) >= threshold]
    events.sort(key=_coerce_id)
    return events


def read_events_after(last_id: int = 0) -> list[dict]:
    """Return events with `id > last_id` (polling semantics), ascending by id."""
    return read_events(since=_int_or_zero(last_id) + 1)


def last_event_id() -> int:
    """Highest id currently in the log (0 when empty)."""
    return _next_id(_read_raw(EVENTS_FILE)) - 1


def _int_or_zero(value) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return 0


def _cli(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Read or append factory events.")
    sub = ap.add_subparsers(dest="cmd")

    p_append = sub.add_parser("append", help="append one event")
    p_append.add_argument("--actor", required=True)
    p_append.add_argument("--type", required=True, dest="type", help=" | ".join(EVENT_TYPES))
    p_append.add_argument("--content", default="", help="optional longer body")
    p_append.add_argument("--summary", default=None, help="one-line headline (<= 120 chars)")
    p_append.add_argument("--meta", default=None, help="JSON object of whitelisted metadata")
    p_append.add_argument("--task-id", default=None)
    p_append.add_argument("--to", default=None, help="recipient actor (optional)")

    p_read = sub.add_parser("read", help="print events as JSON")
    p_read.add_argument("--since", type=int, default=0, help="minimum event id (inclusive)")

    args = ap.parse_args(argv)
    if args.cmd == "append":
        meta_obj = None
        if args.meta:
            try:
                meta_obj = json.loads(args.meta)
            except ValueError as exc:
                print(json.dumps({"ok": False, "error": f"invalid --meta JSON: {exc}"}), file=sys.stderr)
                return 2
        try:
            evt = append_event(
                args.actor, args.type, args.content, args.task_id,
                to=args.to, summary=args.summary, meta=meta_obj,
            )
        except ValueError as exc:
            print(json.dumps({"ok": False, "error": str(exc)}), file=sys.stderr)
            return 2
        print(json.dumps(evt, ensure_ascii=False))
        return 0
    if args.cmd == "read":
        print(json.dumps(read_events(since=args.since), ensure_ascii=False, indent=2))
        return 0
    ap.print_help()
    return 2


if __name__ == "__main__":
    sys.exit(_cli())
