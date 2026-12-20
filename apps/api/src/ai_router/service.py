"""
Contextual Router service layer (Pillar 2, ADR 0006, ADR 0014).

Embeddings live once per fixed category row in `categories` (14 rows total)
rather than being duplicated per vault entry. This keeps entry creation free
of embedding-provider dependencies and avoids artificial score ties between
multiple entries sharing a category.

Privacy rules:
- Category labels are fixed non-secret taxonomy text.
- User search prompts are embedded once via `provider.embed_query(prompt)` and
  never logged, persisted, or referenced again (PRD 4.5).
- Transient `EmbeddingProviderError` maps to `ai_unavailable=True` (PRD 4.2);
  `EmbeddingDimensionMismatch` is re-raised as a hard configuration error.
"""

import asyncio
from uuid import UUID

from .providers import (
    EmbeddingDimensionMismatch,
    EmbeddingProviderError,
    get_embedding_provider,
)
from .schemas import CandidateEntry, MatchConfidence, QueryResponse

# Initial thresholds per PRD 4.3 (pending staging histogram calibration).
CONFIDENT_THRESHOLD = 0.85
AMBIGUOUS_FLOOR = 0.5
THIN_GAP_THRESHOLD = 0.05

MAX_CANDIDATES = 3


async def ensure_category_embeddings(db) -> None:
    """Lazily populates embeddings for any `categories` row missing one."""
    provider = get_embedding_provider()

    result = await asyncio.to_thread(
        lambda: db.table("categories")
        .select("id, label")
        .is_("embedding", "null")
        .execute()
    )
    rows = result.data or []
    for row in rows:
        embedding = await provider.embed_document(row["label"])
        await asyncio.to_thread(
            lambda cat_id=row["id"], vec=embedding: db.rpc(
                "upsert_category_embedding",
                {
                    "p_category_id": str(cat_id),
                    "p_embedding": vec,
                    "p_embedding_provider": provider.__class__.__name__,
                },
            ).execute()
        )


def _select_categories_by_threshold(
    matches: list[dict],
) -> tuple[MatchConfidence, list[dict]]:
    """Applies the 3-tier threshold logic from PRD 4.3 to unique categories."""
    if not matches:
        return MatchConfidence.NO_MATCH, []

    top_score = matches[0]["similarity"]
    if top_score < AMBIGUOUS_FLOOR:
        return MatchConfidence.NO_MATCH, []

    gap_is_thin = False
    if len(matches) > 1:
        gap_is_thin = (top_score - matches[1]["similarity"]) < THIN_GAP_THRESHOLD

    if top_score >= CONFIDENT_THRESHOLD and not gap_is_thin:
        return MatchConfidence.CONFIDENT, [matches[0]]

    return MatchConfidence.AMBIGUOUS, matches[:MAX_CANDIDATES]


async def query_vault(prompt: str, user_id: UUID, db) -> QueryResponse:
    """Embeds the search prompt, matches against categories containing the
    caller's entries, applies confidence thresholds, and returns UUID+label
    candidates only (never ciphertext, HITL PRD 4.4).
    """
    provider = get_embedding_provider()

    try:
        await ensure_category_embeddings(db)
        query_embedding = await provider.embed_query(prompt)
    except EmbeddingDimensionMismatch:
        # Configuration error must fail loudly rather than look like an outage.
        raise
    except EmbeddingProviderError:
        return QueryResponse(confidence=MatchConfidence.NO_MATCH, ai_unavailable=True)
    # `prompt` must not be referenced again below this point.

    rpc_result = await asyncio.to_thread(
        lambda: db.rpc(
            "match_user_categories",
            {
                "query_embedding": query_embedding,
                "match_user_id": str(user_id),
                "match_count": MAX_CANDIDATES,
            },
        ).execute()
    )
    category_matches = rpc_result.data or []
    confidence, selected_categories = _select_categories_by_threshold(category_matches)
    if confidence == MatchConfidence.NO_MATCH or not selected_categories:
        return QueryResponse(confidence=MatchConfidence.NO_MATCH)

    category_rank = {
        str(cat["category_id"]): idx for idx, cat in enumerate(selected_categories)
    }
    category_ids = list(category_rank.keys())

    entries_result = await asyncio.to_thread(
        lambda: db.table("vault_entries")
        .select("id, category_id, categories(label)")
        .eq("user_id", str(user_id))
        .in_("category_id", category_ids)
        .execute()
    )
    entry_rows = entries_result.data or []
    if not entry_rows:
        return QueryResponse(confidence=MatchConfidence.NO_MATCH)

    entry_rows.sort(
        key=lambda row: category_rank.get(str(row["category_id"]), len(category_rank))
    )

    candidates = [
        CandidateEntry(
            uuid=str(row["id"]),
            category_label=row["categories"]["label"],
        )
        for row in entry_rows[:MAX_CANDIDATES]
    ]

    # If the matched category was confident but the user owns multiple entries
    # in that category, downgrade to AMBIGUOUS so the HITL UI asks them to pick.
    if confidence == MatchConfidence.CONFIDENT and len(entry_rows) > 1:
        confidence = MatchConfidence.AMBIGUOUS

    return QueryResponse(confidence=confidence, candidates=candidates)
