# Why local-first sync is harder than caching

Consider a web app that caches API responses in IndexedDB so pages load on a train. That part is straightforward, because the server remains the sole source of truth and stale reads simply expire on reconnect. The moment two offline devices can modify the same record, caching stops helping and sync becomes a distributed-systems problem.

Take a concrete failure case: two teammates edit a shared project checklist on separate flights. Alice checks off item three and renames it; Bob deletes item three and appends item four. Six hours later both laptops reconnect. Wall-clock timestamps cannot settle the conflict safely, because client clocks drift and neither user saw the other’s edit before acting.

In practice, local-first architectures split into two main paths:

- **Option 1: Conflict-free Replicated Data Types (CRDTs, data structures whose updates commute mathematically so every replica reaches the same state regardless of arrival order).** You eliminate central merge coordination, but you pay in permanent metadata overhead (tombstones tracking deleted items) and lose strict enforcement of cross-field invariants such as non-negative balances.
- **Option 2: Server-arbitrated rebasing.** Each client applies optimistic mutations locally and queues them; upon reconnect, a central server establishes a canonical order and clients replay uncommitted local changes on top. Storage stays compact and invariant checks stay straightforward, at the cost of reintroducing a central authority that can reject an edit hours after the user thought it was saved.

In plain terms, a cache only remembers what the server already decided; a sync engine has to reconcile parallel histories that diverged while nobody was listening.

Once a team settles on a merge model, the remaining hard problem is rarely the merge algorithm itself. The real operational wall is schema evolution: handling a dormant laptop that wakes up after four months offline and replays mutations generated under an older data model without corrupting live replicas.
