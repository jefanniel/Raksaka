-- Phase 1: vault_entries
-- The Main Vault. Stores ciphertext only, as a single structured blob per
-- entry (per PRD section 3.3: [version][iv][ciphertext][authtag]).
-- The backend never has a decryption key for this column.

create table if not exists vault_entries (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references profiles (id) on delete cascade,
  category_id uuid not null references categories (id),
  encrypted_payload bytea not null,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

comment on table vault_entries is 'Ciphertext-only credential storage. encrypted_payload is a single blob: [1-byte version][12-byte IV][ciphertext][16-byte AuthTag], never split into separate columns.';

create index if not exists idx_vault_entries_user_id on vault_entries (user_id);
create index if not exists idx_vault_entries_category_id on vault_entries (category_id);