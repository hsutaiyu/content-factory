# Content Factory Architecture

Content Factory is built around one constraint: **files are the memory of the desk, and every state transition must be inspectable without a database or proprietary agent framework.**

## System overview

```text
                ┌──────────────────────────┐
                │       factory.json       │  desk name, port, actor names
                └────────────┬─────────────┘
                             │
┌────────────────────┐       ▼        ┌─────────────────────────────────┐
│ constitution/      │  execute_      │ tasks/<id>/                     │
│ projects/<slug>/   ├► specialist.py ├► runs/<role>.prompt.md          │
│ decisions/         │  (prepare /    │  research-memo*.md              │
└────────────────────┘   record /     │  draft-v*.md                    │
                         route /      │  editorial-review*.json         │
                         learn /      │  decision*.md                   │
                         export)      └───────────────┬─────────────────┘
                                                      │
         ┌────────────────────────────────────────────┤
         ▼                                            ▼
┌─────────────────────┐                    ┌────────────────────────┐
│ events.jsonl        │◄──────────────────►│ scripts/factory_server │
│ (append-only JSONL, │                    │ 127.0.0.1:8765         │
│  flock-synchronized)│                    │ dashboard/index.html   │
└─────────────────────┘                    └────────────────────────┘
```

## Design choices and trade-offs

### 1. Filesystem artifacts over shared chat history
While keeping all specialists inside one long chat session feels simpler initially, context degrades rapidly as research dumps, first drafts, and review critiques pile up. Content Factory isolates each specialist run into a fresh prompt assembled from exact files on disk. Large inputs (>12,000 characters) switch automatically from verbatim inlining to a file path plus Markdown heading outline, keeping prompt sizes predictable.

### 2. Deterministic linting before LLM review
LLM editors are unreliable counters: they miss exact word limits, overlook retired codenames, and let filler phrases slip past when focusing on higher-level structure. `scripts/factory_lint.py` runs deterministically in milliseconds on every draft and injects exact counts into Ada’s prompt (`PRE-FLIGHT LINT`), freeing Ada to challenge factual accuracy, framing, and voice.

### 3. Declarative per-project packs (`projects/<slug>/lint.json`)
Zero project-specific strings live in Python code. When you ask your agent to isolate a new publication or product, it scaffolds `projects/<slug>/{principles.md, glossary.md, lint.json}` via `execute_specialist.py init-project <slug>`. Because `brief.md` frontmatter declares `project: <slug>` (or `project: none`), rules, glossary checks, `editorial-decisions.md` rows, and recent Copy Desk taste marks remain strictly scoped per project.

### 4. One automatic revision round, then human sign-off
Unbounded agent revision loops burn tokens and often polish prose into blandness. When Ada returns `revise`, the coordinator runs `execute_specialist.py route` to classify each issue by `needs_research` (sending factual or citation gaps to Vera first, then all findings to Lyra, then a scoped re-review to Ada) and **stops**. After round 2, the task lands in *Needs you* on The Copy Desk so you decide whether to ship (`stet`) or direct a targeted pass (`dele`).

### 5. Append-only JSONL wire (`events.jsonl`)
Every actor (coordinator, specialist adapter, and Copy Desk UI) appends single-line JSON events using `O_APPEND` with POSIX `fcntl.flock` locking. The server derives live task state (`needs_you`, `in_progress`, `sent_back`, `done`, `archived`), active turn ownership, and first-pass acceptance metrics directly from disk artifacts plus `events.jsonl`.

## Task state machine

- **`in_progress`:** An actor has an open `started` status event (under 2 hours old), or artifacts sit mid-pipeline (`intake → research → draft → review`).
- **`needs_you`:** Ada returned `accept` or `reject`, round 2 review finished, or the coordinator explicitly handed a draft or standalone research memo `--to author`.
- **`sent_back`:** You clicked **Send back · dele** with margin notes; turn returns to your coordinator agent to route and execute the targeted revision.
- **`done`:** You clicked **Accept · stet**. If `brief.md` includes an absolute `target:` path, your coordinator agent runs `execute_specialist.py export --task-id <id>` to copy the approved artifact there.
- **`archived`:** Soft-shelved via `.archived` marker file inside `tasks/<id>/`; folder remains untouched on disk and excluded from automatic taste-signal injection.
