-- Migration: Add audited vault entry update and delete RPCs.
--
-- Extends access_audit_log_action_check with 'UPDATE' and 'DELETE', and
-- exposes two service_role-only SECURITY DEFINER RPCs so updating or deleting
-- an entry always records its corresponding audit log row atomically
-- (ADR 0013).

alter table access_audit_log
  drop constraint if exists access_audit_log_action_check;

alter table access_audit_log
  add constraint access_audit_log_action_check
  check (action in ('RETRIEVE', 'EXPORT', 'ROTATE_PASSWORD', 'UPDATE', 'DELETE'));

-- Atomically updates an owned entry and records an UPDATE audit row.
create or replace function update_vault_entry_audited(
  p_user_id uuid,
  p_entry_id uuid,
  p_category_id uuid,
  p_encrypted_payload text
)
returns table (id uuid)
language plpgsql
security definer
set search_path = public
as $$
begin
  update vault_entries ve
  set
    category_id = p_category_id,
    encrypted_payload = p_encrypted_payload
  where ve.id = p_entry_id
    and ve.user_id = p_user_id;

  if not found then
    return;
  end if;

  insert into access_audit_log (user_id, entry_id, action)
  values (p_user_id, p_entry_id, 'UPDATE');

  return query select p_entry_id;
end;
$$;

revoke all on function update_vault_entry_audited(uuid, uuid, uuid, text) from public, anon, authenticated;
grant execute on function update_vault_entry_audited(uuid, uuid, uuid, text) to service_role;

-- Atomically records a DELETE audit row and deletes the owned entry.
-- Inserts the audit row BEFORE deleting so the FK succeeds; ON DELETE SET NULL
-- then clears access_audit_log.entry_id while keeping the historical audit row.
create or replace function delete_vault_entry_audited(
  p_user_id uuid,
  p_entry_id uuid
)
returns boolean
language plpgsql
security definer
set search_path = public
as $$
begin
  perform 1
  from vault_entries ve
  where ve.id = p_entry_id
    and ve.user_id = p_user_id;

  if not found then
    return false;
  end if;

  insert into access_audit_log (user_id, entry_id, action)
  values (p_user_id, p_entry_id, 'DELETE');

  delete from vault_entries ve
  where ve.id = p_entry_id
    and ve.user_id = p_user_id;

  return true;
end;
$$;

revoke all on function delete_vault_entry_audited(uuid, uuid) from public, anon, authenticated;
grant execute on function delete_vault_entry_audited(uuid, uuid) to service_role;
