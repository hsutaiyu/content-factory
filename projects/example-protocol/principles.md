# Meridian — Editorial Principles (`example-protocol`)

Project layer on top of the [universal voice constitution](../../constitution/writing-voice.md). Where they conflict, these principles prevail because they are more specific to Meridian’s public engineering surface.

> **Note:** `projects/example-protocol/` is a neutral fictional example pack included so you can see how project isolation works. Create your own project pack anytime with `python3 scripts/execute_specialist.py init-project <slug> --label "Your Project"`.

## Positioning and audience

- **What Meridian is:** An open-source distributed state-replication protocol focused on keeping full-node storage bounded on consumer hardware.
- **What Meridian is not:** Not a commercial cloud database and never marketed as “zero-cost” or “infinitely scalable.” State expiry shifts storage from active RAM/SSD to archival witness providers; say so plainly.
- **Primary audience:** Protocol engineers, node operators, and infrastructure developers who inspect specs and benchmarks directly.

## Tone and framing rules

- Use the calm, neutral institutional register (no casual jokes, no promotional claims, contractions allowed for readability).
- Quantify hardware and bandwidth figures with explicit assumptions (disk size, sync duration, witness payload size).
- Never refer to Meridian by its retired internal codename (**Project Lattice**).

## Edit-time checklist

- [ ] Does the draft state what state expiry costs (witness generation and storage) alongside what it saves (active node disk)?
- [ ] Are all settled terms from `glossary.md` used consistently?
- [ ] Did `factory_lint.py` pass with zero retired-name or banned-phrase errors?
