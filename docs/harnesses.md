# Agent Harness Integration Guide

This guide is for the user’s primary coding agent (or anyone inspecting the plumbing) during Stage 2 of [AGENTS.md](../AGENTS.md).

Content Factory’s Python scripts are completely independent of any specific LLM vendor or IDE. Your agent acts as the editorial coordinator (**Nora**, or the user’s chosen name), calls `scripts/execute_specialist.py prepare` to generate a self-contained prompt file (`tasks/<id>/runs/<role>.prompt.md`), dispatches an isolated specialist run to write the target artifact, inspects the artifact directly, and calls `scripts/execute_specialist.py record` to validate, lint, and post to the Copy Desk wire.

The user never types any of the commands below; the orchestrating agent executes them behind the scenes.

## Universal four-step specialist loop

```bash
# 1. Prepare a scoped prompt (returns prompt_abs_path and output_abs_path as JSON)
python3 scripts/execute_specialist.py prepare --role writer --task-id t003-my-post

# 2. Dispatch an isolated specialist on tasks/t003-my-post/runs/writer.prompt.md

# 3. Inspect tasks/t003-my-post/draft-v1.md directly

# 4. Validate, lint, and post to the Copy Desk wire
python3 scripts/execute_specialist.py record --role writer --task-id t003-my-post \
  --note "Draft v1 ready for Ada" --wire-text "<specialist reply>"
```

Pass files from another repository (source code, specs, existing docs) directly on `prepare` with repeatable `--context /abs/path/to/file` or `--input /abs/path/to/file` flags.

---

## Claude Code

**Wire the orchestrator:** Link or copy `.agents/skills/content-factory/SKILL.md` into the user’s Claude Code skills directory (or project `.claude/skills/content-factory/SKILL.md`) so Claude acts as coordinator across sessions and remembers the absolute path to this repository.

**Dispatch specialists:** Inside interactive sessions, configure role-scoped subagents (`.claude/agents/`) or dispatch headless non-interactive specialist runs from the repository root:

```bash
TASK=t003-my-post

# Research (Vera)
PROMPT=$(python3 scripts/execute_specialist.py prepare --role researcher --task-id "$TASK" | python3 -c "import sys,json; print(json.load(sys.stdin)['prompt_abs_path'])")
REPLY=$(claude -p "Read $PROMPT and execute it exactly." --permission-mode acceptEdits --no-session-persistence)
python3 scripts/execute_specialist.py record --role researcher --task-id "$TASK" --wire-text "$REPLY"

# Draft (Lyra)
PROMPT=$(python3 scripts/execute_specialist.py prepare --role writer --task-id "$TASK" | python3 -c "import sys,json; print(json.load(sys.stdin)['prompt_abs_path'])")
REPLY=$(claude -p "Read $PROMPT and execute it exactly." --permission-mode acceptEdits --no-session-persistence)
python3 scripts/execute_specialist.py record --role writer --task-id "$TASK" --wire-text "$REPLY"

# Review (Ada)
PROMPT=$(python3 scripts/execute_specialist.py prepare --role editor --task-id "$TASK" | python3 -c "import sys,json; print(json.load(sys.stdin)['prompt_abs_path'])")
REPLY=$(claude -p "Read $PROMPT and execute it exactly." --permission-mode acceptEdits --no-session-persistence)
python3 scripts/execute_specialist.py record --role editor --task-id "$TASK" --wire-text "$REPLY"
```

---

## OpenAI Codex

**Wire the orchestrator:** Codex automatically discovers `AGENTS.md` at the repository root and skills under `.agents/skills/`. To invoke Content Factory from other repositories, link `.agents/skills/content-factory/` into the user’s global Codex skills directory with the absolute path to this repository noted.

**Dispatch specialists:** Run each specialist in an ephemeral isolated process via `codex exec`:

```bash
TASK=t003-my-post

PROMPT=$(python3 scripts/execute_specialist.py prepare --role writer --task-id "$TASK" | python3 -c "import sys,json; print(json.load(sys.stdin)['prompt_abs_path'])")
REPLY=$(codex exec --ephemeral -s workspace-write "Read $PROMPT and carry it out exactly.")
python3 scripts/execute_specialist.py record --role writer --task-id "$TASK" --wire-text "$REPLY"
```

---

## Antigravity

**Wire the orchestrator:** Link `.agents/skills/content-factory/SKILL.md` into the user’s Antigravity skills directory (for example `~/.gemini/config/skills/content-factory/SKILL.md`) so the coordinator works from any workspace.

**Dispatch specialists:** Define three role-scoped subagents once per session so specialists never inherit coordinator conversation history:
- `content-researcher` (**Vera**): enable web/research, MCP, and subagent tools plus write access.
- `content-writer` (**Lyra**): enable write tools only (clean prose context).
- `content-editor` (**Ada**): enable write tools only (independent review context).

The main session plays coordinator, runs `prepare`, invokes the matching subagent on `prompt_abs_path`, reads the produced file, and runs `record`.

---

## Hermes

**Wire the orchestrator:** Register `.agents/skills/content-factory/SKILL.md` in Hermes’s skills directory and record this repository’s absolute path in Hermes’s persistent instructions/memory so the agent acts as coordinator from any working directory.

**Dispatch specialists:** Use Hermes’s isolated subagent/delegation tool (or headless CLI runner) to execute each `prompt_abs_path` in a clean context window with no parent chat history: give the researcher web/search capabilities and keep writer and editor scoped to local file tools, then inspect the output file and call `record`.

---

## Cursor, Windsurf, and other harnesses

**Wire the orchestrator:** Point your harness rules or skills configuration at `AGENTS.md` and `.agents/skills/content-factory/SKILL.md`.

**Dispatch specialists:** If the harness supports isolated subagents or background tasks, dispatch each `prompt_abs_path` to a fresh specialist session. In single-session environments without subagents, the agent executes `prepare`, reads `prompt_abs_path` strictly as that role without mixing prior chatter, writes the target artifact, verifies it, and runs `record`.

---

## Handling revision rounds (`revise` or `dele`)

Whenever Ada returns `revise` or the user marks `dele` on **The Copy Desk**:

```bash
python3 scripts/execute_specialist.py route --task-id "$TASK" --post
```

Inspect the returned JSON (or `tasks/<id>/runs/revision-plan.md`):
- If `researcher_issues > 0`, run `prepare --role researcher --round 2` → isolated specialist → inspect → `record` first.
- Run `prepare --role writer --round 2` → isolated specialist → inspect → `record`, then `prepare --role editor --round 2` → isolated specialist → inspect → `record`.
- Hand the task back to the user on The Copy Desk:
  ```bash
  python3 scripts/factory_events.py append --actor coordinator --type handoff \
    --task-id "$TASK" --to author --summary "On your desk: <title> (R<N>, Ada <verdict>)"
  ```
