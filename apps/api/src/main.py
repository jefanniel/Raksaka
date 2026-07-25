"""
Raksaka API entry point.

Phase 1 goal: the project must run and expose a health check. No business
logic lives here yet, see docs/prd/PRD_Resafe_Vault_Engine.md for the full
architecture and docs/adr/ for why things are structured this way.
"""

from fastapi import FastAPI

from src.auth.routes import router as auth_router
from src.core.config import get_settings
from src.vault.routes import router as vault_router

app = FastAPI(
    title="Raksaka Vault Engine",
    description="Zero-knowledge credential vault engine. Backend stores ciphertext only.",
    version="0.1.0",
)

app.include_router(auth_router)
app.include_router(vault_router)


@app.get("/health")
def health_check() -> dict:
    """
    Liveness/readiness probe.

    Phase 1: just confirms the API process is up and settings load correctly.
    Phase 2 will extend this to also check Supabase/pgvector connectivity and
    return AI_UNAVAILABLE per the fail-safe design in the PRD, section 4.2.
    """
    settings = get_settings()
    return {
        "status": "ok",
        "environment": settings.environment,
    }
