"""
Vault routes: /vault/query, /vault/retrieve/{uuid}

Not implemented yet.

Design reference: ADR 0004, PRD section 7.

Critical constraint: /vault/query must NEVER return encrypted_payload, only
{uuid, category_label}. Ciphertext is only returned by /vault/retrieve,
after the client has confirmed the UUID via the HITL confirmation UI.
Every call to /vault/retrieve must be logged to access_audit_log.

Phase 1 note: without ai_router implemented yet, /vault/query in Phase 1 can
simply list all of the user's entries with their category labels (manual
browse), matching the AI_UNAVAILABLE fallback UX described in PRD section 4.2.
The AI-assisted matching path is added in Phase 2 without changing this
endpoint's response shape.
"""

from fastapi import APIRouter

router = APIRouter(prefix="/vault", tags=["vault"])

# Routes intentionally not defined yet, this module is a Phase 1 placeholder.
