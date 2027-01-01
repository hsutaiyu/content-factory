#!/usr/bin/env python3
"""Content Factory — execute_specialist runtime adapter (harness-agnostic).

Drives the specialist lifecycle around any subagent runtime (Antigravity
`define_subagent` + `invoke_subagent` by default; portable to any harness):

  1. `prepare` — parse brief frontmatter, scope project/profile context,
     auto-discover round & input artifacts, run pre-flight lint (for editor),
     write `tasks/<id>/runs/<role>[-roundN].prompt.md`, and post `started`.
  2. Run the specialist subagent against that prompt file (writes artifact).
  3. `record` — validate the artifact on disk, run pre-flight lint (for
     writer), parse any structured `wire:` lines from the specialist's reply,
     and post the `artifact` + wire notes cleanly via Python (no shell
     escaping bugs, no duplicate handoffs).
  4. `route` — classify findings from the editor's `editorial-review.json` or the author's
     `decision.md` (`dele`) and plan the next revision round.
  5. `lint` — run deterministic mechanical checks on a task's latest draft.

Usage:
  execute_specialist.py prepare --role writer --task-id t003
  execute_specialist.py record  --role writer --task-id t003 --note "Draft v1 ready for Ada"
  execute_specialist.py route   --task-id t003
  execute_specialist.py lint    --task-id t003
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import factory_config  # noqa: E402
import factory_lint    # noqa: E402

try:  # shared message board; optional so a broken log never blocks a run
    import factory_events  # noqa: E402
    _EVENTS_IMPORT_ERROR = None
except Exception as _exc:  # pragma: no cover
    factory_events = None
    _EVENTS_IMPORT_ERROR = _exc

# Inputs larger than this are referenced by file path (read via read_file)
# instead of inlined verbatim into the prompt, preventing prompt bloat.
INLINE_CHAR_LIMIT = 12_000
WIRE_CHAR_LIMIT = 24_000

EDITOR_VERDICTS = ("accept", "revise", "reject")
VALID_WIRE_KINDS = ("note", "question", "handoff", "flag")
VALID_FLAG_CATEGORIES = ("factual", "org", "publishing", "sensitive")
NEXT_ACTOR_FOR_ROLE = {"researcher": "writer", "writer": "editor", "editor": "coordinator"}
VALID_ACTORS = factory_config.CANONICAL_ACTORS


def _cfg() -> dict:
    return factory_config.load_config(REPO)


def _actor_name(key: str) -> str:
    return factory_config.actor_name(key, _cfg())


def _normalize_actor(raw) -> str:
    return factory_config.normalize_actor(raw, _cfg())


def _roster() -> str:
    a, c, r, w, e = (
        _actor_name("author"),
        _actor_name("coordinator"),
        _actor_name("researcher"),
        _actor_name("writer"),
        _actor_name("editor"),
    )
    return (
        "Flat peer desk — five collaborators sharing the same Copy Desk wire with distinct crafts "
        "(no management chain; anyone may flag genuine judgment, factual, or publishing questions to `author` directly):\n"
        f"- {a} (`author`) — author & editor-in-chief. Sets briefs, signs off on proofs (`stet`/`dele`), and joins the wire directly.\n"
        f"- {c} (`coordinator`) — coordinator. Preps scoped context, passes handoffs, tracks rounds, and logs routine calls from settled preferences.\n"
        f"- {r} (`researcher`) — researcher. Owns primary sources, claim ledgers, definitions, and counter-evidence.\n"
        f"- {w} (`writer`) — writer. Holds the pen *as* {a} on drafts and revisions.\n"
        f"- {e} (`editor`) — editor. Owns independent verification, critique, and voice/craft review."
    )


def _role_cfg(role: str) -> dict:
    a, c, r, w, e = (
        _actor_name("author"),
        _actor_name("coordinator"),
        _actor_name("researcher"),
        _actor_name("writer"),
        _actor_name("editor"),
    )
    roles = {
        "researcher": {
            "name": r,
            "persona": (
                f"You are {r}, the Researcher on a flat five-person editorial desk ({a}, {c}, {r}, {w}, {e}). "
                f"Unlike {w} and {e}, you are a distinct, independent research peer — bring exhaustive, skeptical, "
                f"primary-source rigor that complements {a} rather than imitating their habits. "
                "Use your full research toolkit freely — web search, shell/file inspection (codebases, APIs, specs), "
                "connected MCP sources, and subagents (`browser` for JS-rendered pages, parallel `research` tracks "
                "on deep dives). No source, no claim. Never fill a gap with a guess; flag uncertainty plainly. "
                f"Use {a}'s profile (when present) only to calibrate technical depth, and adapt both method and memo depth to the brief."
            ),
            "spec": "workflows/research.md",
            "output": "research-memo.md",
            "produce": (
                "Produce a structured research memo as markdown scaled to the deliverable's depth "
                "tier and adapted to the brief's subject/content type: primary sources and references, "
                "a claim ledger mapping key claims to evidence, terminology/definitions, uncertainties "
                f"or counter-evidence, and either a compact WRITING HANDOFF (when feeding {w}) or an "
                "Executive Summary + Next Questions (for standalone `type: research` briefs). Preserve "
                "uncertainty; never invent a source or citation."
            ),
        },
        "writer": {
            "name": w,
            "persona": (
                f"You are {w}, the Writer on a flat five-person editorial desk ({a}, {c}, {r}, {w}, {e}). "
                f"'{w}' is only your callsign on the internal Copy Desk wire — on the page, you write *as* {a} "
                f"(not as a ghostwriter writing *for* them), staying true to the loaded voice constitution, taste, "
                f"and editorial rulings (switching to {a} writing for a project's institutional surface when project "
                "rules are loaded). Outline before composing, establish the why before the what and how, earn jargon "
                "with plain glosses, hold trade-offs in tension, and keep prose calm, sharp, and free of hype or AI slop."
            ),
            "spec": "workflows/writing.md",
            "output": "draft-v1.md",
            "produce": (
                f"Produce the complete draft as markdown, written *as* {a} following the voice constitution "
                "(and project rules when provided). Follow the content-type procedure that matches the brief. "
                "Output only the draft itself — no preamble, no commentary."
            ),
        },
        "editor": {
            "name": e,
            "persona": (
                f"You are {e}, the Editor on a flat five-person editorial desk ({a}, {c}, {r}, {w}, {e}). "
                f"You edit *as* {a} at their sharpest — judging through the loaded voice constitution, editorial "
                "rulings, and recent Copy Desk taste marks rather than a generic rubric. You are an unsentimental "
                f"peer: the 'prove it' and 'so what' voice. Challenge {r}'s and {w}'s claims independently, hold "
                "the line on earned jargon, active voice, zero repetition, and whether the piece genuinely matches "
                "the voice constitution. Return sharp, actionable findings; never rewrite the draft."
            ),
            "spec": "workflows/editorial-review.md",
            "output": "editorial-review.json",
            "produce": (
                "Produce editorial-review.json as a single valid JSON object with keys: "
                "task_id, verdict (accept|revise|reject), summary (one plain line <= 90 chars), "
                "issues (array of {severity, dimension, needs_research, location, finding, "
                "evidence, suggested_change, quote}), verification_notes, and outstanding_questions. "
                f"Set needs_research=true ONLY when {r} must perform new source lookup or resolve "
                "an unverified factual/quote conflict (false when you already verified the fact "
                "and supplied the exact fix). Include an exact draft excerpt (<= 200 chars) in "
                "`quote` when applicable. Output only the JSON — no markdown fences, no commentary."
            ),
        },
    }
    return roles[role]


ROLES = ("researcher", "writer", "editor")

REVISION_PRODUCE = {
    "researcher": (
        "Produce a short research revision addendum as markdown covering ONLY the items in "
        "FINDINGS IN SCOPE: for each one, give the resolved fact/wording, exact quote or "
        "citation, and source — plus any correction to the earlier memo it forces. Keep it "
        "tight and pointed: no new topics, no full memo rewrite. Never invent a citation."
    ),
    "writer": (
        "Produce the complete revised draft as markdown: the previous draft with EVERY item "
        "in FINDINGS IN SCOPE applied (using the research revision addendum where a research "
        "finding was resolved). Change only what the items require; leave untouched passages "
        "as they were. Output only the revised draft — no preamble, no commentary, no changelog."
    ),
    "editor": (
        "Produce editorial-review.json as the re-review of this revised draft: a single valid "
        "JSON object with keys task_id, verdict (accept|revise|reject), summary (one plain line "
        "<= 90 chars), author_notes (required on author-sourced rounds: array of {note, status: "
        "resolved|partial|open, comment <= 120 chars}), issues (array of {severity, dimension, "
        "needs_research, location, finding, evidence, suggested_change, quote}), "
        "verification_notes, and outstanding_questions. In verification_notes, check each item "
        "in FINDINGS IN SCOPE and state whether it is resolved or survives, with evidence. "
        "Flag a new issue ONLY for a regression or new inaccuracy caused by the revision. "
        "Output only the JSON — no markdown fences, no commentary."
    ),
}

REVISION_SPEC = {
    "researcher": (
        "REVISION ROUND — scoped work, not a fresh research run.\n"
        "Your ONLY job this round: resolve the research-owned items listed in FINDINGS IN SCOPE "
        "(facts, quotes, translations, dates, sources, disputed definitions). Verify each item "
        "against primary sources and return the exact correction + citation. Do NOT redo "
        "research, volunteer fixes on writer-owned findings, or rewrite the memo."
    ),
    "writer": (
        "REVISION ROUND — scoped revision, not a fresh draft.\n"
        "Your ONLY job this round: apply EVERY item listed in FINDINGS IN SCOPE to the previous "
        "draft (using the research addendum where provided). Keep everything untouched by the "
        "findings as it was: no re-outlining, no new material, no scope expansion. Output the "
        "complete revised draft."
    ),
    "editor": (
        "RE-REVIEW ROUND — scoped verification, not a fresh review.\n"
        "Your ONLY job this round: verify the revised draft against each item in FINDINGS IN "
        "SCOPE and state whether it is resolved or survives, with evidence. Trust the "
        "PRE-FLIGHT LINT counts. Flag a new issue ONLY if the revision introduced a regression "
        "or new inaccuracy."
    ),
}

TASK_FILE_NOTES = {
    "brief.md": "the brief",
    "research-memo.md": "Vera's research memo (round 1)",
    "editorial-review.json": "Ada's live editorial review",
    "decision.md": "the author's decision mark from the Copy Desk",
}


# ---------- general helpers ----------

def fail(payload: dict):
    print(json.dumps(payload, ensure_ascii=False))
    sys.exit(1)


def resolve_repo_path(path_str: str) -> Path:
    p = Path(path_str)
    if not p.is_absolute():
        p = REPO / p
    return p


def read_required(path_str: str, label: str) -> tuple[Path, str]:
    p = resolve_repo_path(path_str)
    if not p.is_file():
        fail({"status": "error", "error": f"{label} not found: {path_str}"})
    return p, p.read_text(encoding="utf-8")


def output_name(role: str, round_no: int) -> str:
    if role == "writer":
        return f"draft-v{round_no}.md"
    if role == "researcher":
        return "research-memo.md" if round_no <= 1 else f"research-memo-v{round_no}.md"
    return _role_cfg(role)["output"]


def produce_text(role: str, round_no: int) -> str:
    return REVISION_PRODUCE[role] if round_no > 1 else _role_cfg(role)["produce"]


def _version_num(path: Path, prefix: str, suffix: str) -> int:
    """Extract version number from e.g. draft-v2.md -> 2, research-memo.md -> 1."""
    name = path.name
    if name == f"{prefix}{suffix}":
        return 1
    m = re.fullmatch(rf"{re.escape(prefix)}-v(\d+){re.escape(suffix)}", name)
    return int(m.group(1)) if m else 0


def latest_artifact(task_dir: Path, prefix: str, suffix: str) -> tuple[int, Path | None]:
    """Return (highest_version, Path) for versioned artifacts in task_dir."""
    if not task_dir.is_dir():
        return 0, None
    best_n, best_p = 0, None
    for p in task_dir.iterdir():
        if not p.is_file():
            continue
        n = _version_num(p, prefix, suffix)
        if n > best_n:
            best_n, best_p = n, p
    return best_n, best_p


def _next_round(task_id: str, role: str) -> int:
    tdir = REPO / "tasks" / task_id
    if role == "writer":
        n, _ = latest_artifact(tdir, "draft", ".md")
        return n + 1
    if role == "researcher":
        n, _ = latest_artifact(tdir, "research-memo", ".md")
        return n + 1
    # Count archived editorial-review-v{N}.json separately from live editorial-review.json.
    arch_nums = []
    if tdir.is_dir():
        for p in tdir.glob("editorial-review-v*.json"):
            m = re.fullmatch(r"editorial-review-v(\d+)\.json", p.name)
            if m:
                arch_nums.append(int(m.group(1)))
    max_arch = max(arch_nums, default=0)
    has_live = (tdir / "editorial-review.json").is_file()
    if has_live:
        return max_arch + 2
    return max_arch + 1


def parse_decision_file(task_dir: Path) -> dict | None:
    path = task_dir / "decision.md"
    if not path.is_file():
        return None
    text = path.read_text(encoding="utf-8", errors="replace")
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
    return {
        "verdict": verdict,
        "comment": comment,
        "mtime": path.stat().st_mtime,
        "path": path,
    }


def detect_feedback_source(task_id: str, requested: str = "auto") -> str:
    """Return 'author' or 'ada' for the active revision feedback source."""
    if requested in ("author", "ada"):
        return requested
    tdir = REPO / "tasks" / task_id
    dec = parse_decision_file(tdir)
    rev_path = tdir / "editorial-review.json"
    rev_mtime = rev_path.stat().st_mtime if rev_path.is_file() else 0.0
    if dec and dec.get("verdict") in ("iterate", "revise") and dec["mtime"] >= rev_mtime:
        return "author"
    return "ada"


def find_review_for_round(task_id: str, role: str, round_no: int) -> Path | None:
    """Locate the review JSON supplying FINDINGS IN SCOPE for round_no (retry-safe!)."""
    tdir = REPO / "tasks" / task_id
    live = tdir / "editorial-review.json"
    prev_archive = tdir / f"editorial-review-v{round_no - 1}.json"
    if role == "editor" and round_no > 1:
        # On a retry of editor round N, editorial-review.json was already archived
        # to editorial-review-v{N-1}.json — read from the archive so retry never wipes scope!
        if prev_archive.is_file():
            return prev_archive
        if live.is_file():
            return live
        return None
    if live.is_file():
        return live
    if round_no > 1 and prev_archive.is_file():
        return prev_archive
    return None


def archive_previous_review(task_id: str, round_no: int) -> Path | None:
    """Archive live editorial-review.json -> editorial-review-v{N-1}.json (idempotent)."""
    tdir = REPO / "tasks" / task_id
    prev = tdir / "editorial-review.json"
    if round_no <= 1:
        return None
    archived = tdir / f"editorial-review-v{round_no - 1}.json"
    if archived.is_file():
        return archived  # already archived; safe on retry
    if not prev.is_file():
        return None
    prev.rename(archived)
    return archived


# ---------- context & brief metadata ----------

def normalize_project_slug(project: str | None) -> str | None:
    if not project or not isinstance(project, str):
        return None
    proj = project.strip().lower()
    if proj in ("", "none", "null"):
        return None
    if not re.fullmatch(r"[a-z0-9][a-z0-9._-]*", proj):
        fail({"status": "error", "error": f"invalid project slug: {project!r} (use lowercase a-z, 0-9, -, _, .)"})
    return proj


def has_project_pack(project: str | None) -> bool:
    proj = normalize_project_slug(project)
    if not proj:
        return False
    return (REPO / "projects" / proj).is_dir()


def resolve_project_files(project: str | None) -> list[str]:
    """Return relative paths of project knowledge files when `projects/<slug>/` exists.

    Projects are flexible: an ad-hoc `project: <slug>` without a `projects/<slug>/`
    pack still works cleanly as an isolated scope tag (isolating Copy Desk badges,
    editorial rulings, and taste marks) and returns `[]` here.
    """
    proj = normalize_project_slug(project)
    if not proj:
        return []
    pdir = REPO / "projects" / proj
    if not pdir.is_dir():
        return []
    # Deterministic order: principles.md, glossary.md, then any remaining .md files
    preferred = ["principles.md", "glossary.md"]
    files = []
    for name in preferred:
        if (pdir / name).is_file():
            files.append(f"projects/{proj}/{name}")
    for p in sorted(pdir.glob("*.md")):
        rel = str(p.relative_to(REPO))
        if rel not in files:
            files.append(rel)
    return files


def resolve_context_files(meta: dict, project_override: str | None,
                          include_profile: bool, extra_context: list[str],
                          no_profile: bool = False) -> tuple[str | None, list[str]]:
    raw_project = project_override if project_override is not None else meta.get("project")
    project = normalize_project_slug(raw_project) if isinstance(raw_project, str) else None

    files = ["constitution/writing-voice.md"]
    # Load the author's profile by default when present;
    # allow explicit opt-out via brief frontmatter (`profile: false`) or `--no-profile`.
    if include_profile:
        use_profile = True
    elif no_profile:
        use_profile = False
    elif meta.get("profile") is False:
        use_profile = False
    else:
        use_profile = True

    prof_rel = factory_config.author_profile_relpath(_cfg())
    if use_profile and (REPO / prof_rel).is_file():
        files.append(prof_rel)
    files.extend(resolve_project_files(project))
    for extra in extra_context:
        p, _ = read_required(extra, "context file")
        try:
            rel = str(p.relative_to(REPO))
        except ValueError:
            rel = str(p)
        if rel not in files:
            files.append(rel)
    return project, files


def load_settled_rulings(project: str | None) -> list[dict]:
    """Parse scoped settled rulings from decisions/editorial-decisions.md.

    Always includes `universal` rulings; includes `project:<name>` rulings ONLY
    when the task's active `project` matches (preventing cross-project leakage).
    """
    path = REPO / "decisions" / "editorial-decisions.md"
    if not path.is_file():
        return []
    text = path.read_text(encoding="utf-8", errors="replace")
    target_proj = f"project:{project.strip().lower()}" if project else None

    in_section = False
    rulings: list[dict] = []
    for raw in text.splitlines():
        line = raw.strip()
        if line.lower().startswith("## settled rulings"):
            in_section = True
            continue
        if in_section and line.startswith("## "):
            break
        if not in_section or not line.startswith("|"):
            continue
        cells = [c.strip() for c in line.strip("|").split("|")]
        if len(cells) < 3:
            continue
        date_val, scope_raw, ruling_val = cells[0], cells[1], cells[2]
        source_val = cells[3] if len(cells) >= 4 else ""
        # Skip header and markdown separator rows
        if date_val.lower() == "date" or set(date_val.replace(" ", "")) <= {"-", ":"}:
            continue
        scope = scope_raw.strip("`").strip().lower()
        if scope == "universal" or (target_proj and scope == target_proj):
            rulings.append({
                "date": date_val,
                "scope": scope,
                "ruling": ruling_val,
                "source": source_val,
            })
    return rulings


def format_settled_rulings(rulings: list[dict]) -> str:
    if not rulings:
        return ""
    lines = []
    for r in rulings:
        src = f" ({r['source']})" if r.get("source") else ""
        lines.append(f"- [{r['scope']} · {r['date']}] {r['ruling']}{src}")
    return "\n".join(lines)


def _parse_decision_path(path: Path) -> dict | None:
    if not path.is_file():
        return None
    text = path.read_text(encoding="utf-8", errors="replace")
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
    return {
        "verdict": verdict,
        "comment": comment,
        "mtime": path.stat().st_mtime,
        "path": path,
    }


def load_recent_author_marks(
    project: str | None,
    *,
    exclude_task_id: str | None = None,
    max_items: int = 5,
    max_chars: int = 2200,
) -> list[dict]:
    """Collect recent substantive Copy Desk marks (stet/dele) from other active tasks.

    Automatically feeds real margin notes back into future writer and editor prompts so
    taste evolves with every review. Skips `.archived` tasks, empty notes, and other
    projects (so project-specific marks never leak across scopes).
    """
    tasks_root = REPO / "tasks"
    if not tasks_root.is_dir():
        return []
    target_proj = (project or "").strip().lower() or None
    entries: list[dict] = []

    for tdir in tasks_root.iterdir():
        if not tdir.is_dir() or tdir.name.startswith("."):
            continue
        if exclude_task_id and tdir.name == exclude_task_id:
            continue
        if (tdir / ".archived").is_file():
            continue
        brief_p = tdir / "brief.md"
        task_proj = None
        if brief_p.is_file():
            bmeta, _ = factory_lint.parse_brief_meta(brief_p.read_text(encoding="utf-8", errors="replace"))
            raw_p = bmeta.get("project")
            if isinstance(raw_p, str) and raw_p.strip().lower() not in ("", "none", "null"):
                task_proj = raw_p.strip().lower()
        # Scope filter: non-project tasks see only non-project marks; project tasks see universal + own project.
        if target_proj is None and task_proj is not None:
            continue
        if target_proj is not None and task_proj not in (None, target_proj):
            continue

        for dec_path in sorted(tdir.glob("decision*.md")):
            parsed = _parse_decision_path(dec_path)
            if not parsed or not parsed.get("comment"):
                continue
            entries.append({
                "task_id": tdir.name,
                "file": dec_path.name,
                "project": task_proj or "universal",
                "verdict": parsed.get("verdict") or "note",
                "comment": parsed["comment"],
                "mtime": parsed["mtime"],
            })

    entries.sort(key=lambda e: e["mtime"], reverse=True)
    picked: list[dict] = []
    used_chars = 0
    for item in entries:
        snippet = item["comment"].strip()
        if len(snippet) > 500:
            snippet = snippet[:499].rstrip() + "…"
        if picked and (len(picked) >= max_items or used_chars + len(snippet) > max_chars):
            break
        picked.append({**item, "comment": snippet})
        used_chars += len(snippet)
    return picked


def format_recent_author_marks(marks: list[dict]) -> str:
    if not marks:
        return ""
    lines = []
    for m in marks:
        mark_label = "stet" if m["verdict"] == "accept" else ("dele" if m["verdict"] in ("iterate", "revise") else m["verdict"])
        body = " / ".join(ln.strip() for ln in m["comment"].splitlines() if ln.strip())
        lines.append(f"- [{m['task_id']} · {mark_label} · {m['project']}] {body}")
    return "\n".join(lines)


def infer_research_depth(meta: dict, word_limit: int | None) -> str:
    """Scale Vera's memo budget to the deliverable so short pieces stay crisp."""
    explicit = str(meta.get("research_depth") or meta.get("depth") or "").strip().lower()
    if explicit in ("light", "standard", "deep"):
        return explicit
    ctype = str(meta.get("type") or "").strip().lower()
    if ctype == "research":
        return "deep"
    if ctype in ("microcopy", "social"):
        return "light"
    if word_limit is not None:
        if word_limit <= 800:
            return "light"
        if word_limit <= 2000:
            return "standard"
        return "deep"
    if ctype in ("technical-deep-dive", "deep-dive", "docs", "tech-doc", "whitepaper", "rfc", "spec", "architecture"):
        return "deep"
    return "standard"


