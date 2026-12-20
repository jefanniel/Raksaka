# PRD: Zero Knowledge Credential Vault Engine
**Version:** 1.0 Final. **Status:** Locked for engineering handoff. **Date:** July 20, 2026

---

## 1. Vision and Problem Statement

A core backend engine for digital credential and identity management that combines absolute cryptographic security with an AI Agent acting as a data logistics coordinator. Three core principles: **Secure, Fast, Easy**, with an explicit priority order: if these three conflict, **Secure always wins**.

Solution: an API first, stateless engine (FastAPI plus Supabase/PostgreSQL) that strictly separates the **Main Vault** (deterministic database, storing ciphertext only) from the **Logistics Assistant** (probabilistic AI, returning only UUID references, with no write access and never seeing plaintext).

---

## 2. Three Pillar Architecture

| Pillar | Function | Nature |
|---|---|---|
| **1. Cryptographic Gate** | All encryption and decryption happens client side. The backend only stores ciphertext. | Deterministic |
| **2. Contextual Router (AI Agent)** | Matches user prompts to obfuscated metadata, returns candidate UUIDs. Never writes to the database. | Probabilistic |
| **3. Multi Platform Distributor** | Exports credentials as an encrypted PDF, uploaded to a third party platform (Google Drive). | Deterministic |

---

## 3. Pillar 1: Cryptographic Gate

### 3.1 Key Derivation Flow

```
Master Password + kdf_salt
        |  Argon2id (WASM, run in an isolated Web Worker)
        v
     Root Key
        |  HKDF (domain separation, two different info strings)
        +--> Auth Hash        -> sent to server -> re-hashed (bcrypt) before storage
        +--> Encryption Key (KEK) -> never leaves the client
```

### 3.2 Envelope Encryption (Two Tier Key)

- When an account is created, the client generates a random, strong **Vault Key (DEK)**. This is what actually encrypts each credential.
- The Vault Key is encrypted by the KEK and stored as `wrapped_vault_key` on the server.
- **Password rotation:** only the Vault Key needs to be decrypted and re-encrypted with the new KEK. The vault contents (hundreds of entries) are left untouched.

### 3.3 Encrypted Payload Format

A single structured blob per entry (not separate columns):
```
[ 1 byte version ][ 12 byte IV ][ ciphertext ][ 16 byte AuthTag ]
```
AES-256-GCM. A new IV is generated on every encryption. Another device reconstructs the Master Key from the same `salt`, then unpacks the payload using the IV that traveled with it (the IV is public, not secret).

### 3.4 Memory Isolation and XSS Mitigation

- Argon2id runs via WASM in an isolated **Web Worker** (not the native Web Crypto API, worth noting explicitly since `SubtleCrypto` does not support Argon2id).
- Once the raw key material is imported into a `CryptoKey` with `extractable: false`, the raw `Uint8Array` buffer must be zeroed out (`buffer.fill(0)`) immediately.
- **Defense in depth v1:** strict CSP (blocking `unsafe-inline`, whitelisting script sources) plus the Trusted Types API.
- **Phase 2 backlog:** isolating crypto computation in a cross origin iframe or subdomain (not `sandbox="allow-scripts allow-same-origin"` on the same origin, since this combination can technically weaken its own isolation).
- Note: a non-extractable `CryptoKey` prevents key *extraction*, but does not prevent active XSS from calling `.decrypt()` directly during a live session. This is why CSP remains mandatory as an independent layer.

### 3.5 Authentication and Anti Brute Force

- The Auth Hash from the client is **re-hashed server side** (bcrypt) before storage, preventing direct replay if the database leaks.
- Rate limiting: a maximum of 5 failed attempts before lockout with exponential backoff.
- The `salt` retrieval endpoint (multi device login) is **timing safe**: if an email is not found, the server still runs a dummy Argon2id computation with **identical** cost parameters to the real path (not a SHA-256 shortcut), then responds with a generic message, preventing user enumeration via timing attack.

