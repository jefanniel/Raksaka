-- Migration: Replace per-entry vault_vectors with category-level embeddings.
--
-- Design reference: ADR 0014.
-- Previously, every vault_entries row duplicated the exact embedding of its
-- fixed category label into vault_vectors (causing tied cosine scores, broken
-- thin-gap checks, unnecessary Ollama calls during entry creation, and an
-- ivfflat index built on an empty table). Storing the 14 category embeddings
-- once on `categories` removes all of those issues while keeping semantic
-- search scoped to categories that the user actually has entries in.

-- Remove old per-entry vector infrastructure.
drop index if exists vault_vectors_embedding_cosine_idx;
drop function if exists upsert_vault_vector(uuid, vector, text);
drop function if exists match_vault_vectors(vector, uuid, int);
drop table if exists vault_vectors;

-- Store one 768-dim embedding (ADR 0006) per fixed category taxonomy row.
alter table categories
  add column if not exists embedding vector(768),
  add column if not exists embedding_provider text,
  add column if not exists embedding_updated_at timestamptz;

comment on column categories.embedding is
  '768-dim embedding of the category label (ADR 0006, ADR 0014). Populated lazily or via backfill; never derived from user credentials.';

-- Backend-only RPC to store/update a category's embedding.
create or replace function upsert_category_embedding(
  p_category_id uuid,
  p_embedding vector(768),
  p_embedding_provider text default 'NomicLocalProvider'
)
returns void
language sql
security definer
set search_path = public
as $$
  update categories
  set
    embedding = p_embedding,
    embedding_provider = p_embedding_provider,
    embedding_updated_at = now()
  where id = p_category_id;
$$;

revoke all on function upsert_category_embedding(uuid, vector, text) from public, anon, authenticated;
grant execute on function upsert_category_embedding(uuid, vector, text) to service_role;

-- Backend-only RPC for cosine similarity search over categories where the
-- caller actually owns at least one vault entry.
create or replace function match_user_categories(
  query_embedding vector(768),
  match_user_id uuid,
  match_count int default 3
)
returns table (
  category_id uuid,
  category_label text,
  similarity float
)
language sql
stable
security definer
set search_path = public
as $$
  select
    c.id as category_id,
    c.label as category_label,
    1 - (c.embedding <=> query_embedding) as similarity
  from categories c
  where c.embedding is not null
    and exists (
      select 1
      from vault_entries ve
      where ve.user_id = match_user_id
        and ve.category_id = c.id
    )
  order by c.embedding <=> query_embedding
  limit match_count;
$$;

revoke all on function match_user_categories(vector, uuid, int) from public, anon, authenticated;
grant execute on function match_user_categories(vector, uuid, int) to service_role;
