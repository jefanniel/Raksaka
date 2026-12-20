# ADR 0014: Category-Level Embeddings Replacing Per-Entry `vault_vectors`

**Status:** Accepted (supersedes `vault_vectors` table from earlier drafts)

## Context

In Pillar 2, only the fixed category taxonomy label (14 rows total) was ever embedded — never credential labels or plaintext. Duplicating that identical vector into a per-entry `vault_vectors` table caused four concrete problems:

1. Multiple entries in the same category produced identical cosine similarity scores, making `top1 - top2 == 0` so the `CONFIDENT` tier could never fire when a user had two or more entries in one category.
2. Creating a vault entry depended synchronously on Ollama, returning HTTP `503` whenever the embedding provider was down even though `vault_entries` itself needed no vector.
3. The `ivfflat (lists = 100)` index was created on an empty table and applied `user_id` filtering *after* approximate search, risking empty or degraded recall.
4. `vault_entries.category_id` was already stored in plaintext, so maintaining a separate `vault_vectors` table added complexity without reducing metadata exposure.

## Decision

1. Drop `vault_vectors`, its `ivfflat` index, `upsert_vault_vector`, and `match_vault_vectors`.
2. Store one 768-dim `embedding vector(768)` column directly on `categories` (matching ADR 0006), populated lazily by `ensure_category_embeddings` via `upsert_category_embedding`.
3. `POST /vault/entries` no longer calls the embedding provider at all.
4. `match_user_categories` performs exact cosine similarity over the 14 categories restricted to categories where `EXISTS (SELECT 1 FROM vault_entries WHERE user_id = match_user_id AND category_id = c.id)`.
5. Apply the 3-tier threshold logic (PRD 4.3) to unique category scores first, then fetch matching user entries. If a category matched with `CONFIDENT` but the user owns more than one entry in that category, downgrade the API response `confidence` to `AMBIGUOUS` so the HITL UI asks the user to choose.
6. Apply `nomic-embed-text`'s required task prefixes (`search_document: ` / `search_query: `) via Ollama's `/api/embed` endpoint.

## Consequences

- (+) Entry creation is fast, deterministic, and completely decoupled from AI availability.
- (+) Eliminates tied scores caused by duplicated vectors and removes the broken `ivfflat` index.
- (+) Threshold evaluation operates on at most 14 vectors, making exact cosine scan instantaneous.
- (-) Because semantic matching runs on category labels only, queries cannot distinguish two entries within the same category (the UI explicitly falls back to HITL selection).
- (-) Threshold values (0.85 / 0.5 / 0.05) should be recalibrated against staging histograms using the new `search_document:` / `search_query:` prefixes.
