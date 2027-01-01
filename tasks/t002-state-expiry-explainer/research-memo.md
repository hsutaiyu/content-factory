# Research Memo — Meridian State Expiry Trade-Offs

## Question and scope
How does epoch-based state expiry in Meridian bound active node disk usage, how does it compare against raising hardware specs or full statelessness, and where does the complexity move?

## Claim ledger
- **Fact (protocol spec):** A Meridian full node currently stores active state slots in an authenticated key-value trie; under sustained write volume (~400 state writes/sec), active disk footprint grows by ~180 GB/year if untouched slots remain resident forever.
- **Fact (design choice):** Meridian uses epoch-based **state expiry** (evicting slots untouched for two full epochs, roughly one year) paired with **witness resurrection** (a returning user attaches a cryptographic inclusion proof against the archival epoch root to restore the slot).
- **Trade-off:** State expiry bounds active SSD usage on validating nodes to roughly 1–2 epochs of working state, but shifts long-term archival retention onto specialized **witness providers** and increases transaction payload size whenever dormant state is revived.
- **Terminology guard:** Never call Meridian by its retired codename (*Project Lattice*) and avoid *state rent* (Meridian does not continuously deduct balance per byte).

## Writing handoff
- Open with the concrete disk-growth math (180 GB/year on consumer SSDs).
- Map Option 1 (bigger hardware), Option 2 (pure stateless clients), and Option 3 (epoch-based state expiry) cleanly.
- Include a plain-English restatement of witness resurrection and close on the open operational problem (making witness availability reliable without centralizing archival providers).
