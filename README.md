<div align="center">
  <img alt="Content Factory" src="docs/assets/header.svg" width="398" height="76">

  <p>
    <a href="https://github.com/hsutaiyu/content-factory/actions/workflows/ci.yml"><img src="https://github.com/hsutaiyu/content-factory/actions/workflows/ci.yml/badge.svg" alt="CI"></a>
    <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-blue.svg" alt="License: MIT"></a>
  </p>

  <p>
    <a href="#quick-start">Quick Start</a> ·
    <a href="AGENTS.md">Agent Brief</a> ·
    <a href="docs/harnesses.md">Harnesses</a> ·
    <a href="docs/voice-calibration.md">Voice Calibration</a> ·
    <a href="docs/architecture.md">Architecture</a>
  </p>
</div>

---

Content Factory coordinates specialized AI agents for research, drafting, and editing across essays, docs, explainers, and microcopy. Agents exchange files on disk while you review diffs and sign off from **The Copy Desk**.

![The Copy Desk proofreading console showing word-level diffs, Ada’s review sheet, and the live wire](docs/assets/copy-desk-gruvbox.png)

## Under the hood

- **Zero-dependency Python 3.9+ runtime:** Runs entirely on the standard library; no third-party packages or databases required.
- **File-based agent contract:** `scripts/execute_specialist.py` assembles scoped prompts from YAML frontmatter and turns inputs over 12 KB into file pointers so any agent harness can execute each step.
- **Deterministic pre-flight lint:** `scripts/factory_lint.py` checks word caps, banned phrases, and project rules mechanically before the editor agent starts.
- **Append-only wire and local UI:** Every handoff lands in `events.jsonl` and streams to **The Copy Desk** (`dashboard/index.html` on `127.0.0.1:8765`).

## Features

| Feature | Why it helps |
| --- | --- |
| **Five-role peer desk** | Splits work across **Author** (you), **Nora** (`coordinator`), **Vera** (`researcher`), **Lyra** (`writer`), and **Ada** (`editor`) so research, drafting, and critique never compete in one context window. |
| **The Copy Desk** | Gives you a keyboard-first proofreading console with formatted word diffs, highlight-to-quote margin notes, four themes, and one-click `stet` (accept) or `dele` (send back) sign-off. |
| **Mechanical anti-slop guardrails** | Catches word caps, marketing clichés, em dashes, curly quotes, and project-specific banned terms automatically so the editor LLM focuses on facts, logic, and craft. |
| **Two-tier taste loop** | Feeds your Copy Desk margin notes into future drafts within that project scope, and promotes lasting rules into `decisions/editorial-decisions.md`. |
| **Learns from your editorial calls** | Compounds your judgment over time so you stop repeating the same style, framing, or terminology corrections across future briefs, drafts, and reviews. |
| **Scoped project isolation** | Keeps glossaries, principles, lint rules, and settled rulings isolated per publication so rules from one project never bleed into another. |
| **Bounded revision routing** | Classifies review issues between researcher and writer and caps automatic revisions at one round before returning control to you. |
| **Harness-agnostic workflow** | Works inside Claude Code, Codex, Antigravity, Hermes, Cursor, or any agent harness without vendor lock-in. |

## Quick start

You never need to run commands yourself. You work in two places: chatting with your coding agent and reviewing proofs on **The Copy Desk**.

Paste this into **Claude Code**, **Codex**, **Antigravity**, **Hermes**, **Cursor**, or your preferred agent harness:

```text
Clone https://github.com/hsutaiyu/content-factory and follow AGENTS.md to set up Content Factory for me.
```

Your agent reads [AGENTS.md](AGENTS.md) and handles the full sequence with you in conversation:

1. Verifies Python 3.9+, starts **The Copy Desk** (`http://127.0.0.1:8765`) with two seeded demo tasks so you can try diffs, margin notes, and `stet` / `dele` immediately.
2. Connects itself as your orchestrator inside your harness so future sessions know how to run the desk and dispatch isolated specialist runs.
3. Walks you through naming your desk, adding writing samples, running the voice interview, and optionally setting up your first isolated project pack.

### Two surfaces, zero CLI

| What you want to do | Where you do it |
| --- | --- |
| Set up, rename the desk, calibrate voice, or add a project pack | Chat with your agent |
| Start a new essay, doc, explainer, microcopy, or research brief | Chat with your agent |
| Read proofs, compare word diffs, quote passages into margin notes, and mark `stet` / `dele` | **The Copy Desk** (`http://127.0.0.1:8765`) |
| Run revisions after a `dele` or export an accepted file to another repo | Chat with your agent |

<details>
<summary>Preview The Copy Desk locally without an agent</summary>

```bash
git clone https://github.com/hsutaiyu/content-factory.git
cd content-factory
python3 scripts/factory_server.py
```

