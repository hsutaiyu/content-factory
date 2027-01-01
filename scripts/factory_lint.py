#!/usr/bin/env python3
"""Content Factory — deterministic pre-flight linter for drafts.

Checks universal mechanical rules from `constitution/writing-voice.md` and,
when a task's `project` has a declarative `projects/<name>/lint.json`, applies
that project's retired names, banned phrases, pattern warnings/notes, and any
optional overrides (zero project rules hardcoded in Python):
  - Word count vs. brief word_limit
  - Em dashes (—) and double hyphens (--) in prose (flags quoted vs. unquoted)
  - Straight quotes / apostrophes in prose (outside code blocks/inline code)
  - Banned slop words & phrases; filler words (warnings)
  - Project-scoped rules loaded dynamically from `projects/<name>/lint.json`

Stdlib only. Usable as a module or CLI:
  python3 scripts/factory_lint.py tasks/t002-state-expiry-explainer/draft-v2.md --brief tasks/t002-state-expiry-explainer/brief.md
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent


def parse_brief_meta(brief_text: str) -> tuple[dict, str]:
    """Parse optional leading YAML frontmatter from brief.md."""
    text = brief_text or ""
    if not text.startswith("---"):
        return {}, text
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return {}, text
    end_idx = None
    for i in range(1, len(lines)):
        if lines[i].strip() in ("---", "..."):
            end_idx = i
            break
    if end_idx is None:
        return {}, text

    meta = {}
    for raw in lines[1:end_idx]:
        line = raw.strip()
        if not line or line.startswith("#") or ":" not in line:
            continue
        k, v = line.split(":", 1)
        key = k.strip().lower().replace("-", "_")
        val = v.strip()
        if val and val[0] not in ('"', "'") and " #" in val:
            val = val.split(" #", 1)[0].strip()
        if len(val) >= 2 and val[0] == val[-1] and val[0] in ('"', "'"):
            val = val[1:-1]
        low = val.lower()
        if low in ("", "null", "none", "~"):
            coerced = None
        elif low == "true":
            coerced = True
        elif low == "false":
            coerced = False
        elif re.fullmatch(r"\d+", val):
            coerced = int(val)
        else:
            coerced = val
        meta[key] = coerced

    body = "\n".join(lines[end_idx + 1:]).lstrip("\n")
    return meta, body


def infer_word_limit(brief_text: str, meta: dict) -> int | None:
    """Return word_limit from frontmatter or a conservative fallback from brief text."""
    if isinstance(meta.get("word_limit"), int) and meta["word_limit"] > 0:
        return meta["word_limit"]
    for pat in (
        r"(?i)\bword\s+(?:limit|cap)\s*[:\-]\s*(\d+)\b",
        r"(?i)\bno\s+more\s+than\s+(\d+)\s+words\b",
        r"(?i)\bunder\s+(\d+)\s+words\b",
        r"(?i)\bmax(?:imum)?\s+(\d+)\s+words\b",
    ):
        m = re.search(pat, brief_text or "")
        if m:
            return int(m.group(1))
    return None


SLOP_WORDS = (
    "thrilled", "seamless", "seamlessly", "delve", "delves", "delving",
    "unlock", "unlocks", "unlocking", "empower", "empowers", "empowering",
    "revolutionary", "excited", "game-changing", "disrupt", "disrupts",
    "disrupting", "crucial", "pivotal", "testament", "underscore",
    "underscores", "showcase", "showcases", "boast", "boasts", "renowned",
)

SLOP_PHRASES = (
    "commitment to", "deep dive", "at the end of the day", "moving forward",
    "the real question is", "at its core", "what really matters",
    "fundamentally", "doesn't work", "doesn’t work", "does not work",
)

FILLER_PHRASES = (
    "essentially", "note that", "therefore", "in order to",
    "due to the fact that", "it is important to note that",
)


def load_project_lint_config(project: str | None) -> dict | None:
    """Load optional declarative lint config from `projects/<project>/lint.json`."""
    if not project:
        return None
    proj = project.strip().lower()
    if proj in ("", "none", "null"):
        return None
    cfg_path = REPO / "projects" / proj / "lint.json"
    if not cfg_path.is_file():
        return None
    try:
        data = json.loads(cfg_path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else None
    except (OSError, ValueError):
        return None


def _strip_code_and_links(text: str) -> str:
    out = re.sub(r"```[\s\S]*?```", " ", text)
    out = re.sub(r"`[^`\n]+`", " ", out)
    out = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", out)
    return out


def _strip_quoted_spans(text: str) -> str:
    out = re.sub(r"“[^”\n]*”", " ", text)
    out = re.sub(r'"[^"\n]*"', " ", out)
    return out


def _strip_markdown_tables_and_hrs(text: str) -> str:
    lines = []
    for line in text.splitlines():
        s = line.strip()
        if re.fullmatch(r"[-*_ ]{3,}", s):
            continue
        if s.startswith("|") and re.search(r"\|[-: ]+\|", s):
            continue
        lines.append(line)
    return "\n".join(lines)


def _format_pattern_message(template: str, hits: list[str]) -> str:
    unique = ", ".join(sorted(set(hits)))
    return template.replace("{matches}", unique).replace("{count}", str(len(hits)))


def _run_pattern_rules(rules: list, unquoted: str, bucket: list[str]):
    for rule in rules or []:
        if not isinstance(rule, dict):
            continue
        pat = rule.get("pattern")
        msg = rule.get("message")
        if not pat or not msg:
            continue
        flags = re.IGNORECASE if rule.get("ignore_case") else 0
        try:
            hits = [m.group(0) for m in re.finditer(pat, unquoted, flags)]
        except re.error:
            continue
        if hits:
            bucket.append(_format_pattern_message(str(msg), hits))


def lint_draft(
    draft_text: str,
    *,
    project: str | None = None,
    word_limit: int | None = None,
    content_type: str | None = None,
) -> dict:
    """Run deterministic mechanical checks on a draft and return a structured report."""
    text = draft_text or ""
    words = len(text.split())
    errors: list[str] = []
    warnings: list[str] = []
    notes: list[str] = []

    proj = (project or "").strip().lower()
    if proj in ("", "none", "null"):
        proj = ""
    proj_cfg = load_project_lint_config(proj) or {}
    proj_label = str(proj_cfg.get("label") or (proj.upper() if proj else "")).strip()

    if word_limit is not None:
        if words > word_limit:
            errors.append(f"word count {words} exceeds limit of {word_limit} (+{words - word_limit})")
        else:
            notes.append(f"word count: {words} / {word_limit} (within cap)")
    else:
        notes.append(f"word count: {words} (no cap specified)")

    prose = _strip_markdown_tables_and_hrs(_strip_code_and_links(text))
    unquoted = _strip_quoted_spans(prose)

    if not proj_cfg.get("allow_em_dash"):
        em_unquoted = unquoted.count("—")
        em_total = prose.count("—")
        if em_unquoted:
            errors.append(f"{em_unquoted} em dash(es) (—) in prose (house style bans em dashes)")
        elif em_total:
            notes.append(f"{em_total} em dash(es) found inside quotation marks only (verify source punctuation)")

        dh_unquoted = len(re.findall(r"(?<!-)--(?!-)", unquoted))
        if dh_unquoted:
            errors.append(f"{dh_unquoted} double hyphen(s) (--) in prose")

    if not proj_cfg.get("allow_straight_quotes"):
        straight_dq = prose.count('"')
        straight_sq = prose.count("'")
        if straight_dq or straight_sq:
            parts = []
            if straight_dq:
                parts.append(f'{straight_dq} straight double quote(s) (")')
            if straight_sq:
                parts.append(f"{straight_sq} straight apostrophe(s) (')")
            warnings.append("curly quotes preferred: found " + ", ".join(parts))

    ignore_slop = {str(w).strip().lower() for w in (proj_cfg.get("ignore_slop_words") or [])}
    extra_slop = [str(w).strip() for w in (proj_cfg.get("extra_slop_words") or []) if str(w).strip()]
    active_slop_words = [w for w in list(SLOP_WORDS) + extra_slop if w.lower() not in ignore_slop]
    active_slop_phrases = [ph for ph in SLOP_PHRASES if ph.lower() not in ignore_slop]

    found_slop = []
    for w in active_slop_words:
        if re.search(rf"\b{re.escape(w)}\b", unquoted, re.IGNORECASE):
            found_slop.append(w)
    for ph in active_slop_phrases:
        if re.search(rf"\b{re.escape(ph)}\b", unquoted, re.IGNORECASE):
            found_slop.append(ph)
    if found_slop:
        errors.append("banned slop term(s): " + ", ".join(sorted(set(found_slop))))

    found_filler = []
    for ph in FILLER_PHRASES:
        if re.search(rf"\b{re.escape(ph)}\b", unquoted, re.IGNORECASE):
            found_filler.append(ph)
    if found_filler:
        warnings.append("filler word(s) to cut if unnecessary: " + ", ".join(sorted(set(found_filler))))

    if proj_cfg:
        retired = []
        for entry in proj_cfg.get("retired_names") or []:
            if isinstance(entry, str):
                pat, label, icase = rf"\b{re.escape(entry)}\b", entry, False
            elif isinstance(entry, dict) and entry.get("pattern"):
                pat = str(entry["pattern"])
                label = str(entry.get("label") or pat)
                icase = bool(entry.get("ignore_case"))
            else:
                continue
            try:
                if re.search(pat, unquoted, re.IGNORECASE if icase else 0):
                    retired.append(label)
            except re.error:
                continue
        if retired:
            errors.append(f"retired {proj_label} name(s): " + ", ".join(retired))

        banned_hits = []
        for ph in proj_cfg.get("banned_phrases") or []:
            ph_s = str(ph).strip()
            if ph_s and re.search(rf"\b{re.escape(ph_s)}\b", unquoted, re.IGNORECASE):
                banned_hits.append(ph_s)
        if banned_hits:
            errors.append(f"banned {proj_label} phrase(s): " + ", ".join(sorted(set(banned_hits))))

        _run_pattern_rules(proj_cfg.get("error_patterns") or [], unquoted, errors)
        _run_pattern_rules(proj_cfg.get("warn_patterns") or [], unquoted, warnings)
        _run_pattern_rules(proj_cfg.get("note_patterns") or [], unquoted, notes)

    return {
        "pass": len(errors) == 0,
        "word_count": words,
        "word_limit": word_limit,
        "project": proj or None,
        "content_type": content_type,
        "errors": errors,
        "warnings": warnings,
        "notes": notes,
    }


def format_lint_report(result: dict) -> str:
    """Compact human/LLM-readable summary for Ada's prompt or CLI output."""
    status = "PASS" if result.get("pass") else "FAIL"
    lines = [f"Pre-flight mechanical lint: **{status}**"]
    for n in result.get("notes") or []:
        lines.append(f"- info: {n}")
    for e in result.get("errors") or []:
        lines.append(f"- ERROR: {e}")
    for w in result.get("warnings") or []:
        lines.append(f"- warn: {w}")
    return "\n".join(lines)


