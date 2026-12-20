# ADR 0012: Progressive Login Delay and Deterministic HMAC Salt Response

**Status:** Accepted

## Context

Two issues existed in the initial auth hardening design (PRD section 3.5):

1. A hard lockout after 5 failed login attempts creates a trivial denial-of-service vector: any attacker who knows a victim's email can repeatedly submit wrong credentials to lock out the legitimate owner.
2. On `POST /auth/salt`, the backend ran a dummy Argon2id computation plus padding when an email was *not* found, while returning immediately after a DB query when the email *was* found (and returned 404 vs 200). Because Argon2id actually executes client-side — never server-side on the real login path — the dummy computation inverted the timing side channel and made unknown emails measurably slower.

## Decision

1. **Progressive delay instead of hard lockout:** Track consecutive failures per normalized email (`lower(trim(email))`) in `login_throttle`, incremented atomically via the `record_failed_login` Postgres RPC. The first 2 failures impose no delay; subsequent attempts require exponential delay (`2s, 4s, 8s, 16s, 32s`, capped at `60s`) before being accepted. Supplement with a per-IP sliding-window rate limiter on `/auth/*`.
2. **Deterministic HMAC fake salt on `POST /auth/salt`:** When an email does not exist, return HTTP `200` with a deterministic 16-byte hex salt derived from `HMAC-SHA256(RAKSAKA_SALT_HMAC_SECRET, lower(trim(email)))[:32]` and default `KdfParams`, with no dummy Argon2id call and no `time.sleep`.

## Consequences

- (+) Legitimate owners cannot be permanently locked out by unauthenticated attackers.
- (+) `/auth/salt` returns identical status codes, schema, and comparable latency for existing and non-existing accounts.
- (+) Eliminates `argon2-cffi` from the backend runtime dependencies.
- (-) `RAKSAKA_SALT_HMAC_SECRET` must be provisioned outside development; rotating it changes fake salts returned for unknown emails.
- (-) In-memory per-IP rate limiting is per-process and should be backed by a shared store or edge limiter in multi-instance deployments.