Open `http://127.0.0.1:8765` to inspect the two seeded example tasks (`t001-local-first-sync` and `t002-state-expiry-explainer`).

</details>

## Why I built it this way

Single-prompt drafting breaks down on technical writing for three reasons: research, drafting, and criticism compete inside one context window; large source files crowd out instructions; and style corrections vanish the moment a chat closes. Moving the desk onto explicit files, deterministic linting, and an append-only event log makes every decision inspectable and persistent across sessions.

I use a personal version of Content Factory daily, customized and tweaked for my own writing voice, research workflows, and active projects. This repository is the clean, decoupled open-source release extracted from that setup so your agent can configure your own voice, project rules, and harness without starting from scratch.

## Customizing Content Factory

The repository ships with a starter analytical voice in `constitution/writing-voice.md` so everything runs out of the box. Everything below happens in conversation with your agent; no manual config edits or CLI commands are needed:

- **Rename the desk and actors:** Tell your agent your byline name, preferred coordinator or specialist names, and Copy Desk port; it updates `factory.json` and scaffolds `constitution/author-profile.md`.
- **Calibrate your writing voice:** Point your agent at 3 to 10 writing samples (files, links, or pasted text) and answer its batched interview questions from [constitution/voice-interview.md](constitution/voice-interview.md). Your agent synthesizes `constitution/writing-voice.md` and can run an optional blind taste test to sharpen framing and rhythm. See [docs/voice-calibration.md](docs/voice-calibration.md).
- **Add isolated project packs:** Tell your agent you want a separate pack for a publication, product, or codebase. It creates `projects/<slug>/{principles.md, glossary.md, lint.json}` and scopes future briefs, lint checks, and editorial rulings to that project automatically.

![The Copy Desk in Warm Paper archival light theme](docs/assets/copy-desk-paper.png)

## Copy Desk shortcuts

Four editorial themes (**Gruvbox Dark**, **Nordic Dusk**, **Riso Light**, **Warm Paper**) with keyboard-first navigation:

| Key | Action |
| --- | --- |
| `j` / `k` | Move down or up the task queue |
| `d` | Toggle formatted word-level diff against the previous draft |
| `n` | Open or close the side margin note pad |
| `w` | Toggle the Wire drawer |
| `f` | Toggle distraction-free focus mode |
| `/` | Focus the Wire composer |
| `?` | Open the glyph legend and shortcut dialog |

## Guides and reference

| Guide | What’s inside |
| --- | --- |
| [AGENTS.md](AGENTS.md) | Full 7-stage setup sequence and day-to-day operating brief read by your agent |
| [docs/harnesses.md](docs/harnesses.md) | Orchestrator and specialist wiring across Claude Code, Codex, Antigravity, Hermes, and Cursor |
| [docs/voice-calibration.md](docs/voice-calibration.md) | How your agent runs sample intake, the voice interview, and the optional blind taste test |
| [docs/architecture.md](docs/architecture.md) | System diagram, design trade-offs, and task state machine |

<details>
<summary>Repository layout</summary>

```text
content-factory/
├── AGENTS.md                         # End-to-end setup and operating brief for your agent
├── factory.json                      # Desk name, HTTP port, actor display names, profile path
├── constitution/
│   ├── writing-voice.md              # Starter analytical voice constitution (replaced during setup)
│   ├── author-profile.example.md     # Background template copied during setup
│   └── voice-interview.md            # 25-question voice and taste interview run by your agent
├── corpus/                           # Your writing samples for voice calibration (gitignored)
├── decisions/
│   └── editorial-decisions.md        # Scoped settled rulings table (`universal` & `project:<slug>`)
├── projects/
│   └── example-protocol/             # Fictional Meridian pack (principles, glossary, lint.json)
├── workflows/                        # Role specs: orchestration, research, writing, editorial-review
├── scripts/
│   ├── factory_config.py             # Shared stdlib factory.json loader and actor normalizer
│   ├── execute_specialist.py         # Adapter: init, init-project, prepare, record, route, lint, learn, export
│   ├── factory_lint.py               # Deterministic universal + declarative project linter
│   ├── factory_events.py             # Flock-safe append-only JSONL event log
│   └── factory_server.py             # Zero-dependency Copy Desk HTTP server (127.0.0.1:8765)
├── dashboard/                        # Single-file Copy Desk UI (4 themes, word diff, margin notes)
├── tasks/                            # Seeded demo tasks + demo-wire.jsonl
├── tests/                            # Zero-dependency Python unittest suite
├── docs/                             # Harness wiring, voice calibration, architecture
└── .agents/skills/content-factory/   # Operator skill installed into your agent harness
```

</details>

## License

[MIT](LICENSE)
