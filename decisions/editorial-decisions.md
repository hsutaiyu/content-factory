# Editorial Decisions Log

Durable record of settled editorial rulings, terminology decisions, and reusable lessons distilled from Copy Desk marks (`stet` / `dele`).

**How this works:**
- Whenever a `dele` margin note or review surfaces a reusable preference, log it via `python3 scripts/execute_specialist.py learn --scope <universal|project:slug> --ruling "<rule>" --source "<provenance>"`.
- `execute_specialist.py prepare` automatically injects all `universal` rows plus matching `project:<slug>` rows (never leaking one project’s rulings into another).
- Permanent changes to `constitution/writing-voice.md` or `projects/<slug>/` should be reviewed and approved by the author before editing.

## Settled Rulings

| Date | Scope | Ruling | Source |
| --- | --- | --- | --- |
| 2027-01-01 | `universal` | When explaining a technical mechanism for a mixed audience, state the concrete problem and failure mode in paragraph one before introducing protocol or data-structure names. | Starter ruling |
| 2027-01-01 | `universal` | Present architectural alternatives as explicit trade-offs (what each option gains and what it sacrifices) rather than arguing against strawman alternatives. | Starter ruling |
| 2027-01-01 | `project:example-protocol` | Always write "state expiry" (two words, lowercase) and "Meridian" (never the retired codename "Project Lattice"). | Starter ruling |

## Task Outcome Tracker

Track first-pass accept rate (`stet` on the first review) and recurring edit themes across tasks.

| Task | Type | Project | Rounds before Author | First mark | Reusable lesson |
| --- | --- | --- | --- | --- | --- |
| `t001-local-first-sync` | essay | none | 2 | `stet` | Concrete sync conflict example grounded the CRDT vs. OT trade-off immediately. |
