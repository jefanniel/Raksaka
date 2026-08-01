-- Fixes wrapped_vault_key column type: was bytea, should be text.
--
-- Same underlying issue previously fixed for vault_entries.encrypted_payload
-- (migration 20260725110000): PostgREST/JSON cannot cleanly represent raw
-- bytea, so Supabase's REST layer returns it as a `\x`-prefixed hex string
-- instead of the base64 the client expects. The client only ever treats
-- this column as an opaque, already-encoded string (see envelope.ts,
-- packWrappedVaultKey/unpackWrappedVaultKey), so bytea provided no benefit
-- here, only an extra encoding layer to work around.
--
-- Existing rows are preserved: their bytea content is valid UTF-8 text
-- (base64 strings written as raw bytes), so convert_from(..., 'UTF8')
-- recovers the original string losslessly.

alter table vault_keys
  alter column wrapped_vault_key type text
  using convert_from(wrapped_vault_key, 'UTF8');

comment on column vault_keys.wrapped_vault_key is 'Base64-encoded, packed [iv][wrapped key] blob (see apps/web/src/lib/crypto/envelope.ts). Opaque to the server, only meaningful to the client KEK. Stored as text, not bytea, so PostgREST returns it as-is instead of hex-encoding it.';