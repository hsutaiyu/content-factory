# Running Content Factory with Any Agent Harness

Content Factory’s Python scripts are completely independent of any specific LLM vendor or IDE. `execute_specialist.py prepare` writes a self-contained prompt file (`tasks/<id>/runs/<role>.prompt.md`), any agent or CLI writes the requested artifact file, and `execute_specialist.py record` validates, lints, and logs the handoff.

## Universal four-step loop

```bash
# 1. Prepare a scoped prompt (returns prompt_abs_path and output_abs_path as JSON)
python3 scripts/execute_specialist.py prepare --role writer --task-id t003-my-post

# 2. Run your agent on tasks/t003-my-post/runs/writer.prompt.md

# 3. Inspect tasks/t003-my-post/draft-v1.md yourself

# 4. Validate, lint, and post to the Copy Desk wire
python3 scripts/execute_specialist.py record --role writer --task-id t003-my-post \
  --note "Draft v1 ready for Ada"
```

Pass files from another repository (source code, specs, existing docs) directly on `prepare` with repeatable `--context /abs/path/to/file` or `--input /abs/path/to/file` flags.

---

## Recipe 1: Claude Code CLI (`claude`)

Run each specialist cleanly in non-interactive print mode from the repository root:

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

Inside interactive Claude Code sessions, you can also load `.agents/skills/content-factory/SKILL.md` (or add a thin `.claude/agents/` wrapper) so Claude acts as **Nora** and dispatches Vera, Lyra, and Ada as isolated subagents.

---

## Recipe 2: OpenAI Codex CLI (`codex exec`)

```bash
TASK=t003-my-post

PROMPT=$(python3 scripts/execute_specialist.py prepare --role writer --task-id "$TASK" | python3 -c "import sys,json; print(json.load(sys.stdin)['prompt_abs_path'])")
REPLY=$(codex exec --ephemeral -s workspace-write "Read $PROMPT and carry it out exactly.")
python3 scripts/execute_specialist.py record --role writer --task-id "$TASK" --wire-text "$REPLY"
```

---

## Recipe 3: Antigravity (or subagent-capable IDEs)

Load `.agents/skills/content-factory/SKILL.md`. Register three role-scoped subagents once per session (`content-researcher` with web/MCP/subagent tools enabled, plus lean `content-writer` and `content-editor` subagents with write tools only) so specialists never inherit coordinator persona clutter. Your main session plays **Nora**, runs `prepare`, invokes the specialist on `prompt_abs_path`, reads the produced file, and runs `record`.

---

## Recipe 4: Cursor, Windsurf, or manual browser LLMs

1. Run `python3 scripts/execute_specialist.py prepare --role writer --task-id <id>` in the terminal.
2. Point your IDE chat (or paste the generated `tasks/<id>/runs/writer.prompt.md`) at your preferred model and save its output to `tasks/<id>/draft-v1.md`.
3. Run `python3 scripts/execute_specialist.py record --role writer --task-id <id>`.
4. Open `http://127.0.0.1:8765` to review diffs, Ada’s review sheet, and record your `stet` or `dele` mark.

## Handling revision rounds (`revise` or `dele`)

Whenever Ada returns `revise` or you mark `dele` on the Copy Desk:

```bash
python3 scripts/execute_specialist.py route --task-id "$TASK" --post
```

Inspect the returned JSON (or `tasks/<id>/runs/revision-plan.md`):
- If `researcher_issues > 0`, run `prepare --role researcher --round 2` → agent → `record` first.
- Then run `prepare --role writer --round 2` → agent → `record`, followed by `prepare --role editor --round 2` → agent → `record`.
- Hand the task back to yourself on the Copy Desk (`factory_events.py append --actor coordinator --type handoff --task-id "$TASK" --to author --summary "On your desk: ..."`).
