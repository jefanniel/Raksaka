# Raksaka API

FastAPI backend. Stores ciphertext only, never plaintext credentials, per
docs/prd/Raksaka.md.

## Status
Pilar 1 (Cryptographic Gate) complete except Trusted Types, blocked on
Turbopack tooling (see docs/adr and RAKSAKA_SESSION_CONTEXT.md for details).

Pilar 2 (Contextual Router / AI Agent) complete: embedding-based semantic
search over vault entries, pluggable embedding provider (self-hosted
nomic-embed-text via Ollama by default, optional API provider), 3-tier
confidence threshold, AI_UNAVAILABLE fail-safe, zero prompt logging. See
docs/adr/0006 and 0007 for the key architectural decisions.

Pilar 3 (Multi-Platform Distributor / Export) not started, `src/export/` is
an empty placeholder.

## Local setup

```bash
python -m venv .venv
source .venv/bin/activate  # on Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env
uvicorn src.main:app
```

Note: do not use `--reload` on Windows, it hangs indefinitely on certain
blocking Supabase admin calls. See LOCAL_DEV_NOTES.md.

Visit http://127.0.0.1:8000/health, it should return `{"status": "ok", ...}`.

### Pilar 2 additional setup: local embedding provider

The default embedding provider is `nomic-embed-text` served locally via
[Ollama](https://ollama.com). Install Ollama, then:

```bash
ollama pull nomic-embed-text
ollama serve
```

If you have an older or lower-end NVIDIA GPU, Ollama's CUDA backend may
crash on embedding requests (`CUDA error: the provided PTX was compiled
with an unsupported toolchain`). If so, force CPU inference:

```bash
export OLLAMA_LLM_LIBRARY=cpu
ollama serve
```

See LOCAL_DEV_NOTES.md for details. `nomic-embed-text` is small enough that
CPU inference is fast enough for local development.

Required `.env` variables for Pilar 2 (all prefixed `RAKSAKA_`, see
`src/core/config.py`):

```
RAKSAKA_EMBEDDING_PROVIDER=nomic-local
RAKSAKA_OLLAMA_BASE_URL=http://localhost:11434
RAKSAKA_OLLAMA_MODEL_NAME=nomic-embed-text
```

## Run tests

```bash
pytest
```

## Structure

- `src/core`: settings, shared config
- `src/auth`: /auth/register, /auth/salt, /auth/login, /auth/rotate-password
- `src/categories`: /categories (fixed taxonomy, read-only)
- `src/vault`: /vault/entries (create, POST; browse, GET), /vault/query
  (semantic search, POST), /vault/retrieve/{id}, /vault/keys
- `src/ai_router`: Pilar 2, complete. Pluggable embedding providers
  (`providers/`), similarity search and confidence threshold logic
  (`service.py`). See docs/adr/0006 and 0007.
- `src/export`: Pilar 3, not started