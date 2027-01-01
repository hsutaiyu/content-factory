# Calibrating Your Own Writing Voice

Content Factory includes a starter analytical voice in `constitution/writing-voice.md` so you can test the full workflow immediately. To make the desk sound genuinely like *you*, replace that starter file using both halves of voice calibration: **writing samples** and the **judgment interview**.

Why both halves matter: samples capture how you build sentences (cadence, hedging, structure, transitions), while the interview captures how you think and judge (what you reject, what you consider hype, and what separates “done” from “good” under your name). Samples alone miss judgment; judgment alone lacks sentence-level anchors.

## Step 1: Personalize `factory.json` and your profile

```bash
python3 scripts/execute_specialist.py init --author "Your Name" --coordinator "Nora"
```

Open the generated `constitution/author-profile.md` and fill in your background, technical depth, audience, and red lines.

## Step 2: Drop writing samples into `corpus/`

Place 3–10 pieces you stand behind inside `corpus/` (Markdown or plain text): technical explainers, engineering blog posts, docs, memos, or essays. `corpus/*` is gitignored by default (except `corpus/README.md`) so private drafts stay local.

## Step 3: Complete the voice interview

Open [constitution/voice-interview.md](../constitution/voice-interview.md) and write candid, unpolished answers beneath the questions that matter to you. Skip anything irrelevant.

## Step 4: Synthesize your constitution

Ask your coding agent (Claude Code, Codex, Cursor, or Antigravity) to run this calibration prompt:

```text
Read every file in corpus/ alongside my answers in constitution/voice-interview.md
and constitution/author-profile.md.

Rewrite constitution/writing-voice.md to codify my actual voice, worldview,
register split (personal vs. institutional/project), sentence craft rules,
anti-slop rules, mechanics, and 3-5 verbatim reference passages pulled from
my corpus/ samples. Keep every rule grounded in real patterns from my writing
and interview answers rather than generic style advice.
```

Inspect the updated `constitution/writing-voice.md` closely before committing or running tasks.

## Step 5 (optional): Blind taste test

People often describe their taste more conservatively than what they actually admire on the page. If you want sharper calibration:

1. Ask your agent to gather 6–10 short verbatim excerpts from respected writers across your domain and across registers (technical explainer, essay, documentation, commentary), stripping author names into a separate spoiler key file.
2. Score each anonymized passage 1–5 with a one-phrase gut reaction naming what worked or grated.
3. Feed your ratings back to your agent to sharpen the *Worldview* and *Sentence craft* sections of `constitution/writing-voice.md`.

## Ongoing evolution on the Copy Desk

You do not need to get the constitution perfect on day one. Every time you mark `dele` with specific margin notes on the Copy Desk:
- Your recent notes flow automatically into future Lyra and Ada prompts within the same project scope.
- Reusable preferences can be promoted permanently into `decisions/editorial-decisions.md` via:
  ```bash
  python3 scripts/execute_specialist.py learn --scope universal --ruling "<concise rule>" --source "<task-id> Author dele"
  ```
