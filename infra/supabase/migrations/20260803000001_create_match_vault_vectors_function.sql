-- Migration: RPC function for cosine similarity search over vault_vectors.
-- Supabase/PostgREST cannot express a vector <=> comparison directly through
-- the REST layer, so this is exposed as a Postgres function called via
-- service_client.rpc(...) from the backend (never called by the client
-- directly, consistent with ADR 0003/0006: vault_vectors is backend-only).
--
-- user_id scoping is enforced INSIDE the function body (via the join to
-- vault_entries), not relied upon via RLS alone, since this function runs
-- with the privileges of whichever role calls it (service-role bypasses RLS
-- entirely). This is the actual access boundary for this query path.

create or replace function match_vault_vectors(
    query_embedding vector(768),
    match_user_id uuid,
    match_count int default 3
)
returns table (
    entry_id uuid,
    category_id uuid,
    category_label text,
    similarity float
)
language sql
stable
as $$
    select
        vv.entry_id,
        c.id as category_id,
        c.label as category_label,
        1 - (vv.embedding <=> query_embedding) as similarity
    from vault_vectors vv
    join vault_entries ve on ve.id = vv.entry_id
    join categories c on c.id = ve.category_id
    where ve.user_id = match_user_id
    order by vv.embedding <=> query_embedding
    limit match_count;
$$;

comment on function match_vault_vectors is
    'Cosine similarity search scoped to a single user''s entries. Called only '
    'via service-role from the backend AI router (Pilar 2), never exposed to '
    'clients directly. user_id filtering happens in the function body, which '
    'is the real access boundary here since service-role bypasses RLS.';