# ADR 0008: Export Nonce Consumed via Dedicated `POST /export/retrieve-batch`, Atomic, 2-Minute Expiry

**Status:** Accepted

## Context

PRD section 6 defines `export_nonces` (`nonce` PK, `user_id`, `entry_ids` jsonb,
`expires_at`, `used`) explicitly as "Anti replay for export sessions." PRD
section 7 lists `POST /export/request-nonce` in the API contract, but does
not specify which endpoint actually *consumes* that nonce during the batch
ciphertext retrieval step that precedes client-side PDF rendering (PRD
§5.2, steps 1-4).

Pilar 2 (ADR 0004) already established `POST /vault/retrieve/{uuid}` as a
single-entry, HITL-gated retrieval endpoint: one UUID, one explicit user
confirmation, one `access_audit_log` row. Export is a structurally different
flow — the user's confirmation already happened via the "I UNDERSTAND"
point-of-no-return modal (PRD §5.2 step 2), applying to a pre-selected batch
of entries, not a per-entry AI-search confirmation. Reusing
`/vault/retrieve/{uuid}` for this would require tracking partial progress
across N separate stateless HTTP requests tied to one nonce.

PRD §5.3 (Strict Manual Retry) is explicit: if the export flow fails
partway, there is no silent smart retry. State is fully flushed and the user
restarts from step 1, specifically to avoid holding plaintext buffers or
tokens in memory longer than necessary. A nonce-consumption design that
allows a "partially used" state (e.g. 3 of 5 entries retrieved before a
network failure) contradicts this atomicity principle and introduces a nonce
state machine with no clean recovery path.

## Decision

Add a dedicated endpoint, **`POST /export/retrieve-batch`**:

- Input: `{nonce}`.
- Validation and consumption happen as **one atomic UPDATE**, not as
  separate SELECT-then-UPDATE steps, to close the TOCTOU window where two
  parallel requests with the same nonce could both pass validation before
  either sets `used = true`, resulting in the ciphertext being served
  twice:

  ```sql
  UPDATE export_nonces
  SET used = true
  WHERE nonce = $1 AND user_id = $2 AND used = false AND expires_at > now()
  RETURNING entry_ids;
  ```

  If this returns a row, the nonce was validly claimed by this request
  (and only this request — the `used = false` predicate in the `WHERE`
  clause is what makes it atomic under concurrent access) and the returned
  `entry_ids` are then fetched. If it returns zero rows, the nonce was
  already used, expired, or didn't match — the request fails immediately,
  no entries are fetched, and no further write happens.
- On success: returns `{entry_id, encrypted_payload}` for every entry in
  the claimed `entry_ids`, in a single response.
- On any failure (zero rows from the UPDATE, or one or more entry_ids no
  longer exist or don't belong to the user after the nonce was already
  claimed): the nonce stays `used = true` (it was already atomically
  claimed) but no usable data is returned, and the client is expected to
  restart from `request-nonce` per PRD §5.3, not retry this call with the
  same nonce. A nonce is single-shot by construction; a claimed-but-failed
  nonce is not recoverable, which is intentional — it prevents an attacker
  from using a failed response as a retry oracle against the same nonce.
- This is a single atomic action at the database level: the entries are
  either all fetched off a validly claimed nonce, or none are. There is no
  partial-success response shape.

`POST /vault/retrieve/{uuid}` is unchanged and continues to serve only the
Pilar 2 HITL single-entry confirmation flow (ADR 0004). It is not extended
with a nonce parameter.

Nonce expiry is fixed at **2 minutes** from `request-nonce` issuance. This
is deliberately tight: the nonce only needs to cover one round trip
(`retrieve-batch`), not the full export flow (PDF render, AES encryption,
OAuth, upload), which happens entirely client-side after this step and has
no further backend/nonce involvement.

## Consequences

- (+) Matches PRD §5.3's atomicity requirement exactly: nonce lifecycle is
  binary (unused → used, or unused → expired), never partially consumed.
- (+) `export_nonces.used` as a single boolean is sufficient; no additional
  progress-tracking column is needed. This matches the schema as already
  locked in PRD section 6, rather than requiring a schema change to support
  partial-batch tracking.
- (+) Keeps `/vault/retrieve/{uuid}` semantically pure per ADR 0004 (single
  entry, HITL, one audit log row per call), instead of overloading it with
  a second, structurally different access pattern.
- (+) Audit trail for "bulk read" pattern monitoring (the same operational
  mitigation ADR 0003 relies on) is preserved, correctly matching the
  existing `access_audit_log` schema rather than the schema PRD §6 actually
  defines. `access_audit_log` has a singular `entry_id` column, not a list,
  and no column referencing a nonce or export session. Writing one row per
  entry is therefore correct as-is; what's added is a nullable
  `export_nonce` column (small migration, additive/non-breaking) so all N
  rows from one export batch can be grouped back into a single session for
  querying and anomaly detection, without changing the existing
  one-row-per-entry-access granularity that the rest of the system already
  relies on. `POST /export/retrieve-batch` writes one `access_audit_log`
  row per entry successfully returned, each with `action = 'export'` and
  `export_nonce` set to the consumed nonce. If the batch fails partway
  (e.g. an entry_id no longer exists), the entire response fails per the
  all-or-nothing rule above, and zero audit rows are written for that
  attempt — a failed claim is not partially logged as a partial success.
- (+) Short nonce lifetime is viable specifically because it only has to
  cover one fast backend call, not the slower client-side render/encrypt/
  upload sequence.
- (-) Introduces a new endpoint and a new service-layer function, with some
  logic overlap with `/vault/retrieve/{uuid}` (both ultimately read
  `encrypted_payload` from `vault_entries` under RLS/ownership checks).
  Mitigated by sharing the underlying single-entry fetch helper at the
  service layer, while keeping the two route handlers and their audit-log
  semantics separate.
- Revisit trigger: if a future requirement needs partial/resumable batch
  export (e.g. very large vaults where a single round trip becomes
  impractical), this ADR must be revisited alongside a schema change to
  `export_nonces` for progress tracking.