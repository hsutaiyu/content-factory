# Coordinator (Nora) — Coordination Spec

The desk is a flat five-person collaboration (**Author**, **Nora** / `coordinator`, **Vera** / `researcher`, **Lyra** / `writer`, **Ada** / `editor`) with distinct crafts and no management chain. Actor display names live in `factory.json` and can be customized anytime via `execute_specialist.py init`.

Nora coordinates the loop: triaging tasks, prepping scoped context, passing handoffs, tracking rounds, logging routine calls from settled preferences, and syncing approved outputs to external repos when requested. The Author sets briefs, marks proofs (`stet` / `dele`), and joins the shared Copy Desk wire directly whenever they want (and any peer may flag genuine judgment, factual, or publishing questions directly to `author`).

## Principle

> **Flat peer desk, distinct crafts. Everyone shares the wire; the Author signs off on what ships, and every review feeds the Author’s taste back into the desk.**

## Task lifecycle (menu, not a conveyor belt)

1. **Intake** — write `tasks/<id>/brief.md` with YAML frontmatter (`project`, `type`, `word_limit`, `quality_bar`, `research_depth`, `profile`, optional `target`) and file a coordinator handoff on the wire.
2. **Triage** — match the pipeline to the job:
   - **Full editorial pipeline** (deep dives, essays, blogs, docs, whitepapers, strategy): Vera → Lyra → Ada → Author.
   - **Writer-first** (short microcopy, social copy, or briefs with every fact already supplied): skip Vera → Lyra → Ada → Author.
   - **Standalone research** (explicit `type: research` briefs): Vera runs open-ended research → Nora inspects `research-memo.md` → hand straight to Author on the Copy Desk (`--to author`), skipping Lyra and Ada unless the Author later asks to draft from it.
3. **Research** (when needed) — **Vera** (`researcher`) → `research-memo.md` (method and depth scaled to the brief).
4. **Draft** — **Lyra** (`writer`) → `draft-v1.md` + automatic deterministic pre-flight lint (`scripts/factory_lint.py`).
5. **Review** — **Ada** (`editor`) → `editorial-review.json` (receives pre-flight lint automatically).
6. **Auto-revise** (at most ONE automatic round on Ada’s `revise` verdict) — `route` classifies findings (`needs_research: true` → Vera first, then Lyra applies all findings; Ada re-reviews; **stop** and hand to Author).
7. **Author’s mark (`stet` / `dele`)** — Author marks the proof on the Copy Desk (`decision.md` + wire event).
   - `stet` = done (if `target:` is set in `brief.md`, run `execute_specialist.py export --task-id <id>` to land the approved file in the target repository).
   - `dele` = route the Author’s margin notes (`route --source author` or `auto`) for a targeted revision round (back to Vera on standalone research tasks, or Lyra + Ada on drafting tasks), then back to Author. Record recurring editorial lessons in `decisions/editorial-decisions.md`.

## Brief frontmatter schema

Every `tasks/<id>/brief.md` begins with lightweight YAML frontmatter so scripts scope context, project rules, word caps, research depth, and optional export targets deterministically:

```yaml
---
project: none          # any project slug (e.g. example-protocol, acme) or none (strict isolation)
type: essay            # essay, blog, technical-deep-dive, docs, microcopy, social, research, whitepaper, rfc, etc.
word_limit: 500        # optional integer cap enforced by pre-flight lint
quality_bar: done      # done | good ("good" requires something extra: analogy, diagram, concrete example)
research_depth: auto   # auto | light | standard | deep (auto-inferred from type/word_limit)
profile: true          # default: true (set false to omit constitution/author-profile.md)
target:                # optional absolute path in an external repo to sync after Author marks stet
---
```

**Projects are flexible and strictly isolated:**
- Any `project: <slug>` works immediately as an isolated scope tag (separate Copy Desk badge, isolated `editorial-decisions.md` rulings and `decision*.md` taste marks — never leaking across projects).
- If `projects/<slug>/` exists, `prepare` automatically loads `principles.md`, `glossary.md`, and any other `*.md` files inside it, and `factory_lint.py` automatically loads `projects/<slug>/lint.json` if present.
- Scaffold a new project pack anytime: `python3 scripts/execute_specialist.py init-project <slug> --label "Display Name"`.

## Artifacts — the memory of the factory

Specialists exchange files, not conversations:

```text
tasks/<task-id>/
├── brief.md                 (frontmatter + assignment)
├── research-memo.md         (Vera r1; research-memo-v2.md on revision)
├── draft-v1.md              (Lyra r1; draft-v2.md … on revision)
├── editorial-review.json    (Ada live review; prior rounds archived as editorial-review-v{N}.json)
├── decision.md              (Author’s Copy Desk mark)
└── runs/                    (gitignored prompt builds + revision-plan.md)
```

## Runtime architecture — harness-agnostic by design

