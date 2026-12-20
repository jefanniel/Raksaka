-- Migration: RPC function to upsert a single entry's embedding into
-- vault_vectors. Called from index_entry_category() in the AI router
-- service layer, on entry creation (and re-embedding, if category ever
-- changes for an existing entry).

create or replace function upsert_vault_vector(
    p_entry_id uuid,
    p_embedding vector(768),
    p_embedding_provider text default 'nomic-embed-text'
)
returns void
language sql
as $$
    insert into vault_vectors (entry_id, embedding, embedding_provider)
    values (p_entry_id, p_embedding, p_embedding_provider)
    on conflict (entry_id)
    do update set
        embedding = excluded.embedding,
        embedding_provider = excluded.embedding_provider,
        updated_at = now();
$$;

comment on function upsert_vault_vector is
    'Inserts or updates the embedding for a single vault entry. Called only '
    'via service-role from the backend (Pilar 2 AI router), never exposed '
    'to clients. Idempotent by entry_id.';