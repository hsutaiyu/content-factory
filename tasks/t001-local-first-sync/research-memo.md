# Research Memo — Local-First Sync vs. Caching

## Question and scope
Why does building a local-first application require fundamentally different data structures and conflict rules than adding a browser cache in front of an HTTP API?

## Claim ledger
- **Fact:** HTTP caches assume a single authoritative server state; stale entries are invalidated or refetched on reconnect. Local-first apps allow uncoordinated concurrent writes across offline replicas that must later converge without data loss (Kleppmann et al., *Local-First Software*, 2019).
- **Fact:** Two primary convergence families dominate production systems: Conflict-free Replicated Data Types (CRDTs, which guarantee deterministic convergence by mathematical commutativity) and server-arbitrated rebase logs (where the server establishes a total order and clients replay uncommitted local mutations on top).
- **Trade-off:** CRDTs eliminate central coordination during merge at the cost of metadata overhead (tombstones, causal clocks) and subtle semantic surprises when concurrent edits touch invariants like balance limits. Server rebasing keeps storage lean and enforces invariants cleanly, but requires a central authority to settle conflicts and can surprise users if a local mutation is rejected after hours offline.

## Writing handoff
- Open with a concrete offline scenario (two devices editing a shared document on a flight).
- Contrast Option 1 (CRDTs) vs. Option 2 (client rebase on a central log) plainly.
- Close on the hard operational problem: schema migrations across dormant offline clients.
