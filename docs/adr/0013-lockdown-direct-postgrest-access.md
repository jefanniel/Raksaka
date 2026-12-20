# ADR 0013: Lock Down Direct PostgREST Access Behind Backend and RPCs

**Status:** Accepted

## Context

Because the browser receives a Supabase Auth JWT from `/auth/login`, a holder of that token (or an XSS payload running in the browser) could bypass FastAPI and talk directly to Supabase PostgREST using the public anon key. With permissive `authenticated` RLS policies in place, that caller could:

- Read all `vault_entries.encrypted_payload` rows without writing `access_audit_log` entries (bypassing both HITL separation and bulk-read anomaly monitoring).
- Forge arbitrary `access_audit_log` rows via `access_audit_log_insert_own`.
- Directly overwrite `profiles.kdf_salt` or `vault_keys.wrapped_vault_key` without password verification.
- Invoke `SECURITY DEFINER` RPCs (such as `claim_export_nonce`) whose default Postgres `EXECUTE` privilege is granted to `PUBLIC`.

## Decision

Revoke all direct table privileges from `anon` and `authenticated` on `profiles`, `vault_keys`, `categories`, `vault_entries`, `access_audit_log`, `export_nonces`, and `login_throttle`, and drop the permissive client-facing RLS policies. Keep RLS enabled on all tables.

All database reads and writes go through the FastAPI backend using `service_role`, enforcing:

- Explicit `user_id` ownership predicates in every query against user-owned tables.
- Atomic `SECURITY DEFINER` RPCs (`SET search_path = public`, `EXECUTE` granted to `service_role` only) for sensitive multi-step operations: `claim_export_nonce`, `record_failed_login`, `retrieve_vault_entry_audited`, `rotate_user_envelope`, `upsert_category_embedding`, and `match_user_categories`.
- Normalized uppercase `access_audit_log.action` values enforced by a `CHECK` constraint (`'RETRIEVE'`, `'EXPORT'`, `'ROTATE_PASSWORD'`).

## Consequences

- (+) Audit logging, HITL separation, password-rotation verification, and envelope integrity can no longer be bypassed via PostgREST.
- (+) Removes the risk of unprivileged callers invoking `SECURITY DEFINER` functions directly.
- (-) Backend service code now bears primary responsibility for explicit `user_id` scoping because `service_role` bypasses RLS; this must remain covered by code review and unit tests.