def format_brief_meta(meta: dict, project: str | None, word_limit: int | None) -> str:
    depth = infer_research_depth(meta, word_limit)
    ctype = meta.get("type") or "unspecified (infer from brief)"
    bar = meta.get("quality_bar") or "done"
    if not project:
        proj_line = "none (universal voice constitution only; no project-specific rules)"
    elif has_project_pack(project):
        proj_line = f"{project} (project pack loaded from projects/{project}/)"
    else:
        proj_line = f"{project} (ad-hoc project scope — universal voice constitution; isolated rulings & marks)"
    lines = [
        f"- project: {proj_line}",
        f"- content_type: {ctype}",
        f"- word_limit: {word_limit if word_limit is not None else 'none specified'}",
        f"- quality_bar: {bar} ({'include something extra: analogy, diagram, or concrete example' if bar == 'good' else 'passes checks + matches the voice constitution'})",
        f"- research_depth: {depth} ({'target ~3–6 KB concise memo' if depth == 'light' else ('target ~8–15 KB memo' if depth == 'standard' else 'full open-ended / technical dossier')})",
    ]
    if meta.get("target"):
        lines.append(f"- target_file: {meta['target']} (sync via `export` after stet)")
    return "\n".join(lines)


# ---------- revision routing: who fixes what ----------

