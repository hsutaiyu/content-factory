# Bounding node storage with state expiry

Every distributed state machine runs into the same long-term bottleneck: history can be pruned easily, while active state grows forever. On Meridian, sustained traffic of 400 state writes per second adds roughly 180 GB of live key-value entries per year. If every validating node has to keep every untouched account slot on local SSD indefinitely, consumer hardware eventually falls behind and verification concentrates in a few commercial data centers.

The key question is how to keep full-node storage bounded without sacrificing independent verification. Broadly, protocol designers have three options:

- **Option 1: Raise hardware requirements.** Accept unbounded disk growth and let node operators buy multi-terabyte NVMe arrays. Implementation stays simple, at the cost of pricing out independent validators over time.
- **Option 2: Pure stateless clients.** Drop local state storage completely and require every transaction to attach cryptographic proofs for every slot it reads or writes. Active disk drops near zero, but block bandwidth spikes because every active user now ships witnesses on every call.
- **Option 3: Epoch-based state expiry.** Evict state slots that have not been touched for two epochs (roughly one year), while keeping hot state resident on disk.

Meridian adopts Option 3. When a slot expires, its data is not destroyed permanently; validating nodes drop the raw value while retaining the small cryptographic root for that epoch. If an inactive user returns later, they perform **witness resurrection** by submitting an inclusion proof proving the slot’s prior value against the archived root, restoring it into the active epoch.

In plain terms, state expiry moves cold data off every validator’s SSD without forcing active users to carry cryptographic proofs on everyday transactions.

## What state expiry actually costs

State expiry is not free storage. It trades local validator disk for two new engineering burdens:

1. **Archival witness providers:** Someone must retain historical state trees so dormant users can fetch resurrection proofs months later. If only two commercial indexers serve witnesses reliably, censorship risk creeps back in through the archival layer.
2. **Wallet and RPC UX:** Returning users should never manually assemble inclusion proofs; wallets must detect expired slots and fetch witnesses automatically.

The cryptography behind Meridian’s witness resurrection is already settled. The remaining open problem is building an open, incentivized market of witness providers so dormant users can always revive old state without trusting a single gateway.