def main(argv=None):
    ap = argparse.ArgumentParser(description="Deterministic pre-flight draft linter.")
    ap.add_argument("draft", help="path to draft markdown file")
    ap.add_argument("--brief", default=None, help="optional path to brief.md for metadata")
    ap.add_argument("--project", default=None, help="project name override (e.g. example-protocol, none)")
    ap.add_argument("--word-limit", type=int, default=None, help="word cap override")
    ap.add_argument("--json", action="store_true", help="output JSON instead of text")
    args = ap.parse_args(argv)

    draft_path = Path(args.draft)
    if not draft_path.is_file():
        print(json.dumps({"ok": False, "error": f"draft not found: {args.draft}"}), file=sys.stderr)
        return 1

    meta = {}
    brief_text = ""
    if args.brief:
        bp = Path(args.brief)
        if not bp.is_file():
            print(json.dumps({"ok": False, "error": f"brief not found: {args.brief}"}), file=sys.stderr)
            return 1
        brief_text = bp.read_text(encoding="utf-8")
        meta, _ = parse_brief_meta(brief_text)

    project = args.project if args.project is not None else meta.get("project")
    if isinstance(project, str) and project.strip().lower() in ("", "none", "null"):
        project = None
    word_limit = args.word_limit if args.word_limit is not None else infer_word_limit(brief_text, meta)

    res = lint_draft(
        draft_path.read_text(encoding="utf-8"),
        project=project,
        word_limit=word_limit,
        content_type=meta.get("type"),
    )
    if args.json:
        print(json.dumps(res, indent=2, ensure_ascii=False))
    else:
        print(format_lint_report(res))
    return 0 if res["pass"] else 2


if __name__ == "__main__":
    sys.exit(main())
