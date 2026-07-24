-- Phase 1: profiles
-- Stores KDF material and the re-hashed Auth Hash. Never stores the Master Key
-- or any encryption key material directly.

create table if not exists profiles (
  id uuid primary key references auth.users (id) on delete cascade,
  email text not null unique,
  kdf_salt text not null,
  auth_hash_hashed text not null,
  kdf_params jsonb not null default '{"algorithm": "argon2id", "memory_kib": 65536, "iterations": 3, "parallelism": 1}'::jsonb,
  created_at timestamptz not null default now()
);

comment on table profiles is 'Per-user auth and KDF metadata. auth_hash_hashed is the server-side bcrypt hash of the client-derived Auth Hash, never the raw Auth Hash itself.';
comment on column profiles.kdf_params is 'Versioned Argon2id parameters, stored per-user so parameter upgrades do not break existing accounts.';