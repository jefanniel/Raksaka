-- Migration: create vault_vectors table for Pilar 2 (Contextual Router / AI Agent)
-- Per PRD section 6 and ADR 0004: embedding dimension locked at 768 (nomic-embed-text default).
-- Per ADR 0003: this table is backend/service-role access only, never queried directly by clients.
-- Per PRD section 7 and 8.2: RLS enforced, no client-side reads, bulk-read anomalies must be
-- monitorable via access_audit_log (handled at the application layer, not in this migration).

create extension if not exists vector;

create table if not exists vault_vectors (
    entry_id uuid primary key references vault_entries(id) on delete cascade,
    embedding vector(768) not null,
    embedding_provider text not null default 'nomic-embed-text',
    embedding_model_version text,
    created_at timestamptz not null default now(),
    updated_at timestamptz not null default now()
);

comment on table vault_vectors is
    'Stores category-label embeddings for semantic search (Pilar 2 / Contextual Router). '
    'Never contains raw prompt text (zero prompt logging, PRD 4.5). '
    'Dimension fixed at 768 per ADR 0004 (nomic-embed-text default provider). '
    'Backend/service-role access only per ADR 0003 residual risk acceptance.';

comment on column vault_vectors.embedding is
    'Fixed at 768 dimensions (ADR 0004). Any pluggable provider must natively output '
    'or be configured to output 768 dims; padding/truncation hacks are rejected per ADR 0004.';

comment on column vault_vectors.embedding_provider is
    'Which embedding provider generated this vector (e.g. nomic-embed-text, or an API provider). '
    'Kept so mixed-provider history is auditable if the default provider changes later.';

-- Index for cosine similarity search (matches PRD 4.1 decision: pgvector cosine similarity).
create index if not exists vault_vectors_embedding_cosine_idx
    on vault_vectors
    using ivfflat (embedding vector_cosine_ops)
    with (lists = 100);

-- RLS: enabled with NO policies defined here. This table is accessed exclusively via the
-- backend's service-role key (bypasses RLS by design), never via the anon/authenticated
-- client roles used by apps/web. This mirrors the login_throttle table pattern from Pilar 1.
alter table vault_vectors enable row level security;

-- Trigger to keep updated_at current on re-embedding (e.g. if an entry's category changes).
create or replace function set_vault_vectors_updated_at()
returns trigger as $$
begin
    new.updated_at = now();
    return new;
end;
$$ language plpgsql;

drop trigger if exists trg_vault_vectors_updated_at on vault_vectors;
create trigger trg_vault_vectors_updated_at
    before update on vault_vectors
    for each row
    execute function set_vault_vectors_updated_at();