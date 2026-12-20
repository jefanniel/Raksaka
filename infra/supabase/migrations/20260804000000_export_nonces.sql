-- Adds export_nonces, an export_nonce link column on access_audit_log, and
-- a claim_export_nonce() RPC for Pilar 3 (Multi-Platform Distributor).
--
-- Context: PRD section 6 already reserved export_nonces as "Anti replay
-- for export sessions", but left open how a nonce actually gets consumed.
-- ADR 0008 settled this: a dedicated POST /export/retrieve-batch call
-- claims a nonce and returns ciphertext for its whole entry_ids batch in
-- one all-or-nothing response, rather than reusing the single-entry
-- POST /vault/retrieve/{uuid} flow from Pilar 2 (ADR 0004), which has a
-- different semantic (AI-suggested single entry + per-entry HITL
-- confirmation, not a pre-selected batch export).
--
-- The claim itself has to be a single atomic UPDATE, not a
-- SELECT-then-UPDATE from application code: two concurrent requests
-- carrying the same nonce could otherwise both pass validation before
-- either one flips `used`, and the same ciphertext batch would be served
-- twice. Expressing this as a plpgsql function keeps that atomicity a
-- property of the database (row locking under one UPDATE statement)
-- rather than something the Python service layer has to get right on its
-- own every time it's called.
--
-- access_audit_log gets one new nullable column, export_nonce, rather than
-- a new table or a jsonb list of entry_ids. Each entry in an export batch
-- still gets its own row (same one-row-per-entry-access granularity the
-- table already uses for Pilar 2's /vault/retrieve/{uuid}), and
-- export_nonce lets all rows from one export session be grouped back
-- together for the bulk-read anomaly monitoring described in ADR 0003.

create table export_nonces (
  nonce text primary key,
  user_id uuid not null references auth.users (id) on delete cascade,
  entry_ids jsonb not null,
  expires_at timestamptz not null,
  used boolean not null default false,
  created_at timestamptz not null default now()
);

create index idx_export_nonces_user_id on export_nonces (user_id);

-- Not required for correctness (claim_export_nonce already checks
-- expires_at on every call), just keeps the table queryable for a future
-- periodic cleanup job instead of growing unbounded.
create index idx_export_nonces_expires_at on export_nonces (expires_at);

-- RLS enabled with no policies: same pattern as vault_vectors and
-- login_throttle. Backend/service-role only. The real access boundary is
-- the explicit user_id predicate inside claim_export_nonce() below, since
-- the service role bypasses RLS entirely.
alter table export_nonces enable row level security;

comment on table export_nonces is 'Anti-replay for export sessions (PRD section 6, ADR 0008). One row per POST /export/request-nonce call, covering a pre-validated batch of entry_ids. Backend/service-role only, no RLS policies.';
comment on column export_nonces.entry_ids is 'Array of vault_entries.id (as text) validated as owned by user_id at request-nonce time. Claimed atomically and as a whole by claim_export_nonce(), never partially.';
comment on column export_nonces.used is 'Set true by claim_export_nonce() in the same statement that validates the nonce. A nonce that fails to fully resolve after being claimed (see retrieve_batch in src/export/service.py) stays used=true; it is not un-claimed, to avoid a retry oracle against the same nonce.';

alter table access_audit_log
  add column export_nonce text references export_nonces (nonce);

comment on column access_audit_log.export_nonce is 'Set only for action=export rows, written by POST /export/retrieve-batch (ADR 0008). NULL for all other actions, including Pilar 2''s /vault/retrieve/{uuid}. Groups the N per-entry rows from one export session for bulk-read anomaly monitoring (ADR 0003).';

create index idx_access_audit_log_export_nonce
  on access_audit_log (export_nonce)
  where export_nonce is not null;

-- Atomically validates and consumes a nonce in a single UPDATE, closing
-- the TOCTOU window a separate validate-then-update sequence would have.
-- Returns the claimed entry_ids on success, or NULL if the nonce didn't
-- exist, didn't belong to p_user_id, was already used, or was expired --
-- deliberately not distinguishing which, so the caller can't use this to
-- enumerate nonce state (same anti-enumeration posture as
-- get_salt_for_email in src/auth/service.py).
create or replace function claim_export_nonce(p_nonce text, p_user_id uuid)
returns jsonb
language plpgsql
security definer
set search_path = public
as $$
declare
  v_entry_ids jsonb;
begin
  update export_nonces
  set used = true
  where nonce = p_nonce
    and user_id = p_user_id
    and used = false
    and expires_at > now()
  returning entry_ids into v_entry_ids;

  return v_entry_ids;
end;
$$;

comment on function claim_export_nonce is 'Atomic nonce claim for Pilar 3 export (ADR 0008). Single UPDATE with used=false in the WHERE clause is what makes two concurrent callers with the same nonce mutually exclusive -- do not refactor this into a SELECT check followed by a separate UPDATE.';