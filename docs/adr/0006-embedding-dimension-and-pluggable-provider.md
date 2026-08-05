# ADR 0006: Embedding Dimension Locked at 768, Pluggable Provider Architecture

**Status:** Accepted

## Context
ADR 0002 already decided the Contextual Router uses embedding-based similarity search via `pgvector`, not a generative LLM per query. That ADR did not fix a specific model or vector dimension. The PRD's database schema (section 6) lists `vault_vectors.embedding` as `VECTOR(1536)`, which happens to match OpenAI's `text-embedding-3-small` output size, but this was a placeholder from the initial draft, not a deliberate model choice.

The actual default embedding provider chosen for Pilar 2 is `nomic-embed-text`, a self-hosted open-source model, for two reasons:
1. It keeps prompt text (and its embedding computation) inside infrastructure Jefanniel controls by default, reducing metadata exposure to third-party APIs, consistent with ADR 0002's stated benefit ("can later run on a self hosted embedding model, reducing metadata exposure to third party APIs").
2. Jefanniel wants the system to remain pluggable, allowing an API-based provider (e.g. OpenAI) to be swapped in later via an environment variable, without a full rewrite.

The problem: `nomic-embed-text` outputs 768-dimensional vectors, while the PRD schema specifies `VECTOR(1536)`. `pgvector` requires a fixed dimension per column, set at migration time. A single column cannot transparently store vectors of two different dimensions, and there is no runtime-dynamic dimension option in `pgvector` as of this writing. This is a blocking decision: no Pilar 2 code (migration, service layer, or endpoint) can proceed until the column dimension is fixed.

## Decision
The `vault_vectors.embedding` column is fixed at **`VECTOR(768)`**, matching `nomic-embed-text`'s native output. This supersedes the `VECTOR(1536)` figure in the original PRD draft.

Consequences of this choice for the pluggable provider architecture:
- `nomic-embed-text` (the default, self-hosted) is used as-is, no transformation needed.
- Any alternative provider (e.g. an API-based model like OpenAI's `text-embedding-3-small` at 1536 dimensions) **must** be adapted to 768 dimensions before being written to or compared against `vault_vectors`. Acceptable adaptation strategies, in order of preference:
  1. Select an API provider/model that natively supports a 768-dim output mode (some providers expose a `dimensions` parameter allowing truncation at the model's own training level, e.g. Matryoshka-style embeddings). This is the only approach that preserves embedding quality without introducing an ad-hoc transformation.
  2. If no native 768-dim mode exists for a given provider, that provider is **not compatible** with the current schema and must not be plugged in without a schema migration first.
- Naive dimension-matching hacks (zero-padding a smaller vector, truncating a larger one post-hoc, or averaging blocks) are explicitly **rejected**. These distort cosine similarity in ways that are not equivalent to a model trained/truncated for that dimension, silently degrading the confidence thresholds defined in PRD 4.3. A provider that cannot honestly produce a 768-dim vector must be excluded, not forced.
- Switching the default provider's dimension in the future (e.g. moving to a 1024-dim self-hosted model) requires a new migration and a full re-embedding backfill of `vault_vectors`. This is expected to be rare and treated as a breaking schema change, not a config toggle.

## Consequences
- (+) Unblocks all Pilar 2 implementation (migration, service layer, endpoint) with a single fixed, documented dimension.
- (+) Keeps the default path fully self-hosted, minimizing metadata exposure per ADR 0002's rationale.
- (+) Provider pluggability is preserved for genuinely compatible providers, without compromising vector quality via hacky dimension coercion.
- (-) Not every API-based embedding provider will be a drop-in replacement; some are excluded unless they support native 768-dim output.
- (-) The PRD's `VECTOR(1536)` figure is now stale and should be corrected in a future PRD revision to avoid confusion for anyone reading section 6 in isolation.
- Revisit trigger: if the default self-hosted provider changes to a model with a different native dimension, this ADR must be revisited alongside a new migration and backfill plan.