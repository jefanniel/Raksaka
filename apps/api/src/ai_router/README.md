# ai_router (Phase 2, not yet implemented)

This module will hold the embedding call and pgvector similarity query logic
described in PRD section 4 and ADR 0002.

Do not start implementing this until Phase 1 (manual vault store/retrieve,
no AI involved at all) is working end to end.

Planned contents when Phase 2 starts:
- Embedding API client call
- pgvector cosine similarity query, scoped to the authenticated user via RLS
- Confidence threshold logic (PRD section 4.3): <0.5 no match, 0.5-0.85
  ambiguous top-3, >=0.85 with a clear gap single UUID
- AI_UNAVAILABLE fail-safe handling if the embedding API is down