VERIFY_HINTS = (
    "verify", "check source", "check against", "confirm", "look up", "find the",
    "citation", "exact quote", "quote ", "translation", "primary source", "edition",
)
TERMINOLOGY_DISPUTE_HINTS = (
    "dispute", "contradict", "wrong definition", "incorrect definition",
    "verify definition", "check whether", "source defines", "inconsistent with source",
)


def normalize_dimension(value) -> str:
    return str(value or "").strip().lower().replace("_", "-").replace(" ", "-")


def classify_issue(issue: dict) -> str:
    """Return 'researcher' or 'writer' — the specialist that owns this finding."""
    if not isinstance(issue, dict):
        return "writer"
    # 1. Trust Ada's explicit classification when present.
    if isinstance(issue.get("needs_research"), bool):
        return "researcher" if issue["needs_research"] else "writer"

    # 2. Backward-compatible heuristic for reviews without `needs_research`.
    dim = normalize_dimension(issue.get("dimension"))
    sev = str(issue.get("severity") or "").strip().lower()
    finding = str(issue.get("finding") or "").lower()
    suggested = str(issue.get("suggested_change") or "").lower()
    combined = f"{finding} {suggested}"

    if dim == "technical-accuracy":
        # Blockers & majors go to Vera for verification; minor wording tweaks where
        # Ada already verified and supplied the fix go straight to Lyra unless
        # verification/lookup is still requested.
        if sev in ("blocker", "major"):
            return "researcher"
        if not suggested.strip() or any(h in combined for h in VERIFY_HINTS):
            return "researcher"
        return "writer"

    if dim == "terminology":
        if any(h in combined for h in TERMINOLOGY_DISPUTE_HINTS):
            return "researcher"
        return "writer"

    return "writer"


def build_routing(task_id: str, source: str = "auto") -> dict:
    """""Classify findings from editorial-review.json OR decision.md."""""
    resolved_source = detect_feedback_source(task_id, source)
    tdir = REPO / "tasks" / task_id

    if resolved_source == "author":
        dec = parse_decision_file(tdir)
        if not dec:
            fail({"status": "error", "error": f"no decision.md for {task_id}"})
        verdict = (dec.get("verdict") or "").lower()
        comment = dec.get("comment") or ""
        if verdict == "accept":
            return {
                "task_id": task_id,
                "source": "author",
                "verdict": "accept",
                "researcher_issues": [],
                "writer_issues": [],
                "outstanding_questions": [],
                "next": {"action": "none", "note": f"{_actor_name('author')} marked stet (accept). Task is done.", "steps": []},
            }
        rounds = {
            "researcher": _next_round(task_id, "researcher"),
            "writer": _next_round(task_id, "writer"),
            "editor": _next_round(task_id, "editor"),
        }
        brief_p = tdir / "brief.md"
        bmeta = {}
        if brief_p.is_file():
            bmeta, _ = factory_lint.parse_brief_meta(brief_p.read_text(encoding="utf-8", errors="replace"))
        is_research_only = (
            str(bmeta.get("type") or "").strip().lower() == "research"
            or (latest_artifact(tdir, "draft", ".md")[0] == 0 and latest_artifact(tdir, "research-memo", ".md")[0] > 0)
        )
        author_issue = {
            "n": 1,
            "severity": "major",
            "dimension": "brief",
            "location": "decision.md",
            "finding": comment or f"{_actor_name('author')} requested another pass (no margin note).",
            "suggested_change": f"Address {_actor_name('author')}'s margin notes directly.",
        }
        if is_research_only:
            return {
                "task_id": task_id,
                "source": "author",
                "verdict": "iterate",
                "author_comment": comment,
                "researcher_issues": [author_issue],
                "writer_issues": [],
                "outstanding_questions": [],
                "next": {
                    "action": "revise",
                    "note": f"{_actor_name('author')} marked dele (iterate) on a standalone research task. Route back to {_actor_name('researcher')}, then return to {_actor_name('author')}.",
                    "rounds": rounds,
                    "steps": [
                        f"researcher round {rounds['researcher']}: revise / extend research memo addressing {_actor_name('author')}'s margin notes",
                        f"stop: hand back to {_actor_name('author')} on the Copy Desk",
                    ],
                },
            }
        return {
            "task_id": task_id,
            "source": "author",
            "verdict": "iterate",
            "author_comment": comment,
            "researcher_issues": [],
            "writer_issues": [author_issue],
            "outstanding_questions": [],
            "next": {
                "action": "revise",
                "note": f"{_actor_name('author')} marked dele (iterate). Route copy feedback -> {_actor_name('writer')} (and {_actor_name('researcher')} only if new facts are requested), then {_actor_name('editor')} re-reviews.",
                "rounds": rounds,
                "steps": [
                    f"writer round {rounds['writer']}: revise draft addressing {_actor_name('author')}'s margin notes",
                    f"editor round {rounds['editor']}: re-review the revised draft",
                    f"stop: hand back to {_actor_name('author')} on the Copy Desk",
                ],
            },
        }

    # Ada's review
    path = tdir / "editorial-review.json"
    if not path.is_file():
        fail({"status": "error", "error": f"no editorial-review.json for {task_id}"})
    try:
        review = json.loads(path.read_text(encoding="utf-8"))
    except ValueError as exc:
        fail({"status": "error", "error": f"editorial-review.json invalid: {exc}"})
    if not isinstance(review, dict):
        fail({"status": "error", "error": "editorial-review.json must be an object"})

    verdict = str(review.get("verdict") or "").strip().lower()
    issues = review.get("issues") if isinstance(review.get("issues"), list) else []
    plan = {
        "task_id": task_id,
        "source": "ada",
        "verdict": verdict,
        "researcher_issues": [],
        "writer_issues": [],
        "outstanding_questions": review.get("outstanding_questions") or [],
    }
    for n, issue in enumerate(issues, 1):
        issue = issue if isinstance(issue, dict) else {}
        entry = {
            "n": n,
            "severity": issue.get("severity"),
            "dimension": issue.get("dimension"),
            "needs_research": issue.get("needs_research"),
            "location": issue.get("location"),
            "finding": issue.get("finding"),
            "suggested_change": issue.get("suggested_change"),
        }
        key = "researcher_issues" if classify_issue(issue) == "researcher" else "writer_issues"
        plan[key].append(entry)

    if verdict == "accept":
        plan["next"] = {
            "action": "none",
            "note": f"{_actor_name('editor')} accepts — the task goes to {_actor_name('author')} for the final call.",
            "steps": [],
        }
        return plan
    if verdict == "reject":
        plan["next"] = {
            "action": "flag",
            "note": f"reject = rework from the brief. Flag on the wire so {_actor_name('author')} and {_actor_name('coordinator')} can decide whether to rebrief; do not auto-loop.",
            "steps": [],
        }
        return plan

    rounds = {
        "researcher": _next_round(task_id, "researcher"),
        "writer": _next_round(task_id, "writer"),
        "editor": _next_round(task_id, "editor"),
    }
    steps = []
    if plan["researcher_issues"]:
        steps.append(
            f"researcher round {rounds['researcher']}: research revision addendum "
            f"({len(plan['researcher_issues'])} finding(s))"
        )
    if plan["writer_issues"] or plan["researcher_issues"]:
        steps.append(
            f"writer round {rounds['writer']}: revised draft addressing all {len(issues)} finding(s)"
        )
    steps.append(f"editor round {rounds['editor']}: re-review the revised draft")
    steps.append(f"stop: hand to {_actor_name('author')} for review (one automatic revision round only)")
    plan["next"] = {
        "action": "revise",
        "note": (
            "Address every finding (researcher-owned ones first), then Ada re-reviews; "
            f"after that review the task goes to {_actor_name('author')} — no second automatic round."
        ),
        "rounds": rounds,
        "steps": steps,
    }
    return plan


