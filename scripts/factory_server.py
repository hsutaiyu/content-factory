#!/usr/bin/env python3
"""Content Factory — local Copy Desk server (stdlib only, Python 3.9+).

Reads task artifacts off disk, tails the shared append-only event log, derives
whose-turn task states and trust stats, and receives Author decisions, wire
messages, and archive toggles.

  GET  /                         -> dashboard/index.html
  GET  /api/state                -> {"desk_name", "tasks", "events", "actors", "stages", "stats", "now"}
  GET  /api/events?since=N       -> {"events", "since", "last_id"}
  GET  /api/artifact?task=&file= -> {"ok", "task_id", "file", "kind", "text", "bytes"}
  POST /api/events               -> {actor, type, content, summary?, meta?, task_id?, to?}
  POST /api/decision             -> {task_id, verdict, comment?}
  POST /api/archive              -> {task_id, archived: bool}

Binds 127.0.0.1:8765 (configurable in factory.json). Run:
  python3 scripts/factory_server.py
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import sys
import threading
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

SCRIPTS_DIR = Path(__file__).resolve().parent
REPO = SCRIPTS_DIR.parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import factory_config  # noqa: E402
import factory_events  # noqa: E402
import factory_lint    # noqa: E402

HOST = "127.0.0.1"
PORT = factory_config.load_config().get("port", 8765)

DASHBOARD_DIR = REPO / "dashboard"
DASHBOARD_FILE = DASHBOARD_DIR / "index.html"
STATIC_ASSETS = {
    "/icon.svg": ("icon.svg", "image/svg+xml"),
    "/icon-alert.svg": ("icon-alert.svg", "image/svg+xml"),
    "/apple-touch-icon.png": ("apple-touch-icon.png", "image/png"),
    "/favicon.ico": ("favicon.ico", "image/x-icon"),
}
TASKS_DIR = REPO / "tasks"
DEMO_WIRE_FILE = TASKS_DIR / "demo-wire.jsonl"
MAX_BODY = 1_000_000
MAX_ARTIFACT = 2 * 1024 * 1024
ARTIFACT_KINDS = {".md": "markdown", ".markdown": "markdown", ".json": "json"}
RUNNING_STALE_SECONDS = 2 * 60 * 60
UI_ALLOWED_EVENT_TYPES = ("note", "question", "answer")

STAGES = ("intake", "research", "draft", "review", "done")

DECISION_VERDICTS = {
    "accept": "accept", "accepted": "accept",
    "iterate": "iterate", "iterated": "iterate",
    "revise": "iterate", "revision": "iterate",
}

_WRITE_LOCK = threading.Lock()
_LINT_CACHE: dict[tuple[str, float, float], dict] = {}


def ensure_events_seeded() -> None:
    """Seed events.jsonl from tasks/demo-wire.jsonl on first run if absent."""
    if not factory_events.EVENTS_FILE.exists() and DEMO_WIRE_FILE.is_file():
        factory_events.EVENTS_FILE.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(DEMO_WIRE_FILE, factory_events.EVENTS_FILE)


def now_iso() -> str:
    return (
        datetime.now(timezone.utc)
        .isoformat(timespec="milliseconds")
        .replace("+00:00", "Z")
    )


def mtime_iso(ts: float) -> str:
    return (
        datetime.fromtimestamp(ts, timezone.utc)
        .isoformat(timespec="seconds")
        .replace("+00:00", "Z")
    )


def parse_iso_ts(ts_str) -> float:
    if not ts_str or not isinstance(ts_str, str):
        return 0.0
    try:
        s = ts_str.strip()
        if s.endswith("Z"):
            s = s[:-1] + "+00:00"
        return datetime.fromisoformat(s).timestamp()
    except ValueError:
        return 0.0


def actor_key(actor) -> str:
    return factory_config.normalize_actor(actor)


def actor_display(key: str) -> str:
    return factory_config.actor_name(key)


def _read_text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except (OSError, ValueError):
        return ""


def _count_note_items(comment: str) -> int:
    if not comment:
        return 0
    return len([ln.strip() for ln in comment.splitlines() if ln.strip()])


def _truncate_summary(text: str, limit: int = 90) -> str:
    first = " ".join((text or "").strip().splitlines()[:1]).strip()
    if len(first) <= limit:
        return first
    return first[: limit - 1].rstrip() + "…"


# --------------------------------------------------------------------------- #
# task artifact parsing & caching
# --------------------------------------------------------------------------- #

def _versioned_files(task_dir: Path, prefix: str, suffix: str) -> list[tuple[int, Path]]:
    found = []
    for p in task_dir.iterdir():
        if not p.is_file():
            continue
        if p.name == f"{prefix}{suffix}":
            found.append((1, p))
        else:
            m = re.fullmatch(rf"{re.escape(prefix)}-v(\d+){re.escape(suffix)}", p.name)
            if m:
                found.append((int(m.group(1)), p))
    found.sort(key=lambda pair: (pair[0], pair[1].name))
    return found


def _latest_versioned(task_dir: Path, prefix: str, suffix: str) -> tuple[int, Path | None]:
    items = _versioned_files(task_dir, prefix, suffix)
    return items[-1] if items else (0, None)


def task_title(task_dir: Path) -> str:
    candidates = [task_dir / "brief.md"]
    _, latest_draft = _latest_versioned(task_dir, "draft", ".md")
    if latest_draft is not None:
        candidates.append(latest_draft)
    for path in candidates:
        text = _read_text(path)
        _, body = factory_lint.parse_brief_meta(text)
        for line in body.splitlines():
            line = line.strip()
            if line.startswith("#"):
                title = line.lstrip("#").strip()
                for prefix in ("Task:", "task:", "Brief:", "brief:"):
                    if title.startswith(prefix):
                        title = title[len(prefix):].strip()
                if title:
                    return title
    return task_dir.name


def parse_brief_info(task_dir: Path) -> tuple[dict, float]:
    brief_path = task_dir / "brief.md"
    if not brief_path.is_file():
        return {
            "type": None, "project": None, "project_label": None,
            "word_limit": None, "quality_bar": "done", "target": None,
        }, 0.0
    mtime = brief_path.stat().st_mtime
    text = _read_text(brief_path)
    meta, _ = factory_lint.parse_brief_meta(text)
    proj = meta.get("project")
    if isinstance(proj, str):
        proj = proj.strip().lower()
        if proj in ("", "none", "null"):
            proj = None
    else:
        proj = None
    proj_label = None
    if proj:
        cfg = factory_lint.load_project_lint_config(proj) or {}
        proj_label = str(cfg.get("label") or (proj.upper() if len(proj) <= 4 else proj)).strip()
    word_limit = factory_lint.infer_word_limit(text, meta)
    target = meta.get("target")
    target = str(target).strip() if isinstance(target, str) and target.strip() else None
    return {
        "type": meta.get("type") or None,
        "project": proj,
        "project_label": proj_label,
        "word_limit": word_limit,
        "quality_bar": meta.get("quality_bar") or "done",
        "target": target,
    }, mtime


def _cached_lint(draft_path: Path, brief_info: dict, brief_mtime: float) -> dict:
    try:
        draft_mtime = draft_path.stat().st_mtime
    except OSError:
        return {"pass": True, "word_count": 0, "errors": [], "warnings": [], "notes": []}
    key = (str(draft_path), draft_mtime, brief_mtime)
    hit = _LINT_CACHE.get(key)
    if hit is not None:
        return hit
    res = factory_lint.lint_draft(
        _read_text(draft_path),
        project=brief_info.get("project"),
        word_limit=brief_info.get("word_limit"),
        content_type=brief_info.get("type"),
    )
    if len(_LINT_CACHE) > 256:
        _LINT_CACHE.clear()
    _LINT_CACHE[key] = res
    return res


def parse_decision(task_dir: Path) -> dict | None:
    path = task_dir / "decision.md"
    if not path.is_file():
        return None
    text = _read_text(path)
    verdict = None
    comment_lines = []
    in_comment = False
    for line in text.splitlines():
        stripped = line.strip()
        low = stripped.lower()
        if not in_comment and (low.startswith("# decision:") or low.startswith("decision:")):
            if verdict is None:
                verdict = stripped.split(":", 1)[1].strip().lower() or None
            continue
        if not in_comment and low.startswith("- verdict:"):
            verdict = stripped.split(":", 1)[1].strip().lower() or verdict
            continue
        if low.startswith("## comment"):
            in_comment = True
            continue
        if in_comment and low.startswith("## "):
            in_comment = False
            continue
        if in_comment:
            comment_lines.append(line.rstrip())
    comment = "\n".join(comment_lines).strip()
    if comment.startswith("_(") and comment.endswith(")_"):
        comment = ""
    mtime = path.stat().st_mtime
    return {
        "verdict": verdict or None,
        "comment": comment,
        "ts": mtime_iso(mtime),
        "mtime": mtime,
        "file": f"tasks/{task_dir.name}/decision.md",
    }


def parse_review_info(task_dir: Path, draft_mtime: float) -> tuple[dict | None, float]:
    path = task_dir / "editorial-review.json"
    if not path.is_file():
        return None, 0.0
    mtime = path.stat().st_mtime
    try:
        obj = json.loads(_read_text(path))
    except ValueError:
        return None, mtime
    if not isinstance(obj, dict):
        return None, mtime
    raw_v = obj.get("verdict")
    verdict = raw_v.strip().lower() if isinstance(raw_v, str) and raw_v.strip() else None

    counts = {"blocker": 0, "major": 0, "minor": 0}
    issues = obj.get("issues")
    if isinstance(issues, list):
        for iss in issues:
            if isinstance(iss, dict):
                sev = str(iss.get("severity") or "").strip().lower()
                if sev in counts:
                    counts[sev] += 1

    max_arch = 0
    for p in task_dir.glob("editorial-review-v*.json"):
        m = re.fullmatch(r"editorial-review-v(\d+)\.json", p.name)
        if m:
            max_arch = max(max_arch, int(m.group(1)))

    summary = obj.get("summary")
    summary = summary.strip() if isinstance(summary, str) and summary.strip() else None

    author_notes = obj.get("author_notes")
    if not isinstance(author_notes, list) or not author_notes:
        author_notes = None

    return {
        "file": "editorial-review.json",
        "version": max_arch + 1,
        "verdict": verdict,
        "counts": counts,
        "summary": summary,
        "author_notes": author_notes,
        "current": mtime >= draft_mtime,
    }, mtime


def infer_stage(task_dir: Path, decision: dict | None, events: list[dict] | None = None) -> str:
    draft_ver, latest_draft = _latest_versioned(task_dir, "draft", ".md")
    _, latest_memo = _latest_versioned(task_dir, "research-memo", ".md")
    review_path = task_dir / "editorial-review.json"

    draft_mtime = latest_draft.stat().st_mtime if latest_draft else 0.0
    memo_mtime = latest_memo.stat().st_mtime if latest_memo else 0.0
    review_mtime = review_path.stat().st_mtime if review_path.is_file() else 0.0
    decision_mtime = decision.get("mtime", 0.0) if decision else 0.0

    # Git checkouts touch sibling files within milliseconds in alphabetical order;
    # use the wire timeline + accepted round number when mtimes are out of order.
    latest_dec_ev = 0.0
    latest_dec_round = 0
    latest_work_ev = 0.0
    for evt in (events or []):
        if evt.get("task_id") != task_dir.name:
            continue
        ets = parse_iso_ts(evt.get("ts"))
        if evt.get("type") == "decision":
            if ets >= latest_dec_ev:
                latest_dec_ev = ets
                meta = evt.get("meta") if isinstance(evt.get("meta"), dict) else {}
                try:
                    latest_dec_round = int(meta.get("round") or 0)
                except (TypeError, ValueError):
                    latest_dec_round = 0
        elif evt.get("type") in ("handoff", "artifact") and actor_key(evt.get("actor")) in ("researcher", "writer", "editor"):
            latest_work_ev = max(latest_work_ev, ets)

    dec_is_newest = (
        decision_mtime >= draft_mtime and decision_mtime >= review_mtime and decision_mtime >= memo_mtime
    ) or (
        latest_dec_ev > 0.0 and latest_dec_ev >= latest_work_ev and draft_ver <= max(latest_dec_round, draft_ver)
        and (latest_dec_round == 0 or draft_ver <= latest_dec_round)
    )

    if decision and decision.get("verdict") == "accept" and dec_is_newest:
        return "done"
    if review_path.is_file() and (review_mtime >= draft_mtime or abs(review_mtime - draft_mtime) <= 2.0):
        return "review"
    if latest_draft is not None:
        return "draft"
    if latest_memo is not None:
        return "research"
    return "intake"


def group_task_files(task_dir: Path, all_files: list[str]) -> dict[str, list[str]]:
    grouped: dict[str, list[str]] = {
        "brief": [], "research": [], "draft": [],
        "review": [], "decision": [], "other": [],
    }
    research_items = []
    draft_items = []
    review_v = []
    review_cur = []
    dec_v = []
    dec_cur = []

    for name in all_files:
        if name == "brief.md":
            grouped["brief"].append(name)
        elif name == "research-memo.md":
            research_items.append((1, name))
        elif re.fullmatch(r"research-memo-v(\d+)\.md", name):
            research_items.append((int(re.fullmatch(r"research-memo-v(\d+)\.md", name).group(1)), name))
        elif re.fullmatch(r"draft-v(\d+)\.md", name):
            draft_items.append((int(re.fullmatch(r"draft-v(\d+)\.md", name).group(1)), name))
        elif name == "editorial-review.json":
            review_cur.append(name)
        elif re.fullmatch(r"editorial-review-v(\d+)\.json", name):
            review_v.append((int(re.fullmatch(r"editorial-review-v(\d+)\.json", name).group(1)), name))
        elif name == "decision.md":
            dec_cur.append(name)
        elif re.fullmatch(r"decision-v(\d+)\.md", name):
            dec_v.append((int(re.fullmatch(r"decision-v(\d+)\.md", name).group(1)), name))
        else:
            grouped["other"].append(name)

    grouped["research"] = [n for _, n in sorted(research_items)]
    grouped["draft"] = [n for _, n in sorted(draft_items)]
    grouped["review"] = [n for _, n in sorted(review_v)] + review_cur
    grouped["decision"] = [n for _, n in sorted(dec_v)] + dec_cur
    return grouped


def _find_running_for_task(task_id: str, events: list[dict], now_ts: float) -> dict | None:
    latest_by_actor: dict[str, dict] = {}
    for evt in events:
        if evt.get("task_id") != task_id:
            continue
        ak = actor_key(evt.get("actor"))
        et = evt.get("type")
        content = str(evt.get("content") or "").strip().lower()
        if et == "status" and content.startswith("start"):
            latest_by_actor[ak] = evt
        elif et in ("handoff", "artifact") and ak in latest_by_actor:
            latest_by_actor.pop(ak, None)

    best = None
    for ak, evt in latest_by_actor.items():
        ets = parse_iso_ts(evt.get("ts"))
        if ets and (now_ts - ets) <= RUNNING_STALE_SECONDS:
            if best is None or ets > best[0]:
                best = (ets, {"actor": ak, "since": evt.get("ts")})
    return best[1] if best else None


def _earliest_author_decision(task_id: str, events: list[dict]) -> tuple[str | None, float]:
    for evt in events:
        if evt.get("task_id") == task_id and evt.get("type") == "decision" and actor_key(evt.get("actor")) == "author":
            meta = evt.get("meta") if isinstance(evt.get("meta"), dict) else {}
            v = meta.get("verdict")
            if v not in ("accept", "iterate"):
                low = str(evt.get("content") or "").strip().lower()
                v = "accept" if low.startswith(("accept", "stet")) else "iterate"
            return v, parse_iso_ts(evt.get("ts"))
    return None, 0.0


def derive_state_and_turn(
    task_id: str,
    stage: str,
    archived: bool,
    decision: dict | None,
    draft_mtime: float,
    review: dict | None,
    review_mtime: float,
    events: list[dict],
    now_ts: float,
    memo_mtime: float = 0.0,
    brief_type: str | None = None,
) -> tuple[str, str | None, dict | None]:
    if archived:
        return "archived", None, None
    if stage == "done":
        return "done", None, None

    running = _find_running_for_task(task_id, events, now_ts)
    if running:
        return "in_progress", running["actor"], running

    decision_mtime = decision.get("mtime", 0.0) if decision else 0.0
    if (
        decision and decision.get("verdict") == "iterate"
        and decision_mtime >= review_mtime and decision_mtime >= draft_mtime
        and decision_mtime >= memo_mtime
    ):
        return "sent_back", "coordinator", None

    if stage == "review":
        routed_to = None
        handed_to_author = False
        for evt in events:
            if evt.get("task_id") != task_id or evt.get("type") != "handoff":
                continue
            ets = parse_iso_ts(evt.get("ts"))
            if ets < (review_mtime - 1.0):
                continue
            ak = actor_key(evt.get("actor"))
            to_ak = actor_key(evt.get("to")) if evt.get("to") else None
            if ak == "coordinator" and to_ak in ("researcher", "writer"):
                routed_to = to_ak
                handed_to_author = False
            if to_ak == "author":
                handed_to_author = True
                routed_to = None

        if routed_to:
            return "in_progress", routed_to, None

        rv_verdict = (review or {}).get("verdict")
        rv_ver = (review or {}).get("version") or 1
        if rv_verdict in ("accept", "reject") or rv_ver >= 2 or handed_to_author:
            return "needs_you", "author", None
        return "in_progress", "coordinator", None

    if stage == "draft":
        return "in_progress", "editor", None
    if stage == "research":
        handed_to_author = False
        for evt in events:
            if evt.get("task_id") != task_id or evt.get("type") != "handoff":
                continue
            ets = parse_iso_ts(evt.get("ts"))
            if ets < (memo_mtime - 1.0):
                continue
            to_ak = actor_key(evt.get("to")) if evt.get("to") else None
            if to_ak == "author":
                handed_to_author = True
        if handed_to_author:
            return "needs_you", "author", None
        if str(brief_type or "").strip().lower() == "research":
            return "in_progress", "coordinator", None
        return "in_progress", "writer", None
    return "in_progress", "coordinator", None


def read_task(task_dir: Path, events: list[dict] | None = None, now_ts: float | None = None) -> dict:
    if events is None:
        events = factory_events.read_events(since=0)
    if now_ts is None:
        now_ts = datetime.now(timezone.utc).timestamp()

    decision = parse_decision(task_dir)
    drafts = _versioned_files(task_dir, "draft", ".md")
    draft_ver, latest_draft = drafts[-1] if drafts else (0, None)
    prev_draft = drafts[-2][1] if len(drafts) >= 2 else None
    draft_mtime = latest_draft.stat().st_mtime if latest_draft else 0.0

    memos = _versioned_files(task_dir, "research-memo", ".md")
    memo_ver, latest_memo = memos[-1] if memos else (0, None)
    memo_mtime = latest_memo.stat().st_mtime if latest_memo else 0.0

    review, review_mtime = parse_review_info(task_dir, draft_mtime)
    editorial_verdict = review["verdict"] if review else None
    stage = infer_stage(task_dir, decision, events=events)
    brief_info, brief_mtime = parse_brief_info(task_dir)
    archived = (task_dir / ".archived").is_file()

    if latest_draft is not None:
        lres = _cached_lint(latest_draft, brief_info, brief_mtime)
        draft_obj = {
            "file": latest_draft.name,
            "version": draft_ver,
            "prev": prev_draft.name if prev_draft else None,
            "words": lres.get("word_count", 0),
        }
        lint_obj = {
            "status": "pass" if lres.get("pass") else "fail",
            "errors": lres.get("errors") or [],
            "notes": (lres.get("notes") or []) + (lres.get("warnings") or []),
        }
    else:
        draft_obj = None
        lint_obj = {"status": "none", "errors": [], "notes": []}

    files = []
    latest_m = None
    for child in sorted(task_dir.iterdir(), key=lambda p: p.name):
        if child.is_file() and not child.name.startswith("."):
            files.append(child.name)
            try:
                m = child.stat().st_mtime
            except OSError:
                continue
            latest_m = m if latest_m is None else max(latest_m, m)

    files_grouped = group_task_files(task_dir, files)
    decision_history = [f for f in files_grouped["decision"] if f != "decision.md"]

    decision_mtime = decision.get("mtime", 0.0) if decision else 0.0
    verdict = None
    verdict_by = None
    decision_stale = False
    if stage == "done":
        verdict = "accept"
        verdict_by = "author"
    elif stage == "review":
        if decision and decision.get("verdict") and decision_mtime >= review_mtime:
            verdict = decision["verdict"]
            verdict_by = "author"
        elif editorial_verdict:
            verdict = editorial_verdict
            verdict_by = "editor"
            decision_stale = bool(decision)
    else:
        decision_stale = bool(decision)

    decision_out = None
    if decision:
        decision_out = {
            "verdict": decision["verdict"],
            "comment": decision["comment"],
            "ts": decision["ts"],
            "file": decision["file"],
            "stale": decision_stale,
            "history": decision_history,
        }

    state_val, turn_val, running_val = derive_state_and_turn(
        task_dir.name, stage, archived, decision, draft_mtime, review, review_mtime, events, now_ts,
        memo_mtime=memo_mtime, brief_type=brief_info.get("type"),
    )
    first_mark, _ = _earliest_author_decision(task_dir.name, events)

    return {
        "id": task_dir.name,
        "title": task_title(task_dir),
        "stage": stage,
        "verdict": verdict,
        "verdict_by": verdict_by,
        "editorial_verdict": editorial_verdict,
        "last_updated": mtime_iso(latest_m) if latest_m is not None else None,
        "files": files,
        "decision": decision_out,
        "state": state_val,
        "turn": turn_val,
        "running": running_val,
        "round": draft_ver or memo_ver,
        "brief": brief_info,
        "draft": draft_obj,
        "lint": lint_obj,
        "review": review,
        "first_mark": first_mark,
        "archived": archived,
        "files_grouped": files_grouped,
    }


def read_tasks(events: list[dict] | None = None, now_ts: float | None = None) -> list[dict]:
    if not TASKS_DIR.is_dir():
        return []
    tasks = []
    for child in sorted(TASKS_DIR.iterdir(), key=lambda p: p.name):
        if child.is_dir() and not child.name.startswith("."):
            try:
                tasks.append(read_task(child, events=events, now_ts=now_ts))
            except OSError:
                continue
    return tasks


# --------------------------------------------------------------------------- #
# state & stats
# --------------------------------------------------------------------------- #

def build_actors(events: list[dict], now_ts: float, cfg: dict | None = None) -> dict[str, dict]:
    c = cfg or factory_config.load_config()
    actors = {}
    for key, name, role in factory_config.actor_tuples(c):
        actors[key] = {
            "key": key, "name": name, "role": role,
            "status": "idle", "state": "idle", "type": None,
            "task_id": None, "ts": None, "event_id": None,
        }
    for evt in events:
        key = factory_config.normalize_actor(evt.get("actor"), c)
        slot = actors.get(key)
        if slot is None:
            slot = {
                "key": key, "name": factory_config.actor_name(key, c), "role": "actor",
                "status": "idle", "state": "idle", "type": None,
                "task_id": None, "ts": None, "event_id": None,
            }
            actors[key] = slot
        content = str(evt.get("summary") or evt.get("content") or "").strip()
        etype = evt.get("type")
        ets = parse_iso_ts(evt.get("ts"))
        state = "active"
        if etype == "status" and str(evt.get("content") or "").strip().lower().startswith("start"):
            if ets and (now_ts - ets) <= RUNNING_STALE_SECONDS:
                state = "running"
            else:
                state = "idle"
        slot.update({
            "status": content or "(empty)", "state": state, "type": etype,
            "task_id": evt.get("task_id"), "ts": evt.get("ts"),
            "event_id": evt.get("id"),
        })
    return actors


def build_stats(tasks: list[dict], events: list[dict]) -> dict:
    answered_ids = set()
    for evt in events:
        meta = evt.get("meta") if isinstance(evt.get("meta"), dict) else {}
        if meta.get("reply_to") is not None:
            try:
                answered_ids.add(int(meta["reply_to"]))
            except (TypeError, ValueError):
                pass

    open_for_author = 0
    for evt in events:
        if evt.get("type") in ("question", "flag") and actor_key(evt.get("to")) == "author":
            try:
                eid = int(evt.get("id"))
            except (TypeError, ValueError):
                eid = -1
            if eid not in answered_ids:
                open_for_author += 1

    active_tasks = [t for t in tasks if not t.get("archived")]
    marked_list = []
    for t in active_tasks:
        fm, ts = _earliest_author_decision(t["id"], events)
        if fm is not None:
            marked_list.append((ts, fm))
    marked_list.sort(key=lambda pair: pair[0])

    marked = len(marked_list)
    first_pass_stet = sum(1 for _, fm in marked_list if fm == "accept")
    streak = 0
    for _, fm in reversed(marked_list):
        if fm == "accept":
            streak += 1
        else:
            break

    needs_tasks = sum(1 for t in active_tasks if t.get("state") == "needs_you")
    return {
        "marked": marked,
        "first_pass_stet": first_pass_stet,
        "streak": streak,
        "needs_you": needs_tasks + open_for_author,
        "open_for_author": open_for_author,
    }


def build_state() -> dict:
    ensure_events_seeded()
    cfg = factory_config.load_config()
    events = factory_events.read_events(since=0)
    now_ts = datetime.now(timezone.utc).timestamp()
    tasks = read_tasks(events=events, now_ts=now_ts)
    return {
        "desk_name": cfg.get("desk_name", "The Copy Desk"),
        "tasks": tasks,
        "events": events,
        "actors": build_actors(events, now_ts, cfg=cfg),
        "stages": list(STAGES),
        "stats": build_stats(tasks, events),
        "now": now_iso(),
    }


# --------------------------------------------------------------------------- #
# endpoints: decision, archive, artifact, events
# --------------------------------------------------------------------------- #

def _valid_task_id(task_id: str) -> bool:
    return (
        bool(task_id) and task_id not in (".", "..")
        and "/" not in task_id and "\\" not in task_id
        and task_id == task_id.strip()
    )


def _next_decision_archive(task_dir: Path) -> Path:
    max_k = 0
    for p in task_dir.glob("decision-v*.md"):
        m = re.fullmatch(r"decision-v(\d+)\.md", p.name)
        if m:
            max_k = max(max_k, int(m.group(1)))
    return task_dir / f"decision-v{max_k + 1}.md"


def record_decision(payload: dict) -> tuple[int, dict]:
    task_id = str(payload.get("task_id") or "").strip()
    raw_verdict = str(payload.get("verdict") or "").strip().lower()
    comment = str(payload.get("comment") or "").strip()
    actor = actor_key(payload.get("actor") or "author")
    if actor not in factory_config.CANONICAL_ACTORS:
        actor = "author"

    if not _valid_task_id(task_id):
        return 400, {"ok": False, "error": "No task id given."}
    verdict = DECISION_VERDICTS.get(raw_verdict)
    if verdict is None:
        return 400, {"ok": False, "error": "verdict must be one of: accept, iterate"}
    if verdict == "iterate" and not comment:
        return 400, {"ok": False, "error": "Add a note so the desk knows what to change."}

    task_dir = TASKS_DIR / task_id
    if not task_dir.is_dir():
        return 400, {"ok": False, "error": f"No task named {task_id}."}

    decided_at = now_iso()
    body = [
        f"# Decision: {verdict}",
        "",
        f"- task: {task_id}",
        f"- date: {decided_at}",
        f"- by: {actor_display(actor)}",
        f"- verdict: {verdict}",
        "",
        "## Comment",
        "",
        comment if comment else "_(none)_",
        "",
    ]

    with _WRITE_LOCK:
        cur_dec = task_dir / "decision.md"
        if cur_dec.is_file():
            cur_dec.rename(_next_decision_archive(task_dir))
        cur_dec.write_text("\n".join(body), encoding="utf-8")

    draft_ver, _ = _latest_versioned(task_dir, "draft", ".md")
    summary = _truncate_summary(comment, 90) if comment else ("Accepted" if verdict == "accept" else "Sent back")
    meta = {"verdict": verdict, "round": draft_ver, "notes": _count_note_items(comment)}

    event = factory_events.append_event(
        actor=actor,
        type="decision",
        content=comment,
        task_id=task_id,
        summary=summary,
        meta=meta,
    )

    return 200, {
        "ok": True,
        "decision": {
            "task_id": task_id, "verdict": verdict, "comment": comment,
            "by": actor_display(actor), "ts": decided_at,
            "file": f"tasks/{task_id}/decision.md",
        },
        "event": event,
        "task": read_task(task_dir),
    }


def record_archive(payload: dict) -> tuple[int, dict]:
    task_id = str(payload.get("task_id") or "").strip()
    if not _valid_task_id(task_id):
        return 400, {"ok": False, "error": "Invalid task id."}
    if "archived" not in payload or not isinstance(payload.get("archived"), bool):
        return 400, {"ok": False, "error": "archived must be a boolean."}
    archived = payload["archived"]

    task_dir = TASKS_DIR / task_id
    if not task_dir.is_dir():
        return 404, {"ok": False, "error": f"No task named {task_id}."}

    marker = task_dir / ".archived"
    ts = now_iso()
    with _WRITE_LOCK:
        if archived:
            marker.write_text(f"archived {ts} by {actor_display('author')}\n", encoding="utf-8")
        else:
            if marker.exists():
                marker.unlink()

    summary = f"{'Archived' if archived else 'Unarchived'} {task_id}"
    event = factory_events.append_event(
        actor="author",
        type="archive",
        content="",
        task_id=task_id,
        summary=summary,
        meta={"archived": archived},
    )
    return 200, {"ok": True, "task": read_task(task_dir), "event": event}


def _valid_filename(name: str) -> bool:
    return (
        bool(name) and name not in (".", "..") and not name.startswith(".")
        and "/" not in name and "\\" not in name and ".." not in name
        and "\x00" not in name and name == name.strip()
    )


def read_artifact(task_id: str, filename: str) -> tuple[int, dict]:
    task_id = str(task_id or "").strip()
    filename = str(filename or "").strip()
    if not _valid_task_id(task_id):
        return 400, {"ok": False, "error": "Invalid task id."}
    if not _valid_filename(filename):
        return 400, {"ok": False, "error": "Invalid file name."}
    task_dir = TASKS_DIR / task_id
    if not task_dir.is_dir():
        return 404, {"ok": False, "error": f"No task named {task_id}."}
    try:
        resolved = (task_dir / filename).resolve(strict=True)
        task_root = task_dir.resolve()
    except (OSError, RuntimeError):
        return 404, {"ok": False, "error": f"No file named {filename} in {task_id}."}
    if resolved.parent != task_root or not resolved.is_file():
        return 400, {"ok": False, "error": f"{filename} is not a file directly inside {task_id}."}
    try:
        with open(resolved, "rb") as handle:
            raw = handle.read(MAX_ARTIFACT + 1)
    except OSError:
        return 404, {"ok": False, "error": f"No file named {filename} in {task_id}."}
    truncated = len(raw) > MAX_ARTIFACT
    if truncated:
        raw = raw[:MAX_ARTIFACT]
    text = raw.decode("utf-8", errors="replace")
    kind = ARTIFACT_KINDS.get(Path(filename).suffix.lower(), "text")
    body = {
        "ok": True, "task_id": task_id, "file": filename,
        "kind": kind, "text": text, "bytes": len(raw),
    }
    if truncated:
        body["truncated"] = True
    return 200, body


def _is_desk_origin(headers) -> bool:
    for hdr in ("Origin", "Referer"):
        val = (headers.get(hdr) or "").lower()
        if val.startswith("http://127.0.0.1") or val.startswith("http://localhost"):
            return True
    return False


def record_event(payload: dict, from_desk: bool = False) -> tuple[int, dict]:
    actor = actor_key(payload.get("actor") or "")
    if not payload.get("actor") or not str(payload.get("actor")).strip():
        return 400, {"ok": False, "error": "No actor given."}
    if from_desk and actor != "author":
        return 403, {"ok": False, "error": f"The desk posts as {actor_display('author')} only."}

    etype = str(payload.get("type") or "").strip().lower()
    if not etype:
        return 400, {"ok": False, "error": "type is required"}
    if from_desk and etype not in UI_ALLOWED_EVENT_TYPES:
        return 400, {"ok": False, "error": f"Desk composer allows only: {', '.join(UI_ALLOWED_EVENT_TYPES)}"}

    content = payload.get("content")
    summary = payload.get("summary")
    if content is None and not summary:
        return 400, {"ok": False, "error": "The message is empty. Write something first."}
    content_str = "" if content is None else str(content)
    if not content_str.strip() and not (isinstance(summary, str) and summary.strip()):
        return 400, {"ok": False, "error": "The message is empty. Write something first."}

    task_id = payload.get("task_id")
    if task_id is not None:
        task_id = str(task_id).strip() or None
        if task_id is not None and not _valid_task_id(task_id):
            return 400, {"ok": False, "error": "Invalid task id."}

    raw_to = payload.get("to")
    to_actor = actor_key(raw_to) if raw_to is not None and str(raw_to).strip() else None

    meta = payload.get("meta")
    if isinstance(meta, dict) and meta.get("reply_to") is not None:
        try:
            ref_id = int(meta["reply_to"])
        except (TypeError, ValueError):
            return 400, {"ok": False, "error": "meta.reply_to must be an integer event id."}
        existing_ids = {int(e.get("id")) for e in factory_events.read_events(since=0) if str(e.get("id", "")).isdigit()}
        if ref_id not in existing_ids:
            return 400, {"ok": False, "error": f"Referenced event #{ref_id} does not exist."}

    try:
        event = factory_events.append_event(
            actor=actor, type=etype, content=content_str,
            task_id=task_id, to=to_actor, summary=summary, meta=meta,
        )
    except ValueError as exc:
        return 400, {"ok": False, "error": str(exc)}
    return 200, {"ok": True, "event": event}


# --------------------------------------------------------------------------- #
# HTTP
# --------------------------------------------------------------------------- #

class Handler(BaseHTTPRequestHandler):
    server_version = "FactoryServer/3.1"
    protocol_version = "HTTP/1.1"

    def _send(self, status, body, content_type, extra=None):
        if isinstance(body, str):
            body = body.encode("utf-8")
        try:
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            for k, v in (extra or {}).items():
                self.send_header(k, v)
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def _json(self, obj, status=200):
        self._send(status, json.dumps(obj, ensure_ascii=False),
                   "application/json; charset=utf-8")

    def _error(self, status, message):
        self._json({"ok": False, "error": message}, status=status)

    def _read_json_body(self):
        raw_len = self.headers.get("Content-Length")
        try:
            length = int(raw_len) if raw_len is not None else 0
        except ValueError:
            return None, "invalid Content-Length"
        if length < 0 or length > MAX_BODY:
            return None, "request body too large"
        raw = self.rfile.read(length) if length else b""
        if not raw.strip():
            return {}, None
        try:
            payload = json.loads(raw.decode("utf-8"))
        except (ValueError, UnicodeDecodeError) as exc:
            return None, f"invalid JSON body: {exc}"
        if not isinstance(payload, dict):
            return None, "JSON body must be an object"
        return payload, None

    def do_GET(self):
        try:
            parsed = urlparse(self.path)
            route = parsed.path.rstrip("/") or "/"
            query = parse_qs(parsed.query)

            if route in ("/", "/index.html"):
                self._serve_dashboard()
            elif route == "/api/state":
                self._json(build_state())
            elif route == "/api/events":
                since = 0
                if "since" in query and query["since"]:
                    try:
                        since = int(query["since"][0])
                    except ValueError:
                        return self._error(400, "since must be an integer")
                events = factory_events.read_events_after(since)
                self._json({"events": events, "since": since,
                            "last_id": events[-1]["id"] if events else since})
            elif route == "/api/artifact":
                status, body = read_artifact(
                    query.get("task", [""])[0], query.get("file", [""])[0]
                )
                self._json(body, status=status)
            elif route in STATIC_ASSETS:
                self._serve_asset(route)
            else:
                self._error(404, f"not found: {parsed.path}")
        except Exception as exc:
            self._fail(exc)

    def do_HEAD(self):
        self.do_GET()

    def do_POST(self):
        try:
            parsed = urlparse(self.path)
            route = parsed.path.rstrip("/") or "/"
            payload, err = self._read_json_body()
            if err is not None:
                return self._error(400, err)

            if route == "/api/events":
                status, body = record_event(payload, from_desk=_is_desk_origin(self.headers))
                self._json(body, status=status)
            elif route == "/api/decision":
                status, body = record_decision(payload)
                self._json(body, status=status)
            elif route == "/api/archive":
                status, body = record_archive(payload)
                self._json(body, status=status)
            else:
                self._error(404, f"not found: {parsed.path}")
        except Exception as exc:
            self._fail(exc)

    def do_OPTIONS(self):
        self._send(204, b"", "text/plain", extra={"Allow": "GET, POST, HEAD, OPTIONS"})

    def _serve_dashboard(self):
        if not DASHBOARD_FILE.is_file():
            return self._error(404, "dashboard/index.html is missing")
        html = DASHBOARD_FILE.read_text(encoding="utf-8")
        self._send(200, html, "text/html; charset=utf-8")

    def _serve_asset(self, route):
        name, content_type = STATIC_ASSETS[route]
        path = DASHBOARD_DIR / name
        if not path.is_file():
            return self._error(404, f"missing asset: {name}")
        self._send(200, path.read_bytes(), content_type)

    def _fail(self, exc):
        sys.stderr.write(f"[factory_server] handler error on {self.command} {self.path}: {exc!r}\n")
        self._error(500, f"internal error: {exc}")

    def log_message(self, fmt, *args):
        sys.stderr.write(f"[factory_server] {self.address_string()} - {fmt % args}\n")


def make_server(host=HOST, port=PORT):
    ensure_events_seeded()
    ThreadingHTTPServer.daemon_threads = True
    ThreadingHTTPServer.allow_reuse_address = True
    return ThreadingHTTPServer((host, port), Handler)


def main(argv=None):
    default_port = factory_config.load_config().get("port", 8765)
    ap = argparse.ArgumentParser(description="Content Factory Copy Desk server")
    ap.add_argument("--host", default=HOST)
    ap.add_argument("--port", type=int, default=default_port)
    args = ap.parse_args(argv)

    server = make_server(args.host, args.port)
    host, port = server.server_address[0], server.server_address[1]
    sys.stderr.write(f"[factory_server] listening on http://{host}:{port}  (repo: {REPO})\n")
    sys.stderr.write(f"[factory_server] events: {factory_events.EVENTS_FILE}\n")
    sys.stderr.flush()
    try:
        server.serve_forever(poll_interval=0.2)
    except KeyboardInterrupt:
        sys.stderr.write("\n[factory_server] shutting down\n")
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
