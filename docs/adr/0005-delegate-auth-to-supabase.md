# ADR 0005: Delegate Password Verification to Supabase Auth

**Status:** Accepted

## Context
The original design had the backend re-hash the client-derived Auth Hash (bcrypt) and store it in `profiles.auth_hash_hashed`, verifying it manually on login. Supabase Auth (GoTrue) already provides this exact capability: it accepts a "password" at registration, hashes it internally, and verifies it on login, alongside session/JWT management and `auth.uid()` integration with RLS.

## Decision
Use Supabase Auth's built in email/password flow, but the value passed as "password" is the client-derived Auth Hash (from Argon2id plus HKDF), never the user's actual Master Password. GoTrue's own bcrypt hashing of this value satisfies the server side re-hash requirement without custom backend code.

Consequently, `profiles.auth_hash_hashed` is dropped. `auth.users` (managed by Supabase) becomes the single source of truth for credential verification.

`profiles.kdf_salt` and `profiles.kdf_params` remain in our own table, since Supabase Auth has no concept of a client side KDF salt. The `/auth/salt` endpoint is still custom built for this reason.

## Consequences
- (+) No custom bcrypt verification code to write or maintain.
- (+) No duplicate, potentially drifting copy of the credential verifier.
- (+) Session/JWT handling and RLS integration come for free.
- (-) Coupling to Supabase Auth's session model. Migrating away from Supabase later would require rebuilding this layer.
- (-) Rate limiting and lockout behavior on login now depend on Supabase Auth's configuration, which must be checked against the 5-attempt exponential backoff requirement in the PRD rather than assumed.
