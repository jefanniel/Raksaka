"""
Pydantic schemas for the Contextual Router (Pilar 2) internal results.

Note: the actual API-boundary request validation lives in
vault.schemas.VaultQueryRequest, not here. An earlier QueryRequest class in
this module was removed as dead code: it duplicated VaultQueryRequest's
validation logic but was never used on the production request path (see
ADR 0007). Query results, however, do flow through this module's
QueryResponse/CandidateEntry/MatchConfidence on their way from
ai_router.service back to vault.service, which is why those remain here.
"""

from enum import Enum

from pydantic import BaseModel, Field


class MatchConfidence(str, Enum):
    """Which of the 3 threshold-logic paths (PRD 4.3) produced this result."""

    NO_MATCH = "no_match"          # score < 0.5
    AMBIGUOUS = "ambiguous"        # 0.5-0.85, or thin gap between top scores
    CONFIDENT = "confident"        # >= 0.85 with a clear gap over rank-2


class CandidateEntry(BaseModel):
    """A single candidate result. Only uuid + category_label are exposed;
    never ciphertext, never the raw score, per HITL separation (PRD 4.4:
    /vault/query never returns encrypted_payload)."""

    uuid: str
    category_label: str


class QueryResponse(BaseModel):
    """Output schema for POST /vault/query.

    - CONFIDENT: exactly one candidate in `candidates`.
    - AMBIGUOUS: up to 3 candidates in `candidates`, user must pick manually.
    - NO_MATCH: `candidates` is empty, client should fall back to manual
      category browse.
    """

    confidence: MatchConfidence
    candidates: list[CandidateEntry] = Field(default_factory=list)
    ai_unavailable: bool = False