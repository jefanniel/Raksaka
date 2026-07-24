-- Phase 1: access_audit_log
-- Audit trail for retrieval actions. Never stores prompt text or any
-- searchable content, only structural facts (who, what, when, which action).

create table if not exists access_audit_log (
  log_id uuid primary key default gen_random_uuid(),
  user_id uuid not null references profiles (id) on delete cascade,
  entry_id uuid references vault_entries (id) on delete set null,
  action text not null,
  created_at timestamptz not null default now()
);

comment on table access_audit_log is 'Structural audit log only. Must never contain prompt text, category labels, or any other searchable/sensitive content, see PRD section 6.';
comment on column access_audit_log.action is 'Example values: RETRIEVE, LOGIN, EXPORT_REQUESTED. Keep this an enumerable set, not freeform text.';

create index if not exists idx_access_audit_log_user_id on access_audit_log (user_id);
create index if not exists idx_access_audit_log_created_at on access_audit_log (created_at);