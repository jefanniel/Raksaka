-- Phase 1: vault_keys
-- Envelope encryption key material (ADR 0001). Only the wrapped DEK lives here.
-- The KEK that wraps it is never transmitted or stored server-side.
--
-- Note: an earlier draft included a `user_vector_salt` column intended to
-- protect the vector store. That mitigation was rejected in ADR 0003
-- (structural analysis defeats it even if the salt is unknown, and the salt
-- would live in the same database as the data it is meant to protect anyway).
-- It is intentionally omitted here.

create table if not exists vault_keys (
  user_id uuid primary key references profiles (id) on delete cascade,
  wrapped_vault_key bytea not null,
  key_version int not null default 1,
  rotated_at timestamptz not null default now()
);

comment on table vault_keys is 'Wrapped Vault Key (DEK) per user, per ADR 0001. Rotating the Master Password only requires re-wrapping this key, not touching vault_entries.';
comment on column vault_keys.wrapped_vault_key is 'DEK encrypted client-side by the KEK before being sent here. The server never sees the unwrapped DEK.';