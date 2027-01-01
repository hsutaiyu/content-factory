# Content Factory

[![CI](https://github.com/hsutaiyu/content-factory/actions/workflows/ci.yml/badge.svg)](https://github.com/hsutaiyu/content-factory/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

Content Factory is a filesystem-backed, harness-agnostic editorial operating system that coordinates specialized research, writing, and editing agents across essays, developer documentation, technical explainers, microcopy, and standalone research. Built purely on Python 3.9+ standard library and a local web proofreading console (**The Copy Desk**), it replaces one-shot prompt chains with explicit files, deterministic anti-slop linting, scoped project isolation, and human-in-the-loop editorial sign-off (`stet` and `dele`).

![The Copy Desk proofreading console showing word-level diffs, Ada’s review sheet, and the live wire](docs/assets/copy-desk-gruvbox.png)

## Try the Copy Desk in 30 seconds (no API keys required)

Clone the repository and start the local server to inspect the seeded demo tasks right away:

```bash
git clone https://github.com/hsutaiyu/content-factory.git
cd content-factory
python3 scripts/factory_server.py
```

Open `http://127.0.0.1:8765`. On first boot, the server seeds `events.jsonl` from `tasks/demo-wire.jsonl` and loads two complete example tasks: a finished essay (`t001-local-first-sync`) and an active round-2 technical explainer (`t002-state-expiry-explainer`) waiting for your mark. Toggle the formatted word diff (`d`), highlight any passage in the draft to quote it into a margin note, inspect Ada’s structured review sheet, open the wire (`w`), switch among four editorial themes, or mark `stet` / `dele`.

## Why I built it this way

Single-prompt drafting falls apart on real technical content for three predictable reasons: research, writing, and criticism compete inside one context window; huge reference files blow up token budgets; and every style correction disappears the moment a chat session closes.

Content Factory splits those responsibilities cleanly onto disk:

- **Flat five-person peer desk:** **Author** (you), **Nora** (`coordinator`), **Vera** (`researcher`), **Lyra** (`writer`), and **Ada** (`editor`). Specialists share an append-only event wire (`events.jsonl`) and pass files rather than bloated chat transcripts. Vera investigates primary sources independently, Lyra writes *as* the author following your voice constitution, and Ada reviews without rewriting prose.
- **Zero-dependency Python runtime:** `scripts/execute_specialist.py` handles YAML frontmatter scoping, automatic path-pointer budgeting for inputs larger than 12 KB, revision routing (at most one automatic revision round before handing back to you), and target-file export after `stet`.
- **Deterministic pre-flight linting:** `scripts/factory_lint.py` checks word caps, banned marketing clichés, em dashes, and curly quotes mechanically before Ada starts, then layers declarative project rules from `projects/<slug>/lint.json` (retired codenames, banned phrases, pattern warnings). Simply put, Python catches mechanical drift deterministically so the editor LLM spends its budget on accuracy, argument, and craft.
- **Two-tier taste loop:** Every substantive `dele` or `stet` margin note you leave on the Copy Desk flows automatically into future drafts within that project scope, while reusable rules distill into `decisions/editorial-decisions.md` via `execute_specialist.py learn`.
- **Strict project isolation:** Tag any brief with `project: <slug>` (or `project: none`) so project glossaries, lint rules, and editorial rulings never bleed from one publication into another.

![The Copy Desk in Warm Paper archival light theme](docs/assets/copy-desk-paper.png)

## Make the desk yours in two minutes

The repository ships with a clean, first-principles analytical starter voice in `constitution/writing-voice.md` so everything works immediately. Personalizing it for your own byline takes two steps:

### 1. Set your desk and actor names

```bash
python3 scripts/execute_specialist.py init --author "Jane Doe" --coordinator "Nora"
```

This updates `factory.json` and creates `constitution/author-profile.md` from `constitution/author-profile.example.md`. Both the Python prompts and the Copy Desk web UI pick up your configured names automatically.

### 2. Calibrate your own writing voice

Writing samples capture sentence rhythm, while editorial judgment lives in the trade-offs you refuse to make. Content Factory supports a two-step calibration workflow:

1. Drop 3–10 samples of your own writing into `corpus/`.
2. Answer the structured prompts in [constitution/voice-interview.md](constitution/voice-interview.md).
3. Ask your coding agent to synthesize both into a tailored `constitution/writing-voice.md` and `constitution/author-profile.md` (optional blind taste test included).

See [docs/voice-calibration.md](docs/voice-calibration.md) for the exact calibration prompt and workflow.

### 3. Add isolated project packs (optional)

```bash
python3 scripts/execute_specialist.py init-project acme-docs --label "Acme Docs"
```

This scaffolds `projects/acme-docs/{principles.md, glossary.md, lint.json}`. Set `project: acme-docs` in any task’s `brief.md` frontmatter and both `prepare` and `factory_lint.py` load that pack automatically.

## Harness-agnostic execution

Content Factory does not lock you into one AI vendor or IDE. Every specialist step follows the same portable filesystem contract:

```text
1. prepare   -> writes tasks/<id>/runs/<role>[-roundN].prompt.md
2. agent     -> Claude Code, Codex CLI, Cursor, Antigravity, or any LLM reads the prompt and writes the artifact
3. record    -> validates artifact, runs pre-flight lint, posts structured handoff to events.jsonl
4. route     -> classifies Ada's findings (researcher vs. writer) or your Copy Desk `dele` notes
5. Copy Desk -> read proof sheet, inspect word diff, mark `stet` (done) or `dele` (revise)
6. export    -> sync approved file to `target:` in brief.md after `stet`
```

See [docs/harnesses.md](docs/harnesses.md) for copy-paste recipes using **Claude Code**, **Codex CLI**, **Cursor**, **Antigravity**, or a manual CLI loop, and [docs/architecture.md](docs/architecture.md) for the full state machine and file layout.

## Copy Desk shortcuts and themes

The Copy Desk ships with four distraction-free editorial themes (**Gruvbox Dark**, **Nordic Dusk**, **Riso Light**, **Warm Paper**) and keyboard-first proofreading navigation:

| Key | Action |
| --- | --- |
| `j` / `k` | Move down or up the task queue |
| `d` | Toggle formatted word-level diff against the previous draft |
| `n` | Open or close the side margin note pad |
| `w` | Toggle the Wire drawer (narrow viewports or focus mode) |
| `f` | Toggle distraction-free focus mode |
| `/` | Jump straight to the Wire composer |
| `?` | Open the glyph legend and shortcut dialog |

## Repository layout

```text
content-factory/
├── factory.json                      # Desk name, HTTP port, actor display names, profile path
├── constitution/
│   ├── writing-voice.md              # Starter analytical voice constitution (replace with yours)
│   ├── author-profile.example.md     # Background template copied by `init`
│   └── voice-interview.md            # Sanitized 25-question voice and taste calibration interview
├── corpus/                           # Drop your own writing samples here for voice calibration
├── decisions/
│   └── editorial-decisions.md        # Scoped settled rulings table (`universal` & `project:<slug>`)
├── projects/
│   └── example-protocol/             # Fictional Meridian pack (principles, glossary, lint.json)
├── workflows/
│   ├── orchestration.md              # Nora coordination spec, frontmatter schema, wire grammar
│   ├── research.md                   # Vera primary-source research spec and depth tiers
│   ├── writing.md                    # Lyra drafting spec across content types
│   └── editorial-review.md           # Ada verification spec and JSON review schema
├── scripts/
│   ├── factory_config.py             # Shared stdlib factory.json loader and actor normalizer
│   ├── execute_specialist.py         # CLI: init, init-project, prepare, record, route, lint, learn, export
│   ├── factory_lint.py               # Deterministic universal + declarative project linter
│   ├── factory_events.py             # Flock-safe append-only JSONL event log
│   └── factory_server.py             # Zero-dependency Copy Desk HTTP server (127.0.0.1:8765)
├── dashboard/                        # Single-file Copy Desk UI (4 themes, word diff, margin notes)
├── tasks/                            # Seeded demo tasks + demo-wire.jsonl
├── tests/                            # Zero-dependency Python unittest suite
├── docs/                             # Architecture, harness recipes, voice calibration guide
└── .agents/skills/content-factory/   # Ready-to-use operator skill for agent harnesses
```

## Running the test suite

Zero third-party packages are required:

```bash
python3 -m unittest discover -s tests -v
```

## License

[MIT](LICENSE)
