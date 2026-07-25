# ADR 0001: Envelope Encryption (DEK/KEK) for Key Rotation

**Status:** Accepted

## Context
If the Master Key derived from the KDF is used directly to encrypt every credential, changing the Master Password would require downloading, decrypting, and re-encrypting every single entry in the vault. For a user with hundreds of credentials, this is a heavy operation and prone to partial failure mid-process (data corruption risk).

## Decision
Use a two-tier key structure:
- **KEK (Key Encryption Key):** derived from the Master Password via Argon2id and HKDF. It never encrypts data directly.
- **DEK / Vault Key:** a strong random key that actually encrypts each credential. It is stored server side as `wrapped_vault_key` (encrypted by the KEK).

Password rotation only requires decrypting and re-encrypting the Vault Key (one small operation), not the entire vault contents.

## Consequences
- (+) Password change becomes an O(1) operation instead of O(n) relative to the number of credentials.
- (+) Opens the door for future multi-key-share or emergency access features without touching existing data.
- (-) Adds one extra table (`vault_keys`) and one unwrap step in the client decryption flow.