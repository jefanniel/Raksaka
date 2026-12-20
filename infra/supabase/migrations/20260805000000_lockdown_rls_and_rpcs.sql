-- Migration: Lock down direct PostgREST access, add atomic SECURITY DEFINER RPCs,
-- normalize audit actions, and add vault_entries.updated_at trigger.
--
-- Design references:
-- - ADR 0013: direct anon/authenticated table access is revoked so clients cannot
--   bypass backend HITL/audit logging, forge audit rows, or mutate kdf_salt /
--   wrapped_vault_key via PostgREST. All application data access goes through
--   the FastAPI backend using service_role with explicit user_id checks or
--   SECURITY DEFINER RPCs below.
-- - ADR 0012: atomic login throttle counter increment.

-- Ensure RLS is enabled on every application table.
alter table profiles enable row level security;
alter table vault_keys enable row level security;
alter table categories enable row level security;
alter table vault_entries enable row level security;
alter table access_audit_log enable row level security;
alter table export_nonces enable row level security;
alter table login_throttle enable row level security;

-- Drop previously permissive client-facing policies.
drop policy if exists "profiles_select_own" on profiles;
drop policy if exists "profiles_update_own" on profiles;
drop policy if exists "vault_keys_select_own" on vault_keys;
drop policy if exists "vault_keys_update_own" on vault_keys;
drop policy if exists "categories_select_all_authenticated" on categories;
drop policy if exists "vault_entries_select_own" on vault_entries;
drop policy if exists "vault_entries_insert_own" on vault_entries;
drop policy if exists "vault_entries_update_own" on vault_entries;
drop policy if exists "vault_entries_delete_own" on vault_entries;
drop policy if exists "access_audit_log_select_own" on access_audit_log;
drop policy if exists "access_audit_log_insert_own" on access_audit_log;

-- Revoke all direct table privileges from client-facing roles.
revoke all on table
  profiles,
  vault_keys,
  categories,
  vault_entries,
  access_audit_log,
  export_nonces,
  login_throttle
from anon, authenticated;

-- Restrict existing SECURITY DEFINER RPC to service_role only.
revoke all on function claim_export_nonce(text, uuid) from public, anon, authenticated;
grant execute on function claim_export_nonce(text, uuid) to service_role;

-- Normalize access_audit_log.action values and enforce an explicit allowlist.
update access_audit_log
set action = upper(action)
where action <> upper(action);

alter table access_audit_log
  drop constraint if exists access_audit_log_action_check;

alter table access_audit_log
  add constraint access_audit_log_action_check
  check (action in ('RETRIEVE', 'EXPORT', 'ROTATE_PASSWORD'));

-- Allow expired export_nonces cleanup without breaking historical audit rows.
alter table access_audit_log
  drop constraint if exists access_audit_log_export_nonce_fkey;

alter table access_audit_log
  add constraint access_audit_log_export_nonce_fkey
  foreign key (export_nonce)
  references export_nonces (nonce)
  on delete set null;

-- Keep vault_entries.updated_at current on updates.
create or replace function set_vault_entries_updated_at()
returns trigger
language plpgsql
as $$
begin
  new.updated_at = now();
  return new;
end;
$$;

drop trigger if exists trg_vault_entries_updated_at on vault_entries;
create trigger trg_vault_entries_updated_at
  before update on vault_entries
  for each row
  execute function set_vault_entries_updated_at();

-- Atomic progressive-login throttle increment (closes read-then-upsert race).
create or replace function record_failed_login(p_email text)
returns void
language plpgsql
security definer
set search_path = public
as $$
declare
  v_email text := lower(trim(p_email));
begin
  insert into login_throttle (email, failed_count, last_attempt_at)
  values (v_email, 1, now())
  on conflict (email)
  do update set
    failed_count = login_throttle.failed_count + 1,
    last_attempt_at = now();
end;
$$;

revoke all on function record_failed_login(text) from public, anon, authenticated;
grant execute on function record_failed_login(text) to service_role;

-- Atomic single-entry retrieval + audit log write in one database transaction.
create or replace function retrieve_vault_entry_audited(
  p_user_id uuid,
  p_entry_id uuid
)
returns table (
  id uuid,
  encrypted_payload text
)
language plpgsql
security definer
set search_path = public
as $$
declare
  v_id uuid;
  v_payload text;
begin
  select ve.id, ve.encrypted_payload
  into v_id, v_payload
  from vault_entries ve
  where ve.id = p_entry_id
    and ve.user_id = p_user_id;

  if not found then
    return;
  end if;

  insert into access_audit_log (user_id, entry_id, action)
  values (p_user_id, v_id, 'RETRIEVE');

  return query select v_id, v_payload;
end;
$$;

revoke all on function retrieve_vault_entry_audited(uuid, uuid) from public, anon, authenticated;
grant execute on function retrieve_vault_entry_audited(uuid, uuid) to service_role;

-- Atomic password-rotation envelope update + audit log row.
create or replace function rotate_user_envelope(
  p_user_id uuid,
  p_new_kdf_salt text,
  p_new_wrapped_vault_key text
)
returns void
language plpgsql
security definer
set search_path = public
as $$
begin
  update profiles
  set kdf_salt = p_new_kdf_salt
  where id = p_user_id;

  if not found then
    raise exception 'Profile not found for user %', p_user_id;
  end if;

  update vault_keys
  set
    wrapped_vault_key = p_new_wrapped_vault_key,
    key_version = key_version + 1,
    rotated_at = now()
  where user_id = p_user_id;

  if not found then
    raise exception 'Vault key not found for user %', p_user_id;
  end if;

  insert into access_audit_log (user_id, entry_id, action)
  values (p_user_id, null, 'ROTATE_PASSWORD');
end;
$$;

revoke all on function rotate_user_envelope(uuid, text, text) from public, anon, authenticated;
grant execute on function rotate_user_envelope(uuid, text, text) to service_role;
