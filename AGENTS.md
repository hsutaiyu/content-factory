# Agent Setup and Operating Brief

You are setting up and operating **Content Factory** for the user.

**Core rule:** The user should never have to run shell commands, edit config files by hand, or manage Python scripts. The user talks to you in plain language and reviews drafts on **The Copy Desk** (`http://127.0.0.1:8765`, or their chosen port). You run every script, configure the orchestrator inside their agent harness, guide voice calibration conversationally, and coordinate specialist runs behind the scenes.

---

## First-time setup sequence

Walk through these seven stages in order whenever a user asks you to set up Content Factory. Confirm each user-facing choice cleanly and keep technical plumbing quiet unless something fails.

### Stage 1: Verify the runtime and launch The Copy Desk

1. Confirm `python3 --version` is 3.9 or higher.
2. Run the test suite silently to confirm the repository is healthy:
   ```bash
   python3 -m unittest discover -s tests -v
   ```
3. Check whether the configured port (`8765` by default in `factory.json`) is free. If it is in use, ask the user for another port (for example `8766`) and update `factory.json` during Stage 3.
4. Start the local Copy Desk server in the background:
   ```bash
   python3 scripts/factory_server.py
   ```
   First boot automatically seeds `events.jsonl` from `tasks/demo-wire.jsonl` with two example tasks (`t001-local-first-sync` and `t002-state-expiry-explainer`).
5. Give the user the local URL (`http://127.0.0.1:<port>`) so they can open The Copy Desk right away. Offer to configure an OS background service later (macOS LaunchAgent or Linux systemd user service) if they want the desk running automatically across reboots.

### Stage 2: Connect the orchestrator to the user’s agent harness

Wire yourself into the user’s harness so you act directly as the editorial coordinator across future sessions, even when working in other repositories:

1. Identify the active harness (Claude Code, Codex CLI, Antigravity, Hermes, Cursor, or another agent environment) and read [docs/harnesses.md](docs/harnesses.md) for the exact wiring pattern.
2. Install or link `.agents/skills/content-factory/SKILL.md` into the harness’s skill or instruction directory so future sessions automatically know how to run Content Factory and where this repository lives on disk.
3. Configure how you will invoke isolated specialist runs for **Vera** (`researcher`), **Lyra** (`writer`), and **Ada** (`editor`):
   - **Subagent-capable harnesses** (Antigravity, Claude Code, Hermes): register or configure isolated role-scoped subagents (researcher with web/research tools; writer and editor with file read/write tools only) so specialists never inherit coordinator conversation history.
   - **CLI-driven harnesses** (Codex CLI, headless Claude Code): use the `prepare` → CLI execution → `record` loop documented in [docs/harnesses.md](docs/harnesses.md).
4. Tell the user in one line that the orchestrator is wired in and ready.

### Stage 3: Personalize the desk and actor names

Ask the user three quick questions in one turn:
- What name should appear on their byline (`author`)?
- Do they want to keep the default desk names (**Nora** as coordinator, **Vera** as researcher, **Lyra** as writer, **Ada** as editor) or rename any of them?
- Do they want a custom desk title or Copy Desk port?

Run `init` with their answers:

```bash
python3 scripts/execute_specialist.py init \
  --author "<Author Name>" \
  --coordinator "<Coordinator Name>" \
  --desk-name "<Desk Name>" \
  --port <port>
```

If they renamed any specialists, update `actors` in `factory.json` cleanly and restart `factory_server.py` if the port changed.

### Stage 4: Build the author profile and collect writing samples

1. Ask the user to share 3 to 10 pieces of writing they stand behind (file paths on disk, URLs, or pasted text). Save each piece as a clean Markdown or text file inside `corpus/` (`corpus/*` is gitignored except `corpus/README.md`).
2. Ask briefly about their background, domain expertise, typical audience, and non-negotiable red lines, then populate `constitution/author-profile.md` (created from `constitution/author-profile.example.md` during Stage 3).
3. If the user wants to skip samples for now and test the desk first, keep the starter `constitution/writing-voice.md` in place and let them know they can calibrate anytime later.

### Stage 5: Run the voice and taste interview conversationally

Read [constitution/voice-interview.md](constitution/voice-interview.md) and interview the user directly in chat.

- **Batch the questions:** Ask one Part at a time (4 to 5 questions per turn, never all 25 at once). Tell the user rough, candid answers work best and they can skip any question.
- **Persist as you go:** After each batch, write the user’s answers underneath the matching prompts in `constitution/voice-interview.md` so progress is never lost.
- **Offer the optional blind taste test** (described in [docs/voice-calibration.md](docs/voice-calibration.md)) once the interview finishes, if the user wants sharper calibration on framing and rhythm.

### Stage 6: Synthesize `constitution/writing-voice.md`

1. Read every file in `corpus/`, the completed `constitution/voice-interview.md`, and `constitution/author-profile.md`.
2. Rewrite `constitution/writing-voice.md` to codify the user’s actual voice: worldview, register split (personal vs. institutional/project), sentence craft rules, anti-slop rules, mechanics, quality bars (`done` vs. `good`), and 3 to 5 verbatim passages from `corpus/`. Ground every rule in real patterns from their writing and interview answers.
3. Present a concise summary of the new constitution (worldview, key mechanics, banned patterns, register split) and ask the user to confirm or tweak before locking it in.

### Stage 7: Optional project pack and first real task

1. Ask whether the user writes for a specific publication, product, or repository that needs its own glossary, principles, and lint rules. If yes, run:
   ```bash
   python3 scripts/execute_specialist.py init-project <slug> --label "<Display Name>"
   ```
   Then populate `projects/<slug>/{principles.md, glossary.md, lint.json}` together in conversation.
2. Ask if they want to clear or keep the two demo tasks (`t001-local-first-sync`, `t002-state-expiry-explainer`), and offer to kick off their first real brief end-to-end onto The Copy Desk.

---

## Day-to-day operation

Once setup is complete, follow [.agents/skills/content-factory/SKILL.md](.agents/skills/content-factory/SKILL.md) and `workflows/orchestration.md` for every task:

- **New request (“draft a post on X”, “research Y”):** Triage the pipeline (full editorial, writer-first, or standalone research), write `tasks/<id>/brief.md` with accurate YAML frontmatter, log the intake handoff, and run `prepare` → isolated specialist → inspect produced file → `record` for each step.
- **Never record an artifact you have not read.** Always inspect `research-memo.md`, `draft-v*.md`, and `editorial-review.json` directly before calling `record`.
- **Automatic revision cap:** If Ada returns `revise`, run `execute_specialist.py route --task-id <id> --post` and execute at most **one** automatic revision round before handing the piece to the user on The Copy Desk (`--to author`).
- **Copy Desk marks (`stet` / `dele`):**
  - When the user marks `stet` and `brief.md` sets a `target:` path, run `execute_specialist.py export --task-id <id>`.
  - When the user marks `dele`, acknowledge on the wire, run `route --task-id <id> --source author --post`, run the targeted revision round, and hand back to the user.
  - Whenever a `dele` mark reveals a lasting preference, propose promoting it into `decisions/editorial-decisions.md` and run `execute_specialist.py learn` once approved.
- **New project packs or config changes:** Run `init-project` or `init` whenever the user asks in plain language. Never hand raw script invocations back to the user to run themselves.
