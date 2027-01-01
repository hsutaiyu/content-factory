# Research Methodology Reference

This reference distills useful patterns from contemporary deep-research agent practice and technical research writing.

## Research as a loop

Good deep research is iterative rather than one-shot:

1. decompose the question
2. search broadly enough to identify the landscape
3. inspect primary sources
4. refine the research questions
5. investigate gaps and contradictions
6. test the emerging model against counter-evidence
7. converge on what the evidence supports
8. synthesize only after the evidence model is stable

The researcher should be willing to revise the research plan when evidence changes the question itself.

## Source handling

A search result is a discovery mechanism, not evidence by itself.

A useful hierarchy is:

**primary source → rigorous secondary source → expert interpretation → community discussion**

The lower levels remain useful for finding terminology, disputes, and leads. Important claims should be traced upward when possible.

## Parallel investigation

Parallelize questions, not just URLs.

For example, “Can design X work?” can become:

- security model
- operational model
- economic model
- implementation precedent
- alternative mechanisms
- failure cases
- formal analysis

This reduces the tendency to let the first plausible narrative determine the research outcome.

## Evidence and reasoning

Keep three things separate:

1. **Evidence:** what a source establishes.
2. **Inference:** what follows from the evidence.
3. **Judgment:** what the researcher believes the evidence implies.

A well-supported evidence chain is more valuable than a large bibliography.

## Counter-evidence

A strong research pass should spend deliberate effort looking for evidence that weakens the emerging conclusion.

Ask:

> What would I expect to find if my current model were wrong?

Search for that.

## Saturation

Do not measure completion by source count.

Research is sufficient when additional sources are mostly repeating known findings and the remaining uncertainty is explicit.

## Technical writing implications

The most useful research memos preserve causal structure:

**problem → constraint → mechanism → consequence → tradeoff → unresolved question**

This structure can later be transformed into public technical writing without fabricating certainty.
