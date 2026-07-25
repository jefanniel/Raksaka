# ADR 0004: Splitting the `/vault/query` and `/vault/retrieve` Endpoints

**Status:** Accepted

## Context
The initial API contract draft had a single `/vault/query` endpoint that accepted a prompt and directly returned `{uuid, encrypted_payload}`. This silently bypassed the Human in the Loop (HITL) principle: once ciphertext leaves the server at the "search" stage, the client side confirmation step becomes an empty formality, since the data is already in the client's hands before the user actually picks anything.

## Decision
Split this into two endpoints with distinct responsibilities:
- `POST /vault/query`: input `{prompt}`, output **only** `{uuid, category_label}` for each candidate. Ciphertext is never returned here.
- `POST /vault/retrieve/{uuid}`: called **after** the user confirms which UUID they meant in the UI. Only at this point is `encrypted_payload` returned, and this action is logged to `access_audit_log`.

## Consequences
- (+) HITL is enforced at the API architecture level, not just as a UI convention that an impatient client developer could skip.
- (+) More precise audit trail: `access_audit_log` records actual retrievals, not every search query.
- (-) Adds one extra network round trip compared to a single endpoint design. Accepted as a small trade off for guaranteeing HITL.