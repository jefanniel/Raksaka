-- Patch: vault_entries.encrypted_payload should be text, not bytea.
--
-- Root cause: Supabase's REST API (PostgREST) accepts JSON over HTTP, which
-- has no native binary type. A plain string sent for a bytea column gets
-- stored as the raw bytes of that string's characters, not decoded from
-- base64 as intended. On read, Postgres returns bytea in its \x-hex text
-- representation, corrupting the round trip.
--
-- Since the backend never inspects or manipulates ciphertext content (fully
-- opaque per the zero-knowledge design), there is no reason to fight
-- PostgREST's binary handling. Storing the already-base64-encoded blob as
-- text end to end is simpler and equally secure, the entropy and opacity of
-- the encrypted content is unchanged by its storage representation.
--
-- Existing rows (Phase 1 test data only) are cleared first since their
-- bytea content is already corrupted by the bug above and not recoverable
-- as meaningful ciphertext.

delete from vault_entries;

alter table vault_entries
  alter column encrypted_payload type text;

comment on column vault_entries.encrypted_payload is 'Base64-encoded ciphertext blob: [version][iv][ciphertext][authtag], per PRD section 3.3. Stored as text, never inspected or decoded server-side.';