def write_revision_plan(task_id: str, plan: dict) -> str:
    src_label = f"{_actor_name('author')}'s margin notes (`decision.md`)" if plan.get("source") == "author" else f"{_actor_name('editor')}'s review (`editorial-review.json`)"
    lines = [
        f"# Revision plan — {task_id}",
        "",
        f"Source: {src_label} · Verdict: **{plan.get('verdict')}**",
        "",
    ]
    for title, key in (
        ("Researcher (Vera) — resolve first", "researcher_issues"),
        ("Writer (Lyra) — revise the draft", "writer_issues"),
    ):
        lines.append(f"## {title}")
        if plan[key]:
            for it in plan[key]:
                lines.append(f"- [{it['severity']}] {it['dimension']} — {it['location']}: {it['finding']}")
                if it.get("suggested_change"):
                    lines.append(f"  - suggested: {it['suggested_change']}")
        else:
            lines.append("- none")
        lines.append("")
    if plan.get("outstanding_questions"):
        lines.append(f"## Outstanding questions — resolve from settled preferences or put to {_actor_name('author')}")
        lines.extend(f"- {q}" for q in plan["outstanding_questions"])
        lines.append("")
    nxt = plan.get("next", {})
    lines.append("## Next")
    if nxt.get("note"):
        lines.append(f"- {nxt['note']}")
    for s in nxt.get("steps", []):
        lines.append(f"- {s}")
    lines.append("")
    path = REPO / "tasks" / task_id / "runs" / "revision-plan.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines), encoding="utf-8")
    return str(path.relative_to(REPO))


# ---------- prompt assembly ----------

def task_state(task_id: str) -> str:
    tdir = REPO / "tasks" / task_id
    if not tdir.is_dir():
        return ""
    lines = []
    for p in sorted(tdir.iterdir()):
        if not p.is_file() or p.name.startswith("."):
            continue
        label = TASK_FILE_NOTES.get(p.name)
        if label is None:
            if p.name.startswith("draft-") and p.name.endswith(".md"):
                label = "draft"
            elif p.name.startswith("research-memo") and p.name.endswith(".md"):
                label = "research memo / addendum"
            elif p.name.startswith("editorial-review") and p.name.endswith(".json"):
                label = "archived editorial review"
        lines.append(f"- {p.relative_to(REPO)} — {label or 'task file'} ({p.stat().st_size} bytes)")
    return "\n".join(lines)


def read_wire_thread(task_id: str) -> str:
    if factory_events is None:
        return ""
    try:
        events = factory_events.read_events(since=0)
    except Exception:
        return ""
    lines = []
    for evt in events:
        if evt.get("task_id") != task_id:
            continue
        # Skip noisy adapter receipts in specialist context; keep substantive notes.
        if evt.get("type") in ("status", "archive"):
            continue
        actor = str(evt.get("actor") or "?").strip().lower()
        who = _actor_name(actor)
        when = str(evt.get("ts") or "")[:16].replace("T", " ")
        kind = evt.get("type") or "note"
        to_actor = str(evt.get("to") or "").strip().lower()
        to_phrase = f" → {_actor_name(to_actor)}" if to_actor else ""
        summary = str(evt.get("summary") or "").strip()
        content = str(evt.get("content") or "").strip()
        text_part = summary or content
        if summary and content and content != summary:
            text_part = f"{summary} — {content}"
        meta = evt.get("meta") if isinstance(evt.get("meta"), dict) else {}
        meta_bits = []
        if meta.get("words") is not None:
            meta_bits.append(f"{meta['words']}/{meta['cap']}" if meta.get("cap") else f"{meta['words']}w")
        if meta.get("lint"):
            meta_bits.append(f"lint {meta['lint']}")
        if meta.get("verdict"):
            meta_bits.append(str(meta["verdict"]))
        if meta.get("artifact"):
            meta_bits.append(str(meta["artifact"]))
        if meta.get("flag"):
            meta_bits.append(f"flag:{meta['flag']}")
        meta_suffix = f" ({', '.join(meta_bits)})" if meta_bits else ""
        lines.append(f"- [{when}] {who} ({kind}{to_phrase}): {text_part}{meta_suffix}")
    text = "\n".join(lines)
    if len(text) > WIRE_CHAR_LIMIT:
        text = "... (earlier notes trimmed)\n" + text[-WIRE_CHAR_LIMIT:]
    return text


def auto_select_inputs(task_id: str, role: str, round_no: int) -> list[str]:
    """Deterministically choose the exact input files for (role, round_no)."""
    tdir = REPO / "tasks" / task_id
    rel = lambda p: str(p.relative_to(REPO))
    inputs = []

    if round_no <= 1:
        if role == "writer":
            memo = tdir / "research-memo.md"
            if memo.is_file():
                inputs.append(rel(memo))
        elif role == "editor":
            draft = tdir / "draft-v1.md"
            if draft.is_file():
                inputs.append(rel(draft))
            memo = tdir / "research-memo.md"
            if memo.is_file():
                inputs.append(rel(memo))
        return inputs

    # Round >= 2
    if role == "researcher":
        prev_draft = tdir / f"draft-v{round_no - 1}.md"
        if not prev_draft.is_file():
            _, prev_draft = latest_artifact(tdir, "draft", ".md")
        if prev_draft and prev_draft.is_file():
            inputs.append(rel(prev_draft))
        _, prev_memo = latest_artifact(tdir, "research-memo", ".md")
        if prev_memo and prev_memo.is_file():
            inputs.append(rel(prev_memo))
    elif role == "writer":
        prev_draft = tdir / f"draft-v{round_no - 1}.md"
        if not prev_draft.is_file():
            _, prev_draft = latest_artifact(tdir, "draft", ".md")
        if prev_draft and prev_draft.is_file():
            inputs.append(rel(prev_draft))
        addendum = tdir / f"research-memo-v{round_no}.md"
        if addendum.is_file():
            inputs.append(rel(addendum))
    elif role == "editor":
        target_draft = tdir / f"draft-v{round_no}.md"
        if not target_draft.is_file():
            _, target_draft = latest_artifact(tdir, "draft", ".md")
        if target_draft and target_draft.is_file():
            inputs.append(rel(target_draft))
        addendum = tdir / f"research-memo-v{round_no}.md"
        if addendum.is_file():
            inputs.append(rel(addendum))
        else:
            _, latest_memo = latest_artifact(tdir, "research-memo", ".md")
            if latest_memo and latest_memo.is_file():
                inputs.append(rel(latest_memo))
    return inputs


def format_inputs_section(input_paths: list[str]) -> str:
    """Inline small inputs; reference large (>12 KB) inputs by path + headings."""
    if not input_paths:
        return ""
    blocks = []
    for raw in input_paths:
        p, content = read_required(raw, "input artifact")
        try:
            display = str(p.relative_to(REPO))
        except ValueError:
            display = str(p)
        if len(content) <= INLINE_CHAR_LIMIT:
            blocks.append(f"### {display}\n\n{content}")
        else:
            headings = [ln.strip() for ln in content.splitlines() if ln.strip().startswith("#")][:20]
            outline = "\n".join(f"  {h}" for h in headings) if headings else "  (no markdown headings)"
            blocks.append(
                f"### {display} (large file: {len(content):,} chars — NOT inlined to save tokens)\n"
                f"Read the relevant sections via `read_file` at: {p}\n"
                f"Section headings:\n{outline}"
            )
    return "\n\n---\n\n".join(blocks)


