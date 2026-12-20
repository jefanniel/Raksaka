# Raksaka API

FastAPI backend for the Raksaka zero-knowledge credential vault engine.
Stores ciphertext only; never receives plaintext credentials or the Master Password.
See `docs/prd/Raksaka.md` and `docs/adr/` for architectural decisions.

## Status

- **Pillar 1 (Cryptographic Gate):** Complete (Trusted Types remains backlog on Turbopack). Includes KDF floor validation, HMAC fake salts on `/auth/salt`, progressive login delay + per-IP rate limiting (ADR 0012), verified atomic password rotation, and PostgREST lockdown behind backend/RPCs (ADR 0013).
- **Pillar 2 (Contextual Router / AI Agent):** Complete. Category-level 768-dim embeddings on `categories` (ADR 0006, ADR 0014), Ollama `/api/embed` with `nomic-embed-text` task prefixes, 3-tier confidence threshold, `AI_UNAVAILABLE` fail-safe, and zero prompt logging.
- **Pillar 3 (Multi-Platform Distributor / Export):** Complete. Single-use atomic nonce issuance and batch ciphertext retrieval (`POST /export/request-nonce`, `POST /export/retrieve-batch`, ADR 0008).

## Local setup

```bash
python -m venv .venv
source .venv/bin/activate  # on Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env
uvicorn src.main:app
```

Visit `http://127.0.0.1:8000/health` to check API, database, and embedding provider status.

### Local embedding provider (Ollama)

```bash
ollama pull nomic-embed-text
ollama serve
```

If an older GPU hits a CUDA PTX error, force CPU inference:

```bash
export OLLAMA_LLM_LIBRARY=cpu
ollama serve
```

### Environment variables

All variables use the `RAKSAKA_` prefix (see `.env.example` and `src/core/config.py`):

- `RAKSAKA_ENVIRONMENT` (`development` / `staging` / `production`)
- `RAKSAKA_SUPABASE_URL`, `RAKSAKA_SUPABASE_ANON_KEY`, `RAKSAKA_SUPABASE_SERVICE_ROLE_KEY`
- `RAKSAKA_SALT_HMAC_SECRET` (required outside `development`)
- `RAKSAKA_CORS_ORIGINS` (JSON array, e.g. `["http://localhost:3000"]`)
- `RAKSAKA_EMBEDDING_PROVIDER` (`nomic-local` or `api`)
- `RAKSAKA_OLLAMA_BASE_URL`, `RAKSAKA_OLLAMA_MODEL_NAME`
- `RAKSAKA_EMBEDDING_API_BASE_URL`, `RAKSAKA_EMBEDDING_API_KEY`, `RAKSAKA_EMBEDDING_API_MODEL_NAME` (only when `embedding_provider=api`)

## Run tests

```bash
pytest -v
```

## Structure

- `src/core`: config, auth dependency, per-IP rate limiter, Supabase client factory
- `src/auth`: `/auth/register`, `/auth/salt`, `/auth/login`, `/auth/refresh`, `/auth/rotate-password`
- `src/categories`: `/categories` (fixed taxonomy)
- `src/vault`: `/vault/entries` (POST/GET), `/vault/entries/{entry_id}` (PATCH/DELETE), `/vault/query`, `/vault/retrieve/{entry_id}`, `/vault/keys`
- `src/ai_router`: pluggable embedding providers and category-level similarity routing
- `src/export`: `/export/request-nonce`, `/export/retrieve-batch`
