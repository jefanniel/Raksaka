"""
Contextual Router service layer (Pilar 2).

Two distinct embedding call-sites with different data-handling rules:

1. index_entry_category(): called on entry creation. Embeds the category
   LABEL (fixed taxonomy, non-secret, e.g. "Tier 1 Financial App"), never
   the credential payload itself (backend never sees plaintext). The
   resulting vector is persisted to vault_vectors. This is the only path
   that writes to vault_vectors.

2. query_vault(): called on POST /vault/query. Embeds the user's raw search
   PROMPT. Per PRD 4.5 (zero prompt logging), the prompt string must never
   be logged, and must be dropped from memory as soon as it has been
   converted to a vector. This module never calls any logger with the
   `prompt` variable, and does not persist it anywhere.

Per PRD 4.2 (Availability Fail-Safe): any EmbeddingProviderError from either
call-site is caught here and translated into ai_unavailable=True, never a
raw 500. Per PRD 4.4 (HITL): this layer only ever returns {uuid,
category_label}, never encrypted_payload.
"""

from uuid import UUID

from .providers import EmbeddingProviderError, get_embedding_provider
from .schemas import CandidateEntry, MatchConfidence, QueryResponse

# Thresholds per PRD 4.3. Explicitly flagged as hypotheses, not final:
# these must be recalibrated against real similarity score histograms from
# staging data before being treated as production-final (PRD 4.3 note).
CONFIDENT_THRESHOLD = 0.85
AMBIGUOUS_FLOOR = 0.5
# "Thin gap" between top-1 and top-2 that downgrades an otherwise-confident
# top score into the ambiguous path. Also a hypothesis pending calibration.
THIN_GAP_THRESHOLD = 0.05

MAX_CANDIDATES = 3


async def index_entry_category(entry_id: UUID, category_label: str, db) -> None:
    """Embed a category label and upsert the result into vault_vectors.

    Called synchronously as part of the POST /vault/entries flow, per
    I decided to keep entry creation and indexing atomic (the
    entry is not considered fully created until it is searchable).

    Raises EmbeddingProviderError if the provider is down. The caller
    (the vault entries endpoint) decides how to surface this to the client;
    per the atomic-creation decision, a failure here should fail the whole
    entry creation rather than silently create an unsearchable entry.
    """
    provider = get_embedding_provider()
    # NOTE: category_label is fixed taxonomy text, not user-authored secret
    # content, so no special handling is needed here beyond the provider
    # call itself. Contrast with query_vault() below.
    embedding = await provider.embed(category_label)

    await db.rpc(
        "upsert_vault_vector",  # or equivalent insert/update call; adapt to
        # whatever the actual db access layer looks like in apps/api/src/db.
        {
            "p_entry_id": str(entry_id),
            "p_embedding": embedding,
            "p_embedding_provider": provider.__class__.__name__,
        },
    ).execute()


async def query_vault(prompt: str, user_id: UUID, db) -> QueryResponse:
    """Embed the user's search prompt, run similarity search scoped to
    user_id, and apply the 3-tier confidence threshold from PRD 4.3.

    `prompt` is a local variable only. It is used exactly once, to call
    provider.embed(), and is never written to any log, database row, or
    telemetry call anywhere in this function (PRD 4.5, zero prompt logging).
    """
    provider = get_embedding_provider()

    try:
        query_embedding = await provider.embed(prompt)
    except EmbeddingProviderError:
        # Fail-safe per PRD 4.2: never raise a 500 for a down embedding
        # provider. The prompt variable goes out of scope here and is not
        # retained anywhere.
        return QueryResponse(confidence=MatchConfidence.NO_MATCH, ai_unavailable=True)
    # `prompt` must not be referenced again below this point.

    result = db.rpc(
        "match_vault_vectors",
        {
            "query_embedding": query_embedding,
            "match_user_id": str(user_id),
            "match_count": MAX_CANDIDATES,
        },
    ).execute()

    matches = result.data or []
    return _apply_confidence_threshold(matches)


def _apply_confidence_threshold(matches: list[dict]) -> QueryResponse:
    """Implements the 3-tier logic table from PRD 4.3.

    | Top score      | Behavior                                     |
    |----------------|----------------------------------------------|
    | < 0.5          | no_match, empty candidates                   |
    | 0.5-0.85, or   | ambiguous, up to 3 candidates                |
    | thin top1/top2 |                                              |
    | gap            |                                              |
    | >= 0.85, clear | confident, exactly 1 candidate               |
    | gap over rank2 |                                              |
    """
    if not matches:
        return QueryResponse(confidence=MatchConfidence.NO_MATCH)

    top_score = matches[0]["similarity"]

    if top_score < AMBIGUOUS_FLOOR:
        return QueryResponse(confidence=MatchConfidence.NO_MATCH)

    gap_is_thin = False
    if len(matches) > 1:
        gap_is_thin = (top_score - matches[1]["similarity"]) < THIN_GAP_THRESHOLD

    if top_score >= CONFIDENT_THRESHOLD and not gap_is_thin:
        top = matches[0]
        return QueryResponse(
            confidence=MatchConfidence.CONFIDENT,
            candidates=[
                CandidateEntry(uuid=str(top["entry_id"]), category_label=top["category_label"])
            ],
        )

    # Either in the 0.5-0.85 band, or >=0.85 but with a thin gap over rank-2:
    # both are treated as ambiguous per PRD 4.3 ("or gap antar skor tipiz").
    candidates = [
        CandidateEntry(uuid=str(m["entry_id"]), category_label=m["category_label"])
        for m in matches[:MAX_CANDIDATES]
    ]
    return QueryResponse(confidence=MatchConfidence.AMBIGUOUS, candidates=candidates)