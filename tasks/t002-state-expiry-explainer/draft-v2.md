# Bounding node storage with state expiry

Consider a Meridian full node sustaining 400 state writes per second. Historical blocks can be pruned after verification, yet every untouched account or storage slot stays resident in the active state trie forever, adding roughly 180 GB of live data per year. If every validator must hold every abandoned slot on a local SSD indefinitely, consumer hardware falls behind and independent verification concentrates in commercial data centers.

The key question is how to cap full-node disk usage without breaking independent verification. Broadly, protocol engineers face three design paths:

- **Option 1: Raise hardware requirements.** Accept unbounded state growth and require operators to run multi-terabyte NVMe arrays. Protocol logic stays minimal, but the operator set shrinks as disk and sync costs compound each year.
- **Option 2: Stateless clients (validating nodes that verify state transitions purely from proofs attached to each block, holding no full state trie locally).** Local disk usage drops near zero, at the cost of much higher network bandwidth because even everyday active transactions must carry proofs.
- **Option 3: Epoch-based state expiry.** Keep recently active state resident on every node while evicting slots untouched for two full epochs (roughly one year).

Meridian chooses Option 3. When a slot crosses the two-epoch threshold, validating nodes drop its raw payload while keeping the compact cryptographic root for that archived epoch. When a dormant user returns, they restore the slot through **witness resurrection** (submitting a cryptographic inclusion proof against the archived epoch root so validators verify the prior value and reinstate it in the active trie).

In plain terms, state expiry moves cold, untouched data off every validator’s SSD without forcing active users to attach bulky proofs to routine transactions.

## Where the complexity moves

State expiry does not create free storage; it shifts storage pressure from active validators onto two new surfaces:

1. **Witness providers:** Archival nodes must retain expired epoch trees so returning users can retrieve inclusion proofs months or years later. Even though a single honest archival copy suffices to prove correctness, relying on one or two hosted providers would reintroduce availability and censorship bottlenecks.
2. **Client and wallet orchestration:** Ordinary users must never assemble cryptographic proofs by hand. Wallets and RPC gateways must detect expired slots transparently and attach resurrection witnesses before broadcast.

The cryptography behind witness resurrection is well understood and fits within Meridian’s existing verification budget. The open engineering problem is operational: ensuring an open set of witness providers can serve historical proofs reliably enough that a user returning after two years offline never notices the expiry boundary.
