---
name: content-factory
description: >-
  Run content or research tasks through Content Factory (Nora/Vera/Lyra/Ada) —
  drafting or revising essays, blogs, developer docs, microcopy, social copy,
  RFCs, or standalone research, managing revision rounds and Copy Desk marks
  (stet/dele), scaffolding isolated project packs, and exporting approved files.
---

# Content Factory Operator Skill

Operate the flat five-person editorial desk (**Author**, **Nora** / `coordinator`, **Vera** / `researcher`, **Lyra** / `writer`, **Ada** / `editor`) directly from this repository (or point at its scripts from any other project repository).

- **Config:** `factory.json` (author/coordinator names, Copy Desk port, author profile path)
- **Live Copy Desk:** `python3 scripts/factory_server.py` (default `http://127.0.0.1:8765`)
- **Scripts:**
  - Adapter: `python3 scripts/execute_specialist.py`
  - Wire: `python3 scripts/factory_events.py`
  - Linter: `python3 scripts/factory_lint.py`

Canonical workflow specs live in `workflows/` (`orchestration.md`, `research.md`, `writing.md`, `editorial-review.md`).

## 1. Triage and intake

Decide the pipeline shape before writing a brief:
- **Full editorial pipeline** (deep dives, essays, blogs, docs, whitepapers, RFCs): **Vera → Lyra → Ada → Author**.
- **Writer-first** (short microcopy, social copy, or briefs with all facts already supplied): **Lyra → Ada → Author**.
- **Standalone research** (`type: research`): **Vera → Nora inspects `research-memo.md` → Author on Copy Desk**.

Create `tasks/<id>/brief.md`:

```yaml
---
project: none          # any project slug (e.g. example-protocol) or none
type: essay            # essay, blog, technical-deep-dive, docs, microcopy, social, research, rfc, etc.
word_limit: 800        # optional integer cap enforced by factory_lint.py
quality_bar: done      # done | good
research_depth: auto   # auto | light | standard | deep
profile: true          # default: true (set false to omit constitution/author-profile.md)
target:                # optional absolute path to sync after Author marks stet
---
```

File Nora’s intake handoff on the wire:

```bash
python3 scripts/factory_events.py append \
  --actor coordinator --type handoff --task-id <id> --to researcher \
  --summary "New brief: <short title>" --content "Brief at tasks/<id>/brief.md"
```

## 2. Prepare → Run specialist → Read → Record

`prepare` returns JSON containing `prompt_abs_path` and `output_abs_path`. Pass `prompt_abs_path` to your specialist subagent or CLI runner (see `docs/harnesses.md`), inspect the produced file yourself, and then run `record`:

```bash
# 1. Vera (when triaged for research)
python3 scripts/execute_specialist.py prepare --role researcher --task-id <id> [--context /abs/path ...]
# -> run specialist on prompt_abs_path -> read output_abs_path
python3 scripts/execute_specialist.py record --role researcher --task-id <id> \
  --note "Research memo ready" --wire-text "<specialist reply>"

# 2. Lyra
python3 scripts/execute_specialist.py prepare --role writer --task-id <id> [--context /abs/path ...]
# -> run specialist on prompt_abs_path -> read output_abs_path
python3 scripts/execute_specialist.py record --role writer --task-id <id> \
  --note "Draft v1 ready for Ada" --wire-text "<specialist reply>"

# 3. Ada
python3 scripts/execute_specialist.py prepare --role editor --task-id <id>
# -> run specialist on prompt_abs_path -> read output_abs_path
python3 scripts/execute_specialist.py record --role editor --task-id <id> \
  --note "Review filed: <verdict>" --wire-text "<specialist reply>"
```

**Never record an artifact you have not read.**

## 3. Revisions and Copy Desk marks (`stet` / `dele`)

- **Ada `accept`:** Hand straight to the Author on the Copy Desk:
  ```bash
  python3 scripts/factory_events.py append \
    --actor coordinator --type handoff --task-id <id> --to author \
    --summary "On your desk: <title> (R<N>, Ada accept)"
  ```
- **Ada `revise`:** Run at most **one** automatic revision round (`route --task-id <id> --post` → Vera only if `needs_research: true` → Lyra → Ada), then hand to the Author.
- **Author `stet` (`accept`):** Done. If `target:` is set in `brief.md`, run `python3 scripts/execute_specialist.py export --task-id <id>`.
- **Author `dele` (`iterate`):** Acknowledge on the wire, run `route --task-id <id> --source author --post`, execute the routed round, and hand back to the Author. Distill reusable rules via `execute_specialist.py learn`.
