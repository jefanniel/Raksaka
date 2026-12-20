"""
Raksaka API entry point.

Zero-knowledge credential vault engine. Backend stores ciphertext only;
see docs/prd/Raksaka.md and docs/adr/ for architectural decisions.
"""

import httpx
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from src.auth.routes import router as auth_router
from src.categories.routes import router as categories_router
from src.core.config import get_settings
from src.core.supabase_client import get_service_role_client
from src.export.routes import router as export_router
from src.vault.routes import router as vault_router

settings = get_settings()

app = FastAPI(
    title="Raksaka",
    description="Zero-knowledge credential vault engine. Backend stores ciphertext only.",
    version="0.2.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth_router)
app.include_router(vault_router)
app.include_router(categories_router)
app.include_router(export_router)


def _check_database() -> bool:
    try:
        client = get_service_role_client()
        client.table("categories").select("id").limit(1).execute()
        return True
    except Exception:
        return False


def _check_ai_provider() -> bool:
    cfg = get_settings()
    if cfg.embedding_provider == "nomic-local":
        try:
            url = f"{cfg.ollama_base_url.rstrip('/')}/api/tags"
            response = httpx.get(url, timeout=2.0)
            return response.status_code < 500
        except Exception:
            return False
    return bool(
        cfg.embedding_api_base_url
        and cfg.embedding_api_key
        and cfg.embedding_api_model_name
    )


@app.get("/health")
def health_check() -> dict:
    """Readiness probe reporting database and embedding-provider status."""
    cfg = get_settings()
    db_ok = _check_database()
    ai_ok = _check_ai_provider()
    return {
        "status": "ok" if db_ok and ai_ok else "degraded",
        "environment": cfg.environment,
        "db_ok": db_ok,
        "ai_unavailable": not ai_ok,
    }