def findings_block(role: str, task_id: str, round_no: int, source: str = "auto") -> tuple[str, int]:
    """Build FINDINGS IN SCOPE (editor or author) and return (text, count). Hard-fails if missing."""
    resolved_source = detect_feedback_source(task_id, source)
    tdir = REPO / "tasks" / task_id

    if resolved_source == "author":
        dec = parse_decision_file(tdir)
        if not dec:
            fail({"status": "error", "error": f"cannot prepare author revision round: no decision.md in tasks/{task_id}"})
        comment = dec.get("comment") or "(no comment provided — inspect THE WIRE for margin notes)"
        editor_extra = (
            "- REQUIRED for editor on this author-sourced round: list every author note in "
            "`author_notes` as [{\"note\": \"...\", \"status\": \"resolved | partial | open\", "
            "\"comment\": \"one-line assessment <= 120 chars\"}].\n"
            if role == "editor" else ""
        )
        text = (
            f"FINDINGS IN SCOPE (from {_actor_name('author')}'s Copy Desk `dele` mark in decision.md — "
            "this is the COMPLETE scope of this revision round):\n"
            f"- #1 [major] author-feedback — decision.md:\n"
            f"  finding: {comment}\n"
            f"{editor_extra}"
            "- Check THE WIRE for any additional shared context or notes on this round. Do not rewrite passages outside this scope.\n"
        )
        return text, 1

    review_path = find_review_for_round(task_id, role, round_no)
    if review_path is None:
        fail({
            "status": "error",
            "error": (
                f"cannot prepare round {round_no} for {role}: no editorial-review.json "
                f"(or editorial-review-v{round_no - 1}.json) found in tasks/{task_id}"
            ),
        })
    try:
        review = json.loads(review_path.read_text(encoding="utf-8"))
    except ValueError as exc:
        fail({"status": "error", "error": f"{review_path.name} is unreadable JSON: {exc}"})

    issues = review.get("issues") if isinstance(review, dict) else None
    if not isinstance(issues, list):
        issues = []

    picked = []
    for n, issue in enumerate(issues, 1):
        issue = issue if isinstance(issue, dict) else {}
        if role == "researcher" and classify_issue(issue) != "researcher":
            continue
        picked.append((n, issue))

    if not picked:
        fail({
            "status": "error",
            "error": f"0 findings in scope for {role} round {round_no} (source: {review_path.name}); skip this role.",
        })

    lines = [
        f"FINDINGS IN SCOPE (from Ada's {review_path.name} — this list is the COMPLETE scope "
        "of this round; nothing outside it is in scope):"
    ]
    for n, issue in picked:
        lines.append(
            f"- #{n} [{issue.get('severity')}] {issue.get('dimension')} — {issue.get('location')}:"
        )
        lines.append(f"  finding: {issue.get('finding')}")
        if issue.get("evidence"):
            lines.append(f"  evidence: {issue.get('evidence')}")
        if issue.get("suggested_change"):
            lines.append(f"  suggested change: {issue.get('suggested_change')}")
    lines.append(
        "- Any resolved answers on open questions are in THE WIRE; align with them. "
        "Do not act on anything beyond these findings."
    )
    return "\n".join(lines) + "\n", len(picked)


def build_prompt(
    *,
    role: str,
    task_id: str,
    round_no: int,
    brief_body: str,
    brief_meta_block: str,
    context_files: list[str],
    input_paths: list[str],
    wire: str,
    out_rel: str,
    findings_text: str | None = None,
    lint_summary: str | None = None,
    rulings_text: str | None = None,
    recent_marks_text: str | None = None,
    extra_spec_text: str | None = None,
) -> str:
    cfg = _role_cfg(role)
    spec = REVISION_SPEC[role] if round_no > 1 else read_required(cfg["spec"], "role spec")[1]
    if extra_spec_text and round_no <= 1:
        spec = spec.rstrip() + "\n\n---\n\n" + extra_spec_text.strip()
    context_chunks = []
    for cf in context_files:
        _, text = read_required(cf, "context file")
        context_chunks.append(text)
    context_text = "\n\n---\n\n".join(context_chunks)

    inputs_text = format_inputs_section(input_paths)
    round_note = (
        f"REVISION ROUND {round_no}: scoped response to review findings. Do ONLY what is listed.\n\n"
        if round_no > 1 else ""
    )

    parts = [
        f"{cfg['persona']}\n",
        f"{round_note}ROLE SPEC & SCOPE:\n{spec}\n",
        f"SHARED DESK KNOWLEDGE ({', '.join(context_files)}):\n{context_text}\n",
    ]
    if rulings_text:
        parts.append(
            "SETTLED EDITORIAL RULINGS (scoped from decisions/editorial-decisions.md — apply directly):\n"
            f"{rulings_text}\n"
        )
    if recent_marks_text:
        parts.append(
            "RECENT AUTHOR TASTE SIGNALS (auto-collected from recent Copy Desk marks — notice what earned dele vs. stet):\n"
            f"{recent_marks_text}\n"
        )
    parts.append(f"WHO'S WHO (Shared Copy Desk):\n{_roster()}\n")
    state = task_state(task_id)
    if state:
        parts.append(f"TASK STATE (files on disk — read any with read_file if needed):\n{state}\n")
    parts.append(f"BRIEF METADATA:\n{brief_meta_block}\n")
    parts.append(f"THE BRIEF:\n{brief_body}\n")
    if findings_text:
        parts.append(findings_text)
    if lint_summary:
        parts.append(
            "PRE-FLIGHT LINT (deterministic Python checks on the draft — trust these exact "
            "counts and mechanical flags; focus your review on accuracy, structure, voice, "
            f"and craft):\n{lint_summary}\n"
        )
    if wire:
        parts.append(f"THE WIRE (task notes so far, oldest first):\n{wire}\n")
    if inputs_text:
        parts.append(f"INPUT ARTIFACTS (do not contradict verified claims):\n{inputs_text}\n")

    parts.append(
        f"YOUR OUTPUT:\n{produce_text(role, round_no)}\n\n"
        f"Write the artifact itself to: {REPO / out_rel}\n"
        "Use your write_file tool. The file must contain ONLY the artifact — no preamble or commentary.\n"
        "Do NOT run shell commands to post to the wire yourself. Instead, end your final reply with:\n"
        f"wrote {out_rel}\n"
        "Optionally, ONLY if another actor genuinely needs a flag, question, or key choice not "
        "obvious from the artifact, add up to 2 lines directly underneath in this exact format:\n"
        "wire: <kind> [-> <actor>] | <headline <= 90 chars> [|| <optional detail>]\n"
        "(kind = note | question | handoff | flag:<factual|org|publishing|sensitive>; "
        "actor = coordinator | author | researcher | writer | editor)\n"
    )
    return "\n".join(parts)


# ---------- wire posting & structured wire line parsing ----------

def _already_started(role: str, task_id: str) -> bool:
    """Avoid spamming duplicate `started` events when `prepare` is retried."""
    if factory_events is None:
        return False
    try:
        events = factory_events.read_events(since=0)
    except Exception:
        return False
    for evt in reversed(events):
        if evt.get("task_id") == task_id and evt.get("actor") == role:
            return evt.get("type") == "status" and str(evt.get("content") or "").lower().startswith("start")
    return False


def _clip_headline(text: str, limit: int = 90) -> tuple[str, str]:
    """Split text into (summary <= limit, overflow_detail)."""
    s = (text or "").strip()
    if not s:
        return "", ""
    first_line = s.splitlines()[0].strip()
    rest = "\n".join(s.splitlines()[1:]).strip()
    if len(first_line) <= limit:
        return first_line, rest
    return first_line[: limit - 1].rstrip() + "…", s


def _started_duration_s(role: str, task_id: str) -> int | None:
    """Compute elapsed seconds since this actor's most recent `started` event on task_id."""
    if factory_events is None:
        return None
    try:
        events = factory_events.read_events(since=0)
    except Exception:
        return None
    for evt in reversed(events):
        if evt.get("task_id") != task_id or evt.get("actor") != role:
            continue
        if evt.get("type") == "status" and str(evt.get("content") or "").lower().startswith("start"):
            raw = str(evt.get("ts") or "").strip()
            if raw.endswith("Z"):
                raw = raw[:-1] + "+00:00"
            try:
                started = datetime.fromisoformat(raw).timestamp()
                return max(1, int(round(datetime.now(timezone.utc).timestamp() - started)))
            except ValueError:
                return None
        if evt.get("type") in ("handoff", "artifact"):
            return None
    return None


def post_event(actor: str, etype: str, content: str = "", task_id=None, to=None, summary=None, meta=None):
    if factory_events is None:
        print(f"[execute_specialist] event log unavailable: {_EVENTS_IMPORT_ERROR}", file=sys.stderr)
        return None
    try:
        event = factory_events.append_event(
            actor, etype, content, task_id=task_id, to=to, summary=summary, meta=meta
        )
        print(
            f"[execute_specialist] event #{event.get('id')} {actor}/{etype}"
            + (f"->{to}" if to else "")
            + f" task={task_id}",
            file=sys.stderr,
        )
        return event
    except Exception as exc:
        print(f"[execute_specialist] warning: could not post {etype} event: {exc!r}", file=sys.stderr)
        return None


