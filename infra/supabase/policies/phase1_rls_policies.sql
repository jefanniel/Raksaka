-- Row Level Security policies, Phase 1
-- Kept separate from schema migrations for easier standalone security audit.
-- Principle: a user may only read/write rows where auth.uid() matches user_id.
-- categories is fixed reference data, readable by any authenticated user,
-- writable by nobody through the client (managed via migration/seed only).

-- profiles
alter table profiles enable row level security;

create policy "profiles_select_own"
  on profiles for select
  using (auth.uid() = id);

create policy "profiles_update_own"
  on profiles for update
  using (auth.uid() = id);

-- Note: insert into profiles happens via a backend service-role path during
-- registration, not directly from an authenticated client role.

-- vault_keys
alter table vault_keys enable row level security;

create policy "vault_keys_select_own"
  on vault_keys for select
  using (auth.uid() = user_id);

create policy "vault_keys_update_own"
  on vault_keys for update
  using (auth.uid() = user_id);

-- categories: read-only fixed taxonomy, no per-row ownership
alter table categories enable row level security;

create policy "categories_select_all_authenticated"
  on categories for select
  to authenticated
  using (true);

-- vault_entries
alter table vault_entries enable row level security;

create policy "vault_entries_select_own"
  on vault_entries for select
  using (auth.uid() = user_id);

create policy "vault_entries_insert_own"
  on vault_entries for insert
  with check (auth.uid() = user_id);

create policy "vault_entries_update_own"
  on vault_entries for update
  using (auth.uid() = user_id);

create policy "vault_entries_delete_own"
  on vault_entries for delete
  using (auth.uid() = user_id);

-- access_audit_log: append-only from the user's own perspective, no update/delete
alter table access_audit_log enable row level security;

create policy "access_audit_log_select_own"
  on access_audit_log for select
  using (auth.uid() = user_id);

create policy "access_audit_log_insert_own"
  on access_audit_log for insert
  with check (auth.uid() = user_id);

-- Intentionally no update or delete policy on access_audit_log: an audit
-- trail that can be edited or erased by the user it describes is not an
-- audit trail. Only a service-role backend path (bypassing RLS) should be
-- able to correct entries, and normally never needs to.