---

## 4. Pillar 2: Contextual Router (AI Agent)

### 4.1 Architectural Decision: Embedding Based, Not Generative LLM

Similarity search uses `pgvector` (cosine similarity) rather than a generative LLM per query. This is more deterministic, cheaper, easier to test, and does not depend on the non-determinism of a third party model.

### 4.2 Availability Fail Safe

If the embedding API is down, the endpoint returns an `AI_UNAVAILABLE` flag and the client automatically falls back to a manual category browse UI (functional but not as fast as usual, a conscious trade off to avoid failing closed entirely).

### 4.3 Confidence Threshold Logic (3 Paths)

| Score condition | Behavior |
|---|---|
| Top score **< 0.5** | **No confident match.** Direct the user to manual category browse. Do not force irrelevant results. |
| **0.5 to 0.85**, or scores close together (ambiguous) | Return the **top 3 candidates** for the user to pick manually. |
| **>= 0.85** with a clear gap to rank 2 | Return a **single UUID**. |

> Implementation note: 0.85 and 0.5 are initial hypotheses. They must be recalibrated from real score histograms in staging before being treated as final. This should be data driven, not a hardcoded assumption.

### 4.4 Human in the Loop (HITL): Mandatory, No Exceptions

Principle: **the AI Agent is a proposal engine, not a decision engine.** Every path (single UUID or top 3) converges into one point: a client side confirmation UI (for example "Did you mean: BCA?") before decryption is shown or used. There is no auto-fill or auto-export without explicit confirmation.

### 4.5 Logging Policy

- **Zero prompt logging:** the raw prompt text is dropped from FastAPI's memory immediately after being converted into an embedding vector. No log file, database entry, or telemetry stores that text.
- **Anti prompt injection within a user's own scope:** all input is strictly validated via structured Pydantic schemas. No freeform text is passed raw into the vector engine.

---

## 5. Pillar 3: Multi Platform Distributor (Export)

### 5.1 Core Principle

Once data is rendered into a human readable PDF, it permanently exits the zero knowledge guarantee. This is not a bug that can be patched, it is a trade off that must be communicated explicitly to the user (informed consent), not hidden behind terminology like "client side rendering".

### 5.2 User Flow