def parse_wire_spec(line: str) -> dict | None:
    """Parse `wire: <kind> [-> <actor>] | <headline <= 90 chars> [|| <optional detail>]`."""
    s = (line or "").strip()
    if s.lower().startswith("wire:"):
        s = s[5:].strip()
    if not s or s.lower() == "none" or "|" not in s:
        return None
    head, payload = s.split("|", 1)
    payload = payload.strip()
    if not payload:
        return None
    if "||" in payload:
        raw_sum, raw_detail = payload.split("||", 1)
        summary, overflow = _clip_headline(raw_sum.strip(), 90)
        detail = raw_detail.strip()
        if overflow and detail:
            detail = overflow + "\n\n" + detail
        elif overflow:
            detail = overflow
    else:
        summary, detail = _clip_headline(payload, 90)

    head = head.strip()
    to_actor = None
    for arrow in ("->", "→"):
        if arrow in head:
            kind_part, to_part = head.split(arrow, 1)
            raw_to = to_part.strip().lower()
            raw_to = _normalize_actor(raw_to)
            if raw_to in VALID_ACTORS:
                to_actor = raw_to
            head = kind_part.strip()
            break

    kind_raw = head.lower()
    flag_cat = None
    if kind_raw.startswith("flag:"):
        kind = "flag"
        cat = kind_raw.split(":", 1)[1].strip()
        flag_cat = cat if cat in VALID_FLAG_CATEGORIES else "factual"
    elif kind_raw == "flag":
        kind = "flag"
        flag_cat = "factual"
    elif kind_raw in VALID_WIRE_KINDS:
        kind = kind_raw
    else:
        kind = "note"

    spec = {"type": kind, "to": to_actor, "summary": summary, "content": detail}
    if flag_cat:
        spec["meta"] = {"flag": flag_cat}
    return spec


def extract_wire_specs(wire_args: list[str], wire_text: str | None) -> list[dict]:
    specs = []
    for raw in wire_args or []:
        parsed = parse_wire_spec(raw)
        if parsed:
            specs.append(parsed)
    if wire_text:
        for line in wire_text.splitlines():
            if line.strip().lower().startswith("wire:"):
                parsed = parse_wire_spec(line)
                if parsed:
                    specs.append(parsed)
    return specs[:3]  # cap at 3 per run


# ---------- artifact validation ----------

def validate_artifact(role: str, text: str) -> list[str]:
    if not text.strip():
        return ["artifact file is empty"]
    if role != "editor":
        return []
    try:
        obj = json.loads(text)
    except ValueError as exc:
        return [f"editorial-review.json is not valid JSON: {exc}"]
    if not isinstance(obj, dict):
        return ["editorial-review.json must be a JSON object"]
    problems = []
    if obj.get("verdict") not in EDITOR_VERDICTS:
        problems.append(f"verdict must be one of {EDITOR_VERDICTS}, got {obj.get('verdict')!r}")
    if "issues" in obj and not isinstance(obj["issues"], list):
        problems.append("issues must be an array")
    return problems


# ---------- commands ----------

def _load_brief(task_id: str, brief_arg: str | None, brief_text_arg: str | None) -> tuple[dict, str, str]:
    """Return (meta_dict, brief_body, full_brief_text)."""
    if brief_text_arg is not None:
        meta, body = factory_lint.parse_brief_meta(brief_text_arg)
        return meta, body, brief_text_arg
    brief_path = brief_arg or f"tasks/{task_id}/brief.md"
    _, full = read_required(brief_path, "brief")
    meta, body = factory_lint.parse_brief_meta(full)
    return meta, body, full


def _infer_prepare_round(task_id: str, role: str) -> int:
    """Safe default round when --round is omitted."""
    tdir = REPO / "tasks" / task_id
    out1 = tdir / output_name(role, 1)
    if not out1.is_file():
        return 1
    # Round 1 artifact already exists: only bump if a review or iterate decision exists.
    has_feedback = (tdir / "editorial-review.json").is_file() or (
        (dec := parse_decision_file(tdir)) is not None and dec.get("verdict") in ("iterate", "revise")
    )
    return _next_round(task_id, role) if has_feedback else 1


def _infer_record_round(task_id: str, role: str) -> int:
    """Match the latest prepared prompt round (or latest artifact round)."""
    runs_dir = REPO / "tasks" / task_id / "runs"
    best = 1
    if runs_dir.is_dir():
        for p in runs_dir.glob(f"{role}-round*.prompt.md"):
            m = re.fullmatch(rf"{re.escape(role)}-round(\d+)\.prompt\.md", p.name)
            if m:
                best = max(best, int(m.group(1)))
    return best


def cmd_prepare(args):
    round_no = int(args.round) if args.round is not None else _infer_prepare_round(args.task_id, args.role)
    round_no = max(1, round_no)
    out_rel = f"tasks/{args.task_id}/{output_name(args.role, round_no)}"

    meta, brief_body, full_brief = _load_brief(args.task_id, args.brief, args.brief_text)
    word_limit = factory_lint.infer_word_limit(full_brief, meta)
    project, context_files = resolve_context_files(
        meta, args.project, args.include_profile, args.context, no_profile=args.no_profile
    )
    rulings = load_settled_rulings(project)
    rulings_text = format_settled_rulings(rulings)
    recent_marks = (
        load_recent_author_marks(project, exclude_task_id=args.task_id)
        if args.role in ("writer", "editor")
        else []
    )
    recent_marks_text = format_recent_author_marks(recent_marks)
    brief_meta_block = format_brief_meta(meta, project, word_limit)

    input_paths = list(args.input) if args.input else auto_select_inputs(args.task_id, args.role, round_no)
    # Validate all inputs exist upfront before touching any files or posting events
    for inp in input_paths:
        read_required(inp, "input artifact")

    findings_text = None
    findings_count = 0
    if round_no > 1:
        findings_text, findings_count = findings_block(args.role, args.task_id, round_no, source=args.source)

    # Automatic pre-flight lint for editor runs
    lint_result = None
    lint_summary = None
    if args.role == "editor":
        draft_candidates = [p for p in input_paths if Path(p).name.startswith("draft-")]
        if draft_candidates:
            _, draft_text = read_required(draft_candidates[0], "draft")
            lint_result = factory_lint.lint_draft(
                draft_text, project=project, word_limit=word_limit, content_type=meta.get("type")
            )
            lint_summary = factory_lint.format_lint_report(lint_result)

    wire = read_wire_thread(args.task_id)
    extra_spec_text = None
    if args.role == "researcher" and round_no <= 1:
        depth = infer_research_depth(meta, word_limit)
        ctype = str(meta.get("type") or "").strip().lower()
        ref_path = REPO / "workflows" / "references" / "research-methodology.md"
        if (depth == "deep" or ctype == "research") and ref_path.is_file():
            extra_spec_text = ref_path.read_text(encoding="utf-8")

    prompt = build_prompt(
        role=args.role,
        task_id=args.task_id,
        round_no=round_no,
        brief_body=brief_body,
        brief_meta_block=brief_meta_block,
        context_files=context_files,
        input_paths=input_paths,
        wire=wire,
        out_rel=out_rel,
        findings_text=findings_text,
        lint_summary=lint_summary,
        rulings_text=rulings_text,
        recent_marks_text=recent_marks_text,
        extra_spec_text=extra_spec_text,
    )

    archived = None
    if args.role == "editor" and round_no > 1:
        archived = archive_previous_review(args.task_id, round_no)

    prompt_dir = REPO / "tasks" / args.task_id / "runs"
    prompt_dir.mkdir(parents=True, exist_ok=True)
    prompt_path = prompt_dir / (
        f"{args.role}.prompt.md" if round_no <= 1 else f"{args.role}-round{round_no}.prompt.md"
    )
    prompt_path.write_text(prompt, encoding="utf-8")

    print(
        f"[execute_specialist] prepare role={args.role} task={args.task_id} round={round_no} "
        f"project={project or 'none'} chars={len(prompt)}",
        file=sys.stderr,
    )
    if not args.dry_run and not _already_started(args.role, args.task_id):
        post_event(args.role, "status", "started", task_id=args.task_id, meta={"round": round_no})

    result = {
        "status": "prepared",
        "role": args.role,
        "specialist": _role_cfg(args.role)["name"],
        "task_id": args.task_id,
        "round": round_no,
        "project": project,
        "project_pack_loaded": has_project_pack(project),
        "target": meta.get("target"),
        "context_files": context_files,
        "rulings_loaded": len(rulings),
        "recent_marks_loaded": len(recent_marks),
        "inputs": input_paths,
        "prompt_file": str(prompt_path.relative_to(REPO)),
        "prompt_abs_path": str(prompt_path),
        "output": out_rel,
        "output_abs_path": str(REPO / out_rel),
        "chars": len(prompt),
        "findings_in_scope": findings_count,
        "wire_events": wire.count("\n") + 1 if wire else 0,
    }
    if archived is not None:
        result["archived_review"] = str(archived.relative_to(REPO))
    if lint_result is not None:
        result["preflight_lint"] = lint_result
    print(json.dumps(result, ensure_ascii=False, indent=2))
    sys.exit(0)


