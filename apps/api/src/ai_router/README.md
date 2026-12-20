# ai_router (Pilar 2, complete)

Embedding-based semantic search over vault entries, per PRD section 4 and
ADR 0002. Never sees plaintext, never writes to `vault_entries`, only ever
returns `{uuid, category_label}` (HITL, PRD 4.4).

## Structure

- `providers/base.py` — `EmbeddingProvider` abstract interface,
  `EmbeddingProviderError` / `EmbeddingDimensionMismatch` exceptions.
  Vector dimension is locked at 768 (`EMBEDDING_DIM`), see ADR 0006.
- `providers/nomic_local.py` — default provider, calls a local Ollama
  instance running `nomic-embed-text`.
- `providers/api_provider.py` — optional API-based provider (stub/template),
  requires native 768-dim output support, no dimension-coercion fallback
  (padding/truncation is explicitly rejected per ADR 0006).
- `providers/factory.py` — `get_embedding_provider()`, resolves which
  provider to use via `src.core.config.Settings` (`RAKSAKA_EMBEDDING_PROVIDER`
  env var), cached per-process.
- `service.py` — `index_entry_category()` (embeds a category label on entry
  creation, upserts to `vault_vectors`) and `query_vault()` (embeds a search
  prompt, runs cosine similarity search via the `match_vault_vectors` RPC,
  applies the 3-tier confidence threshold from PRD 4.3). Zero prompt logging
  is enforced here: the raw prompt string is never passed to any logger.
- `schemas.py` — `MatchConfidence`, `CandidateEntry`, `QueryResponse`. Note:
  request validation for the actual API boundary lives in
  `vault.schemas.VaultQueryRequest`, not here (see ADR 0007).

## Confidence threshold (PRD 4.3)

| Top score | Behavior |
|---|---|
| < 0.5 | `no_match`, empty candidates, client falls back to manual browse |
| 0.5-0.85, or thin gap to rank-2 | `ambiguous`, up to 3 candidates |
| >= 0.85 with a clear gap over rank-2 | `confident`, exactly 1 candidate |

**These thresholds (0.5 / 0.85 / thin-gap 0.05) are hypotheses, not final.**
Per PRD 4.3, they need recalibration against a real similarity score
histogram from staging data. See `tests/test_threshold_logic.py`, which
locks in current behavior so any recalibration is a visible, deliberate
change rather than silent drift.

## Testing

`apps/api/tests/test_threshold_logic.py`, `test_providers.py`,
`test_service.py` cover this module directly. `test_vault_service.py`
covers its integration into `vault/service.py`.