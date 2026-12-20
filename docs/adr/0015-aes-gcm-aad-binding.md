# ADR 0015: AES-GCM Additional Authenticated Data (AAD) Binding (Payload & Key Wrap v2)

**Status:** Accepted

## Context

In v1, neither per-entry AES-256-GCM encryption (`encrypted_payload`) nor envelope key wrapping (`wrapped_vault_key`) passed `additionalData` (AAD). While confidentiality was preserved, a compromised or malicious backend could:

- Swap `encrypted_payload` blobs between two entries belonging to the same user without triggering an authentication failure.
- Swap `wrapped_vault_key` blobs between accounts or pair an old wrapped key with a mutated salt without cryptographic binding.
- Alter the unauthenticated version byte in `encrypted_payload`.

## Decision

Introduce version `2` formats with explicit AES-GCM AAD binding, while keeping v1 readable for backward compatibility:

1. **Vault entry payload v2 (`[0x02][12-byte IV][ciphertext+16-byte tag]`):**
   - Client generates the entry UUID (`crypto.randomUUID()`) before encrypting and sends it in `POST /vault/entries`.
   - `additionalData = UTF8("raksaka:entry:v2:" + userId + ":" + entryId)`.
   - Decryption verifies AAD for v2 payloads and still reads legacy v1 payloads without AAD.
2. **Wrapped vault key v2 (`[0x02][12-byte IV][48-byte wrappedKey+tag]`, 61 bytes):**
   - `additionalData = UTF8("raksaka:vault-key:v2:" + normalizedEmail + ":" + kdfSalt)`.
   - Unwrapping detects v2 (61 bytes starting with `0x02`) vs legacy v1 (60 bytes, no version byte).
   - Password rotation always unwraps the existing version and re-wraps as v2 using the new salt.

## Consequences

- (+) Ciphertext swapping across entries or accounts is now cryptographically detected by AES-GCM tag verification.
- (+) Existing v1 accounts and entries continue to unlock and decrypt without forcing an immediate offline migration.
- (+) Rotating a user's Master Password automatically upgrades their `wrapped_vault_key` to v2.
- (-) Clients creating new entries must supply a UUID when generating v2 AAD (already handled in `vault-client.ts`).