def cmd_record(args):
    round_no = int(args.round) if args.round is not None else _infer_record_round(args.task_id, args.role)
    round_no = max(1, round_no)
    out_rel = f"tasks/{args.task_id}/{output_name(args.role, round_no)}"
    out_path = REPO / out_rel

    if not out_path.is_file():
        fail({
            "status": "error",
            "error": f"artifact not found: {out_rel}",
            "role": args.role,
            "task_id": args.task_id,
            "round": round_no,
        })
    text = out_path.read_text(encoding="utf-8")
    problems = validate_artifact(args.role, text)
    if problems:
        fail({
            "status": "error",
            "error": "artifact failed validation",
            "problems": problems,
            "role": args.role,
            "task_id": args.task_id,
            "round": round_no,
        })

    # Load brief metadata (used for writer lint and researcher standalone routing)
    brief_path = REPO / "tasks" / args.task_id / "brief.md"
    rec_meta, full_brief = ({}, "")
    if brief_path.is_file():
        full_brief = brief_path.read_text(encoding="utf-8")
        rec_meta, _ = factory_lint.parse_brief_meta(full_brief)
    is_standalone_research = str(rec_meta.get("type") or "").strip().lower() == "research"

    # Pre-flight lint automatically on writer artifacts
    lint_result = None
    if args.role == "writer":
        project = args.project if args.project is not None else rec_meta.get("project")
        if isinstance(project, str) and project.strip().lower() in ("", "none", "null"):
            project = None
        word_limit = factory_lint.infer_word_limit(full_brief, rec_meta)
        lint_result = factory_lint.lint_draft(
            text, project=project, word_limit=word_limit, content_type=rec_meta.get("type")
        )

    wire_specs = extract_wire_specs(args.wire, args.wire_text)
    posted_wire = []
    if not args.dry_run:
        # v3: ONE structured handoff per specialist run (replaces artifact + duplicate handoffs)
        handoff_spec = next((s for s in wire_specs if s["type"] == "handoff"), None)
        other_specs = [s for s in wire_specs if s["type"] != "handoff"]

        meta_out: dict = {"artifact": out_path.name, "round": round_no}
        dur = _started_duration_s(args.role, args.task_id)
        if dur is not None:
            meta_out["duration_s"] = dur

        editor_verdict = None
        if args.role == "writer" and lint_result is not None:
            meta_out["words"] = lint_result.get("word_count", 0)
            if lint_result.get("word_limit") is not None:
                meta_out["cap"] = lint_result["word_limit"]
            meta_out["lint"] = "pass" if lint_result.get("pass") else "fail"
            meta_out["lint_errors"] = len(lint_result.get("errors") or [])
        elif args.role == "editor":
            try:
                rev_obj = json.loads(text)
            except ValueError:
                rev_obj = {}
            editor_verdict = str(rev_obj.get("verdict") or "").strip().lower() or None
            if editor_verdict:
                meta_out["verdict"] = editor_verdict
            counts = {"blocker": 0, "major": 0, "minor": 0}
            for iss in rev_obj.get("issues") or []:
                if isinstance(iss, dict):
                    sev = str(iss.get("severity") or "").strip().lower()
                    if sev in counts:
                        counts[sev] += 1
            meta_out["counts"] = counts

        default_summary = {
            "researcher": f"Research memo v{round_no} ready",
            "writer": f"Draft v{round_no} ready",
            "editor": f"Review r{round_no}: {editor_verdict or 'filed'}",
        }[args.role]

        if args.note and args.note.strip():
            summary, overflow = _clip_headline(args.note.strip(), 90)
        elif handoff_spec and handoff_spec.get("summary"):
            summary, overflow = handoff_spec["summary"], ""
        else:
            summary, overflow = default_summary, ""

        detail_parts = []
        if overflow:
            detail_parts.append(overflow)
        if handoff_spec and handoff_spec.get("content"):
            detail_parts.append(handoff_spec["content"])
        content_body = "\n\n".join(detail_parts)

        default_next = "coordinator" if (args.role == "researcher" and is_standalone_research) else NEXT_ACTOR_FOR_ROLE.get(args.role)
        to_actor = (handoff_spec.get("to") if handoff_spec else None) or default_next
        evt = post_event(
            args.role, "handoff", content_body,
            task_id=args.task_id, to=to_actor, summary=summary, meta=meta_out,
        )
        if evt:
            posted_wire.append(evt.get("id"))

        for spec in other_specs:
            sub_evt = post_event(
                args.role, spec["type"], spec.get("content") or "",
                task_id=args.task_id, to=spec.get("to"),
                summary=spec.get("summary"), meta=spec.get("meta"),
            )
            if sub_evt:
                posted_wire.append(sub_evt.get("id"))

    out = {
        "status": "ok",
        "role": args.role,
        "specialist": _role_cfg(args.role)["name"],
        "task_id": args.task_id,
        "round": round_no,
        "output": out_rel,
        "chars": len(text),
        "wire_posted": posted_wire,
    }
    if lint_result is not None:
        out["lint"] = lint_result
    print(json.dumps(out, ensure_ascii=False, indent=2))
    sys.exit(0)


def cmd_route(args):
    plan = build_routing(args.task_id, source=args.source)
    plan_file = write_revision_plan(args.task_id, plan)
    posted_id = None
    if getattr(args, "post", False) and plan.get("next", {}).get("action") == "revise":
        has_res = bool(plan["researcher_issues"])
        first_actor = "researcher" if has_res else "writer"
        first_name = _actor_name("researcher") if has_res else _actor_name("writer")
        rounds = plan.get("next", {}).get("rounds") or {}
        target_round = rounds.get(first_actor) or rounds.get("writer") or 2
        all_iss = plan["researcher_issues"] + plan["writer_issues"]
        counts = {"blocker": 0, "major": 0, "minor": 0}
        for it in all_iss:
            sev = str(it.get("severity") or "").strip().lower()
            if sev in counts:
                counts[sev] += 1
        summary = f"Round {target_round}: {len(all_iss)} findings → {first_name}"
        evt = post_event(
            "coordinator", "handoff", "",
            task_id=args.task_id, to=first_actor,
            summary=summary[:90],
            meta={"round": target_round, "counts": counts},
        )
        if evt:
            posted_id = evt.get("id")

    out = {
        "task_id": plan["task_id"],
        "source": plan["source"],
        "verdict": plan["verdict"],
        "researcher_issues": len(plan["researcher_issues"]),
        "writer_issues": len(plan["writer_issues"]),
        "outstanding_questions": len(plan["outstanding_questions"]),
        "plan_file": plan_file,
        "next": plan["next"],
        "researcher_issue_details": plan["researcher_issues"],
    }
    if posted_id is not None:
        out["wire_posted"] = posted_id
    print(json.dumps(out, indent=2, ensure_ascii=False))
    sys.exit(0)


def cmd_lint(args):
    tdir = REPO / "tasks" / args.task_id
    if args.draft:
        draft_path, draft_text = read_required(args.draft, "draft")
    else:
        _, draft_path = latest_artifact(tdir, "draft", ".md")
        if draft_path is None:
            fail({"status": "error", "error": f"no draft-v*.md found in tasks/{args.task_id}"})
        draft_text = draft_path.read_text(encoding="utf-8")

    meta, _, full_brief = _load_brief(args.task_id, args.brief, None)
    project = args.project if args.project is not None else meta.get("project")
    if isinstance(project, str) and project.strip().lower() in ("", "none", "null"):
        project = None
    word_limit = factory_lint.infer_word_limit(full_brief, meta)
    res = factory_lint.lint_draft(
        draft_text, project=project, word_limit=word_limit, content_type=meta.get("type")
    )
    res["draft"] = str(draft_path.relative_to(REPO)) if draft_path.is_relative_to(REPO) else str(draft_path)
    print(json.dumps(res, indent=2, ensure_ascii=False))
    sys.exit(0 if res["pass"] else 2)


def cmd_learn(args):
    """Append a distilled taste/editorial ruling to decisions/editorial-decisions.md."""
    path = REPO / "decisions" / "editorial-decisions.md"
    if not path.is_file():
        fail({"status": "error", "error": "decisions/editorial-decisions.md not found"})
    scope = args.scope.strip().lower()
    if scope != "universal" and not scope.startswith("project:"):
        fail({"status": "error", "error": "scope must be 'universal' or 'project:<name>'"})
    ruling = " ".join((args.ruling or "").strip().split()).replace("|", "/")
    source = " ".join((args.source or "").strip().split()).replace("|", "/")
    if not ruling:
        fail({"status": "error", "error": "ruling text cannot be empty"})

    today = args.date or datetime.now(timezone.utc).strftime("%Y-%m-%d")
    existing = load_settled_rulings(scope.split(":", 1)[1] if scope.startswith("project:") else None)
    if any(r["scope"] == scope and r["ruling"].lower() == ruling.lower() for r in existing):
        print(json.dumps({"status": "duplicate", "scope": scope, "ruling": ruling}, ensure_ascii=False))
        sys.exit(0)

    lines = path.read_text(encoding="utf-8").splitlines()
    in_section = False
    insert_at = None
    for idx, raw in enumerate(lines):
        s = raw.strip()
        if s.lower().startswith("## settled rulings"):
            in_section = True
            continue
        if in_section and s.startswith("## "):
            break
        if in_section and s.startswith("|"):
            insert_at = idx + 1
    if insert_at is None:
        fail({"status": "error", "error": "could not locate Settled Rulings table in decisions/editorial-decisions.md"})

    new_row = f"| {today} | `{scope}` | {ruling} | {source or 'Copy Desk'} |"
    lines.insert(insert_at, new_row)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(json.dumps({
        "status": "ok",
        "file": "decisions/editorial-decisions.md",
        "row": new_row,
    }, ensure_ascii=False, indent=2))
    sys.exit(0)


def cmd_export(args):
    """Sync the final stet-approved artifact to `target:` in brief.md (or --target)."""
    tdir = REPO / "tasks" / args.task_id
    if not tdir.is_dir():
        fail({"status": "error", "error": f"task directory not found: tasks/{args.task_id}"})

    dec = parse_decision_file(tdir)
    if not args.force and (not dec or dec.get("verdict") != "accept"):
        fail({
            "status": "error",
            "error": (
                f"refusing to export tasks/{args.task_id}: {_actor_name('author')} has not marked stet (accept) yet "
                "(pass --force only if explicitly requested)"
            ),
        })

    meta, _, _ = _load_brief(args.task_id, args.brief, None)
    raw_target = args.target or meta.get("target")
    if not raw_target or not isinstance(raw_target, str) or not raw_target.strip():
        fail({"status": "error", "error": f"no target path specified (set `target:` in tasks/{args.task_id}/brief.md or pass --target)"})

    target_path = Path(raw_target).expanduser()
    if not target_path.is_absolute():
        fail({"status": "error", "error": f"target path must be absolute: {raw_target}"})

    _, src_path = latest_artifact(tdir, "draft", ".md")
    if src_path is None:
        _, src_path = latest_artifact(tdir, "research-memo", ".md")
    if src_path is None:
        fail({"status": "error", "error": f"no draft or research-memo found to export in tasks/{args.task_id}"})

    content = src_path.read_text(encoding="utf-8")
    target_path.parent.mkdir(parents=True, exist_ok=True)
    target_path.write_text(content, encoding="utf-8")

    evt = None
    if not args.dry_run:
        evt = post_event(
            "coordinator", "note", f"Synced {src_path.name} → {target_path}",
            task_id=args.task_id,
            summary=f"Exported {src_path.name} to {target_path.name}",
            meta={"artifact": src_path.name, "target": str(target_path)},
        )

    print(json.dumps({
        "status": "ok",
        "task_id": args.task_id,
        "source": str(src_path.relative_to(REPO)),
        "target": str(target_path),
        "bytes": len(content.encode("utf-8")),
        "wire_event": evt.get("id") if evt else None,
    }, ensure_ascii=False, indent=2))
    sys.exit(0)


