# ADR 0002: Embedding Based Similarity Search, Not Generative LLM

**Status:** Accepted

## Context
The AI Agent (Contextual Router) was initially imagined as a generative LLM that receives a prompt and metadata, then returns the most relevant UUID. But this task is fundamentally a semantic matching problem, not a complex reasoning problem.

## Decision
Use **embeddings with `pgvector` cosine similarity** as the primary search mechanism, instead of a generative LLM call per query.

## Consequences
- (+) Deterministic and much easier to test (no non determinism from an LLM provider).
- (+) Faster and cheaper. No generative inference round trip needed on every retrieve.
- (+) Can later run on a self hosted embedding model, reducing metadata exposure to third party APIs.
- (-) Less flexible for prompts that require complex reasoning (for example indirect time or event references). Accepted as a Phase 2 limitation, it can be revisited as a re ranking layer on top of similarity results rather than a full replacement.
- (-) A public embedding model combined with a fixed category taxonomy opens up a dictionary attack risk against `vault_vectors`. See ADR 0003.