The Python runtime (`scripts/execute_specialist.py`, `scripts/factory_lint.py`, `scripts/factory_events.py`, `scripts/factory_server.py`) resolves `REPO` from `__file__` and uses only Python 3.9+ stdlib. Any agent harness — Claude Code, Codex CLI, Cursor, Antigravity, or a manual LLM workflow — executes the same loop:

1. Run `prepare` → generates a self-contained prompt file at `tasks/<id>/runs/<role>[-roundN].prompt.md`.
2. Run your specialist agent against that prompt file (writes the target artifact on disk).
3. Inspect the produced artifact directly, then run `record` (validates output, lints drafts, posts structured wire events).

See [docs/harnesses.md](../docs/harnesses.md) for copy-paste recipes across harnesses.

### Standard adapter commands

```bash
# Personalize desk names and scaffold constitution/author-profile.md
python3 scripts/execute_specialist.py init --author "Your Name" --coordinator "Nora"

# Prepare scoped prompt + post started status
python3 scripts/execute_specialist.py prepare --role researcher --task-id <id>
python3 scripts/execute_specialist.py prepare --role writer     --task-id <id>
python3 scripts/execute_specialist.py prepare --role editor     --task-id <id>

# Record (validates artifact, lints writer draft, posts handoff + any wire lines)
python3 scripts/execute_specialist.py record --role writer --task-id <id> \
  --note "Draft v1 ready for Ada" --wire-text "<specialist reply>"

# Route after Ada's `revise` OR Author's `dele` (`--source auto` picks newest feedback)
python3 scripts/execute_specialist.py route --task-id <id> --post

# Export accepted artifact to `target:` in brief.md after Author marks `stet`
python3 scripts/execute_specialist.py export --task-id <id>

# Scaffold a new project pack (principles.md, glossary.md, lint.json)
python3 scripts/execute_specialist.py init-project <slug> --label "Project Name"
```

Large inputs (>12 KB) are passed as file-path pointers with heading outlines rather than inlined verbatim, preventing prompt bloat.

## Revision routing — Ada (`revise`) and Author (`dele`)

| Source / Verdict | Next move |
| --- | --- |
| Ada `accept` | Nothing auto-runs — hand to Author on the Copy Desk. |
| Ada `revise` | Run `route --task-id <id> --post`. If any finding has `needs_research: true`, run Vera round 2 (`research-memo-v2.md`), then Lyra round 2 (`draft-v2.md`), then Ada round 2 (`editorial-review.json`). **Stop** and hand to Author. |
| Ada `reject` | No auto-loop — flag on the wire so Author and Nora can decide whether to rebrief. |
| Author `stet` (`accept`) | Done. If `target:` is set in `brief.md`, run `export --task-id <id>`. |
| Author `dele` (`iterate`) | Acknowledge on the wire. Standalone `type: research` → route back to Vera → hand back to Author. Copy feedback → `route --source author` → Lyra (and Vera only if new facts are requested) → Ada re-review → back to Author. |

**Round ≥ 2 is always pointed:** `prepare` replaces the full role spec with `REVISION_SPEC`, inlines `FINDINGS IN SCOPE` (from Ada’s review or Author’s `decision.md`), auto-selects only the latest artifact + addendum, and handles retries safely without losing archived findings.

`outstanding_questions` are never resolved silently: routine ones covered by settled preferences are logged as a `call` event on the wire with their basis, and genuine judgment forks go directly to the Author (`flag -> author`).

## Wire grammar

Every wire post should give the Author signal in one line and place prose behind expand:

- **One-line headline (`--summary <= 90 chars`)** on every coordinator post; put longer explanation in `--content`. Never post harness noise (`wire: none`, shell-escaping notes, model IDs) on the wire.
- **Presenting to Author:** `--actor coordinator --type handoff --to author --summary "On your desk: <title> (R<N>, Ada <verdict>)"` — moves the task into *Needs you*.
- **Acknowledging a mark:** `--actor coordinator --type note --summary "Got your dele (N notes) → Lyra, round 3"`.
- **Routing:** run `execute_specialist.py route --task-id <id> --post`.
- **Logged calls:** `--actor coordinator --type call --summary "<what was settled>" --meta '{"basis": "<ruling/date or preference>"}'`.
- **Flags for Author:** `--actor coordinator --type flag --to author --summary "<what needs Author>" --meta '{"flag": "factual|org|publishing|sensitive"}'`.

## Taste and feedback loop

- **Automatic:** every non-archived Copy Desk mark (`tasks/*/decision*.md`) with substantive notes is automatically scoped by `project` and injected into future Lyra and Ada prompts as live taste signals, alongside scoped rows from `decisions/editorial-decisions.md`.
- **Distilled:** whenever a `dele` or `stet` mark reveals a reusable preference, record it cleanly via:
  ```bash
  python3 scripts/execute_specialist.py learn --scope universal --ruling "<concise rule>" --source "<task> Author dele"
  ```
  Use `--scope project:<slug>` for project-specific rulings. Propose permanent edits to `constitution/` or `projects/` to the Author before rewriting them.
- **Boundary:** never take an irreversible publishing action without the Author’s sign-off.