def cmd_init_project(args):
    """Scaffold a new project pack at projects/<slug>/{principles.md,glossary.md,lint.json}."""
    slug = normalize_project_slug(args.slug)
    if not slug:
        fail({"status": "error", "error": "project slug is required"})
    label = (args.label or slug.upper()).strip()
    pdir = REPO / "projects" / slug
    pdir.mkdir(parents=True, exist_ok=True)

    templates = {
        "principles.md": (
            f"# {label} editorial principles\n\n"
            f"Project layer on top of the [universal voice constitution](../../constitution/writing-voice.md); "
            f"where they conflict, these principles prevail (more specific).\n\n"
            f"## Positioning & audience\n\n"
            f"- **What {label} is / is not:** (define core boundaries)\n"
            f"- **Primary audience:** (define target reader and technical calibration)\n\n"
            f"## Tone & framing rules\n\n"
            f"- (add project-specific register, framing, and anti-patterns)\n\n"
            f"## Edit-time checklist\n\n"
            f"- (add project-specific checks Ada should run on every piece)\n"
        ),
        "glossary.md": (
            f"# {label} Terminology Glossary\n\n"
            f"Shared terminology authority for {label} research and writing.\n\n"
            f"| Term | Status | Notes |\n"
            f"| --- | --- | --- |\n"
            f"| {label} | settled | Primary project name. |\n"
        ),
        "lint.json": json.dumps({
            "label": label,
            "retired_names": [],
            "banned_phrases": [],
            "warn_patterns": [],
            "note_patterns": [],
        }, indent=2) + "\n",
    }

    created = []
    skipped = []
    for fname, body in templates.items():
        fpath = pdir / fname
        if fpath.exists() and not args.force:
            skipped.append(str(fpath.relative_to(REPO)))
            continue
        fpath.write_text(body, encoding="utf-8")
        created.append(str(fpath.relative_to(REPO)))

    print(json.dumps({
        "status": "ok",
        "project": slug,
        "label": label,
        "created": created,
        "skipped": skipped,
    }, ensure_ascii=False, indent=2))
    sys.exit(0)


def cmd_init(args):
    """Initialize factory.json with your desk/author/coordinator names and author profile."""
    cfg = _cfg()
    if args.author:
        cfg["actors"]["author"]["name"] = args.author.strip()
    if args.coordinator:
        cfg["actors"]["coordinator"]["name"] = args.coordinator.strip()
    if args.desk_name:
        cfg["desk_name"] = args.desk_name.strip()
    if args.port is not None:
        cfg["port"] = int(args.port)

    cfg_path = factory_config.save_config(cfg, REPO)

    created = []
    profile_rel = factory_config.author_profile_relpath(cfg)
    profile_path = REPO / profile_rel
    example_path = REPO / "constitution" / "author-profile.example.md"
    if example_path.is_file() and (not profile_path.exists() or args.force):
        body = example_path.read_text(encoding="utf-8")
        author_nm = cfg["actors"]["author"]["name"]
        body = body.replace("[Your Name]", author_nm)
        profile_path.parent.mkdir(parents=True, exist_ok=True)
        profile_path.write_text(body, encoding="utf-8")
        created.append(profile_rel)

    print(json.dumps({
        "status": "ok",
        "config": str(cfg_path.relative_to(REPO)),
        "desk_name": cfg["desk_name"],
        "port": cfg["port"],
        "author": cfg["actors"]["author"]["name"],
        "coordinator": cfg["actors"]["coordinator"]["name"],
        "created": created,
    }, ensure_ascii=False, indent=2))
    sys.exit(0)


def main():
    ap = argparse.ArgumentParser(
        description="Content Factory specialist adapter — harness-agnostic prepare/record/route/lint/learn/export/init-project."
    )
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_prep = sub.add_parser("prepare", help="assemble scoped prompt + post started")
    p_prep.add_argument("--role", required=True, choices=list(ROLES))
    p_prep.add_argument("--task-id", required=True)
    p_prep.add_argument("--brief", default=None, help="path to brief.md (defaults to tasks/<id>/brief.md)")
    p_prep.add_argument("--brief-text", default=None, help="explicit literal brief text (instead of a file)")
    p_prep.add_argument("--project", default=None, help="override brief frontmatter project (e.g. example-protocol, acme, none)")
    p_prep.add_argument("--include-profile", action="store_true", help="force-include configured author profile (default: included when present)")
    p_prep.add_argument("--no-profile", action="store_true", help="omit configured author profile")
    p_prep.add_argument("--input", action="append", default=[], help="explicit input artifact path (auto-discovered if omitted)")
    p_prep.add_argument("--context", action="append", default=[], help="extra context file path (repeatable)")
    p_prep.add_argument("--round", type=int, default=None, help="revision round (auto-inferred if omitted)")
    p_prep.add_argument("--source", choices=("auto", "ada", "author"), default="auto",
                        help="feedback source for round >= 2 (default: auto)")
    p_prep.add_argument("--dry-run", action="store_true", help="write prompt without posting wire events")
    p_prep.set_defaults(func=cmd_prepare)

    p_rec = sub.add_parser("record", help="validate artifact, lint drafts, post artifact + structured wire notes")
    p_rec.add_argument("--role", required=True, choices=list(ROLES))
    p_rec.add_argument("--task-id", required=True)
    p_rec.add_argument("--round", type=int, default=None, help="revision round (auto-matches latest prepared round if omitted)")
    p_rec.add_argument("--project", default=None, help="override brief project for writer lint")
    p_rec.add_argument("--note", default=None, help="optional handoff note posted if no wire handoff was supplied")
    p_rec.add_argument("--wire", action="append", default=[],
                       help='structured wire line: "<kind> [-> <actor>] | <message>" (repeatable)')
    p_rec.add_argument("--wire-text", default=None,
                       help="raw specialist reply text; any `wire:` lines are parsed and posted")
    p_rec.add_argument("--dry-run", action="store_true", help="validate & lint without posting wire events")
    p_rec.set_defaults(func=cmd_record)

    p_route = sub.add_parser("route", help="route editor review findings or author dele mark")
    p_route.add_argument("--task-id", required=True)
    p_route.add_argument("--source", choices=("auto", "ada", "author"), default="auto",
                         help="feedback source to route (default: auto)")
    p_route.add_argument("--post", action="store_true",
                         help="post coordinator routing handoff to the wire")
    p_route.set_defaults(func=cmd_route)

    p_lint = sub.add_parser("lint", help="run deterministic pre-flight lint on a task's draft")
    p_lint.add_argument("--task-id", required=True)
    p_lint.add_argument("--draft", default=None, help="specific draft path (defaults to latest draft-v*.md)")
    p_lint.add_argument("--brief", default=None, help="brief path (defaults to tasks/<id>/brief.md)")
    p_lint.add_argument("--project", default=None, help="override brief project")
    p_lint.set_defaults(func=cmd_lint)

    p_learn = sub.add_parser("learn", help="record a distilled taste/editorial ruling into decisions/editorial-decisions.md")
    p_learn.add_argument("--scope", required=True, help="universal or project:<name>")
    p_learn.add_argument("--ruling", required=True, help="concise actionable taste or editorial rule")
    p_learn.add_argument("--source", default="Copy Desk", help="provenance (e.g. t003 Author dele)")
    p_learn.add_argument("--date", default=None, help="YYYY-MM-DD (defaults to today UTC)")
    p_learn.set_defaults(func=cmd_learn)

    p_exp = sub.add_parser("export", help="sync stet-approved artifact to `target:` path in brief.md")
    p_exp.add_argument("--task-id", required=True)
    p_exp.add_argument("--target", default=None, help="explicit absolute target path (overrides brief.md `target:`)")
    p_exp.add_argument("--brief", default=None, help="brief path (defaults to tasks/<id>/brief.md)")
    p_exp.add_argument("--force", action="store_true", help="export even if author has not marked stet")
    p_exp.add_argument("--dry-run", action="store_true", help="write target file without posting wire note")
    p_exp.set_defaults(func=cmd_export)

    p_init_desk = sub.add_parser("init", help="personalize factory.json and scaffold constitution/author-profile.md")
    p_init_desk.add_argument("--author", default=None, help="your display name on the Copy Desk (e.g. 'Jane Doe')")
    p_init_desk.add_argument("--coordinator", default=None, help="coordinator display name (default: Nora)")
    p_init_desk.add_argument("--desk-name", default=None, help="masthead name (default: The Copy Desk)")
    p_init_desk.add_argument("--port", type=int, default=None, help="Copy Desk HTTP port (default: 8765)")
    p_init_desk.add_argument("--force", action="store_true", help="overwrite existing author-profile.md from template")
    p_init_desk.set_defaults(func=cmd_init)

    p_init = sub.add_parser("init-project", help="scaffold a new project pack in projects/<slug>/")
    p_init.add_argument("slug", help="lowercase project slug (e.g. example-protocol, acme, personal-blog)")
    p_init.add_argument("--label", default=None, help="display label (defaults to uppercase slug)")
    p_init.add_argument("--force", action="store_true", help="overwrite existing files in projects/<slug>/")
    p_init.set_defaults(func=cmd_init_project)

    args = ap.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
