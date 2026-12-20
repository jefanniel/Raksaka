# ADR 0007: Manual Browse Split into GET /vault/entries, POST /vault/query Reserved for Semantic Search

**Status:** Accepted

## Context
In Pilar 1, `POST /vault/query` had no request body and simply listed all of the
user's entries unranked, with `ai_unavailable` hardcoded to `true` (there was
no AI Agent yet). `apps/web`'s vault page called this endpoint both for
ordinary manual browsing and as the (at the time, permanent) fallback UI.

Pilar 2 implements the Contextual Router per PRD section 4 and ADR 0002/0006:
`POST /vault/query` now needs to accept `{prompt}` and perform embedding-based
semantic search, returning results per the 3-tier confidence threshold (PRD
4.3). Reusing the same endpoint for two different purposes, an empty-body
"list everything" call and a `{prompt}`-bearing semantic search call, would
mean the request shape alone determines behavior, which is fragile and
undocumented in the API contract (PRD section 7 already lists
`POST /vault/query` as taking `{prompt}` specifically).

PRD 4.2 (Availability Fail-Safe) also requires a manual category browse UI
that the client falls back to when `AI_UNAVAILABLE` is returned. That fallback
needs its own stable, always-available endpoint that does not depend on the
embedding provider being up at all, since its entire purpose is to work when
the AI path is down.

## Decision
Split into two distinct endpoints:

- **`GET /vault/entries`**: manual browse. Lists all of the user's entries,
  unranked, exactly matching Pilar 1's `list_entries()` behavior. Used both
  for ordinary manual browsing and as the client-side fallback when
  `POST /vault/query` returns `ai_unavailable: true`. Has no dependency on the
  embedding provider and cannot itself be affected by `AI_UNAVAILABLE`.
- **`POST /vault/query`**: semantic search only, per PRD section 7. Requires a
  `{prompt}` body (validated per PRD 4.5, see `VaultQueryRequest`). Returns
  the same response shape (`{candidates, ai_unavailable}`) as before, so
  `apps/web` did not need any change to how it consumes the response, only to
  which endpoint it calls for which purpose.

`POST /vault/entries` (entry creation) is unaffected and unrelated to this
split; it was already a separate route.

## Consequences
- (+) The API contract now matches PRD section 7 exactly: `POST /vault/query`
  genuinely takes `{prompt}` and does semantic search, nothing implicit.
- (+) The manual-browse fallback path (PRD 4.2) is structurally guaranteed to
  work independently of the embedding provider's health, since it is a
  separate endpoint with no code path touching `ai_router`.
- (-) Breaking change for any existing client of the old `POST /vault/query`
  (empty-body list-everything) behavior. `apps/web` was updated in the same
  session (see `vault-client.ts`'s `listEntries` now calling
  `GET /vault/entries`, and the new `queryVault` calling `POST /vault/query`
  with a prompt). Any other client integration would need the same update.
- Revisit trigger: none anticipated; this aligns the implementation with a
  contract PRD section 7 already specified from the start.