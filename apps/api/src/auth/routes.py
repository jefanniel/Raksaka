"""
Auth routes: /auth/register, /auth/salt, /auth/login

Not implemented yet. Target: Phase 1.

Design reference: PRD section 3.5, ADR 0001.

Key points to implement here later:
- /auth/register: stores kdf_salt and delegates password creation to
  Supabase Auth, passing the client-derived Auth Hash as the "password"
  (Supabase Auth's own bcrypt hashing satisfies the re-hash requirement).
- /auth/salt: must be timing-safe. If the email is not found, still run a
  dummy Argon2id computation with identical cost parameters before
  responding, to prevent user enumeration via timing attack.
- /auth/login: delegates to Supabase Auth, do not implement custom password
  verification here.
"""

from fastapi import APIRouter

router = APIRouter(prefix="/auth", tags=["auth"])

# Routes intentionally not defined yet, this module is a Phase 1 placeholder.
