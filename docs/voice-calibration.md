# Voice Calibration Guide

Content Factory includes a starter analytical voice in `constitution/writing-voice.md` so everything runs immediately. During setup (or anytime you want to recalibrate), your agent replaces that starter file using both halves of voice calibration: **writing samples** and the **judgment interview**.

Why both halves matter: samples capture how you build sentences (cadence, hedging, structure, transitions), while the interview captures how you think and judge (what you reject, what you consider hype, and what separates “done” from “good” under your name). Samples alone miss judgment; judgment alone lacks sentence-level anchors.

You do not need to edit config files or run scripts yourself. Tell your agent *“Let’s calibrate my voice for Content Factory”* and it runs the five stages below with you in conversation.

## 1. Personalize desk names and author profile

Your agent asks for your byline name, preferred coordinator and specialist names, and Copy Desk port, then updates `factory.json` and scaffolds `constitution/author-profile.md` from a short chat about your background, audience, and red lines.

## 2. Supply 3 to 10 writing samples

Share 3 to 10 pieces you stand behind: point your agent to local files, paste URLs, or drop text into chat. Your agent saves clean copies inside `corpus/` (`corpus/*` is gitignored by default except `corpus/README.md`, so private drafts stay local).

## 3. Complete the voice interview in conversation

Your agent walks you through [constitution/voice-interview.md](../constitution/voice-interview.md) in short batches of 4 to 5 questions at a time, recording your candid answers underneath each prompt so you never face a 25-question wall. Skip anything that does not apply.

## 4. Synthesize `constitution/writing-voice.md`

Once samples and interview notes are in place, your agent synthesizes every file in `corpus/`, your answers in `constitution/voice-interview.md`, and `constitution/author-profile.md` into a tailored `constitution/writing-voice.md` covering:

- Worldview and non-negotiable editorial taste
- Register split (personal vs. institutional or project writing)
- Sentence craft rules, anti-slop rules, and mechanics
- Concrete quality bars (`done` vs. `good`)
- 3 to 5 verbatim reference passages pulled directly from `corpus/`

Review the summary your agent presents and adjust any rule that feels off before locking it in.

## 5. Optional blind taste test

People often describe their taste more conservatively than what they actually admire on the page. If you want sharper calibration, ask your agent to run a blind taste test:

1. Your agent collects 6 to 10 short verbatim excerpts from respected writers across your domain and across registers (technical explainer, essay, documentation, commentary), hiding author names in a separate spoiler key.
2. You score each anonymized passage from 1 to 5 with a one-phrase gut reaction naming what worked or grated.
3. Your agent updates the *Worldview* and *Sentence craft* sections of `constitution/writing-voice.md` from your real reactions.

## Ongoing evolution from The Copy Desk

You do not need a perfect constitution on day one. Every time you click **Send back · dele** with margin notes on **The Copy Desk**:
- Your recent margin notes flow automatically into future Lyra and Ada prompts within the same project scope.
- When a note reflects a lasting rule, your agent proposes promoting it into `decisions/editorial-decisions.md` and logs the ruling once you confirm.
