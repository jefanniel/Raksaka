# Raksaka API

FastAPI backend. Stores ciphertext only, never plaintext credentials, per
docs/prd/PRD_Resafe_Vault_Engine.md.

## Status
Phase 1 in progress: auth and vault store/retrieve, no AI yet.

## Local setup

```bash
python -m venv .venv
source .venv/bin/activate  # on Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env       # then fill in your Supabase project values
uvicorn src.main:app --reload
```

Visit http://127.0.0.1:8000/health, it should return `{"status": "ok", ...}`.

## Run tests

```bash
pytest
```

## Structure

- `src/core`: settings, shared config
- `src/auth`: /auth/register, /auth/salt, /auth/login (placeholder)
- `src/vault`: /vault/query, /vault/retrieve (placeholder)
- `src/ai_router`: Phase 2, not started, see README inside
- `src/export`: Phase 3, not started, see README inside
