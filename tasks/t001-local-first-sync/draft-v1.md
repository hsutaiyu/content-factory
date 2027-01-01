# Why local-first sync is harder than caching

Adding an offline cache to a web app is easy. You store the last HTTP response in IndexedDB, serve it while the user is offline, and refresh when the network comes back. The moment you let two offline devices edit the same record, however, caching stops helping and sync becomes a distributed-systems problem.

Consider a simple example: a team edits a shared checklist from two laptops on separate flights. One person checks off item three and renames it; the other deletes item three and adds item four. When both laptops reconnect six hours later, no timestamp tells you which state is right, because device clocks drift and neither client saw the other’s change.

Broadly, local-first teams pick between two convergence designs:

- **Option 1: Conflict-free Replicated Data Types (CRDTs).** Every mutation carries causal metadata so replicas converge identically regardless of message order. You gain true peer-to-peer merging without a central coordinator, but you pay for it in metadata growth (tombstones for deleted items) and weak enforcement of business invariants like non-negative account balances.
- **Option 2: Server-arbitrated rebasing.** Clients apply optimistic writes locally and queue mutations; on reconnect, a central server orders them and clients replay pending edits on top. You get compact storage and clean invariant checks, at the cost of reintroducing a central authority that may reject an edit hours after the user saw it succeed.

In plain terms, a cache only remembers what the server already decided, while a sync engine must reconcile histories that diverged before the server knew they existed.

Even after you pick a merge strategy, the hardest boundary in local-first software is operational: schema migrations. When a dormant tablet comes back online after three months running an old client version, your sync layer must still understand its queued writes without corrupting everyone else’s state.