1. **User clicks "Export"**
2. **Point of no return modal:** the screen dims, a single high contrast warning appears ("This file will become plain text if its password is shared..."), and the user must type `I UNDERSTAND` (not a checkbox) to proceed.
3. **Generate a random PDF password**, not the Master Password. Shown **once** on screen with a copy button, right before rendering starts. No delivery via SMS or email (avoiding a new attack surface channel). If the user forgets it, they must export again.
4. **Render the PDF client side** (plaintext temporarily exists in browser memory, vulnerability window #1).
5. **Encrypt the PDF with AES-256** (not legacy RC4/128-bit) using the random password from step 3. A date watermark is stamped in the header/footer of every page ("Exported: [date], data may be outdated") to mitigate "ghost credentials" (a password rotated at the original service is not reflected in an old PDF).
6. **Request an OAuth token** scoped to `drive.file` **only** (not full `drive` access), vulnerability window #2, and the token has a very short lifetime.
7. **Upload the encrypted PDF** to Google Drive.
8. **Flush the token and password from memory** immediately after the upload completes.

### 5.3 Strict Manual Retry

If the upload fails partway through (network drop, expired token), there is **no silent smart retry**. State is fully flushed and the user restarts from step 1 (including retyping `I UNDERSTAND`). Reason: a smart retry would require holding the plaintext buffer or the OAuth token in memory longer than necessary, breaking the atomic operation principle.

### 5.4 Documented Vulnerability Windows (Cannot Be Eliminated, Only Narrowed)

| # | Window | Residual Risk |
|---|---|---|
| 1 | PDF password sitting in the OS clipboard after copying | Other apps on the same device can read the clipboard until it is overwritten |
| 2 | Plaintext assembled in memory during PDF rendering | A malicious browser extension with broad permissions could potentially read DOM/memory during this window |
| 3 | OAuth token active between request and flush | Active XSS during this window could potentially use the token (blast radius limited by the `drive.file` scope) |

---

## 6. Database Schema (Final)

> **Sync note (ADR 0005, 0006, 0012–0015):** The original draft table below has been updated to reflect accepted ADRs: `profiles.auth_hash_hashed` was dropped (delegated to GoTrue), `vault_keys.user_vector_salt` was rejected (ADR 0003), `vault_vectors` was replaced by `VECTOR(768)` embeddings on `categories` (ADR 0006, ADR 0014), and direct PostgREST access for `anon`/`authenticated` is revoked (ADR 0013).

| Table | Key Columns | Notes |
|---|---|---|
| `profiles` | `id`, `email`, `kdf_salt`, `kdf_params` | Auth Hash bcrypt lives in Supabase `auth.users` (ADR 0005) |
| `vault_keys` | `user_id` (PK/FK), `wrapped_vault_key`, `key_version`, `rotated_at` | Envelope key material (v2 AAD per ADR 0015) |
| `categories` | `id`, `label`, `description`, `embedding VECTOR(768)` | Fixed taxonomy + category-level embeddings (ADR 0006, ADR 0014) |
| `vault_entries` | `id`, `user_id`, `category_id`, `encrypted_payload` (single blob), `created_at`, `updated_at` | No separate IV column; v2 AAD binds `user_id` + `entry_id` (ADR 0015) |
| `login_throttle` | `email` (PK), `failed_count`, `last_attempt_at` | Progressive login delay throttling (ADR 0012) |
| `export_nonces` | `nonce` (PK), `user_id`, `entry_ids` (jsonb), `expires_at`, `used` | Anti replay for export sessions (ADR 0008) |
| `access_audit_log` | `log_id`, `user_id`, `entry_id`, `action`, `export_nonce`, `created_at` | Uppercase `CHECK` enum (`RETRIEVE`, `EXPORT`, `ROTATE_PASSWORD`, `UPDATE`, `DELETE`) |

Access control: RLS is enabled on all tables with direct `anon`/`authenticated` privileges revoked (ADR 0013). All access goes through FastAPI (`service_role` + explicit `user_id` predicates and `SECURITY DEFINER` RPCs).

---

## 7. API Contract (Endpoint Summary)

| Endpoint | Function | Security Notes |
|---|---|---|
| `POST /auth/register` | Registration, stores `kdf_salt`, `kdf_params`, `wrapped_vault_key` | Enforces KDF minimum floors; per-IP rate limited |
| `POST /auth/salt` | Fetches the salt + `kdf_params` for multi device login | Returns HTTP 200 with deterministic HMAC fake salt for unknown emails (ADR 0012) |
| `POST /auth/login` | Verifies Auth Hash, issues session tokens | Progressive delay + per-IP rate limited (ADR 0012) |
| `POST /auth/refresh` | Refreshes Supabase access/refresh token pair | Per-IP rate limited |
| `POST /auth/rotate-password` | Verifies current Auth Hash, rotates salt + wrapped key + password | Atomic envelope RPC + global sign-out |
| `GET /categories` | Lists fixed taxonomy categories | Auth required |
| `GET /vault/keys` | Fetches caller's `wrapped_vault_key` | Auth required, scoped by `user_id` |
| `POST /vault/entries` | Creates encrypted entry (accepts client-generated UUID for v2 AAD) | No embedding provider dependency (ADR 0014) |
| `GET /vault/entries` | Manual browse fallback (lists all owned entries unranked) | Independent of AI availability (ADR 0007) |
| `POST /vault/query` | Input `{prompt}`, returns `{candidates, confidence, ai_unavailable}` | Never returns ciphertext, preserving HITL at the API level (ADR 0004) |
| `GET /vault/retrieve/{uuid}` | Exchanges a UUID (after user confirmation) for `encrypted_payload` | Atomically logs `RETRIEVE` to `access_audit_log` |
| `PATCH /vault/entries/{uuid}` | Updates an entry's category and re-encrypted payload | Atomically logs `UPDATE` to `access_audit_log` |
| `DELETE /vault/entries/{uuid}` | Deletes an owned entry permanently | Atomically logs `DELETE` to `access_audit_log` before deletion |
| `POST /export/request-nonce` | Generates a 2-minute single-use nonce for an export batch | Validates ownership of all `entry_ids` (ADR 0008) |
| `POST /export/retrieve-batch` | Atomically claims nonce and returns batch ciphertexts | Writes `EXPORT` audit rows atomically (ADR 0008) |
| `GET /health` | Checks Supabase and embedding provider connectivity | Returns `status: "ok" \| "degraded"`, `db_ok`, `ai_unavailable` |

---

## 8. Risk Matrix and Residual Risks

### 8.1 Mitigated Risks

- **AI server API leak:** obfuscated metadata (fixed categories, not real service names).
- **AI hallucination / race condition:** no AI write access, HITL enforced via the `/query` and `/retrieve` split.
- **Prompt injection (cross user):** strict RLS scoping before any data enters the AI's context.
- **Prompt injection (within a user's own scope):** structured Pydantic validation, no raw freeform text reaches the model.
- **Third party decryption (platform leakage):** client side rendering, a random password per file, and minimal OAuth scope.

### 8.2 Knowingly Accepted Residual Risk

**Metadata Reconstruction Risk (Structural Analysis / Model Inversion)**

> *Risk Statement:* The system uses `pgvector` for semantic search, storing categorical metadata in vector form. In the event of a full database dump or service role key compromise, an adversary could perform structural analysis or dictionary based model inversion against the `vault_vectors` table to reconstruct the user's category taxonomy.
>
> *Acceptance:* This risk is **explicitly accepted as a residual risk**. Current technical limitations around homomorphic encryption or fully private semantic search make it impossible to fully eliminate this vulnerability while preserving the desired performance and UX characteristics. A "vector salting" approach was considered but rejected, since a salt stored in the same database offers no real protection against a full compromise threat model, and the relational structure between vectors can still be analyzed even if individual vector contents are unknown.
>
> *Mitigation Strategy:*
> - **Access Control:** `vault_vectors` is restricted to backend only access (RLS plus internal service role scope). Direct client side queries are prohibited.
> - **Operational Monitoring:** `access_audit_log` is strictly audited. Anomalous "bulk read" patterns on the vector store trigger immediate security alerts, treating the vector store as a high sensitivity infrastructure asset.
> - **Defense in Depth:** reliance on Supabase's encryption at rest and infrastructure hardening as the primary barrier against physical/disk level compromise.

---

## 9. Maturity Score per Pillar (Status at PRD Lock)

| Pillar | Score | Notes |
|---|---|---|
| Cryptography (KDF, Envelope, Memory Hygiene) | ~85% | The remaining 15% is purely implementation discipline |
| AI Agent (Threshold, Fallback, HITL, Logging) | ~70% | The remaining 30% depends on calibrating threshold numbers from staging data |
| Multi Platform Distributor (Export) | ~65% | An inherent zero knowledge trade off, vulnerability windows are documented |
| DB Schema and API Contract | ~75% | The metadata reconstruction residual risk is accepted and documented |

## 10. Phase 2 Backlog (Hardening)

- Isolate the crypto module via a cross origin iframe or separate subdomain (replacing CSP plus Trusted Types alone).
- Further research into searchable or homomorphic encryption for `vault_vectors` if the threat model evolves.
- An emergency access / recovery kit mechanism that remains zero knowledge compliant (given that forgetting the Master Password currently means the data cannot be recovered).
- A reminder/expiry mechanism for exported files, addressing "ghost credentials" more actively than a passive watermark alone.