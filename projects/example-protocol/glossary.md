# Meridian Terminology Glossary (`example-protocol`)

Shared terminology authority for `project: example-protocol` research, writing, and editorial review.

| Term | Status | Notes |
| --- | --- | --- |
| Meridian | settled | Primary protocol name. |
| Project Lattice | deprecated | Retired internal codename; never use in external drafts (enforced by `lint.json`). |
| state expiry | settled | Two words, lowercase in prose. Mechanism that evicts untouched state slots after an epoch threshold. |
| state rent | deprecated | Avoid conflating with Meridian’s expiry model; Meridian uses epoch-based expiry with witness resurrection rather than continuous per-byte rent deduction. |
| witness resurrection | settled | Restoring an expired state slot by submitting a cryptographic inclusion proof against the archival root. |
| stateless client | settled | A validating node that verifies state transitions from attached witnesses without holding the full state trie locally. |
| witness provider | provisional | Archival node or service storing historical state needed to construct resurrection proofs. |
