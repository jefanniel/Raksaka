/**
 * Envelope Encryption (Vault Key / DEK)
 *
 * Two-tier key structure (PRD section 3.2):
 * - Vault Key (DEK): a random AES-256-GCM key generated once per account.
 *   This is the key that actually encrypts every credential entry.
 * - KEK (from hkdf.ts): wraps (encrypts) the Vault Key for storage on the
 *   server as `wrapped_vault_key`.
 *
 * Why this indirection instead of encrypting entries directly with the KEK?
 * - Password rotation only needs to unwrap + re-wrap the Vault Key with a
 *   new KEK. The vault contents (potentially hundreds of entries) are never
 *   touched or re-encrypted.
 *
 * Wrap format sent to / read from the server:
 *   { wrappedKeyHex, ivHex }
 * The IV is public by construction (AES-GCM IVs are not secret, see PRD
 * section 3.3), so it is fine to store and transmit alongside the ciphertext.
 */

function bytesToHex(bytes: Uint8Array): string {
    return Array.from(bytes)
        .map((b) => b.toString(16).padStart(2, '0'))
        .join('');
}

function hexToBytes(hex: string): Uint8Array {
    const bytes = new Uint8Array(hex.length / 2);
    for (let i = 0; i < bytes.length; i++) {
        bytes[i] = parseInt(hex.substring(i * 2, i * 2 + 2), 16);
    }
    return bytes;
}

/**
 * Generates a new Vault Key (DEK).
 *
 * extractable is true here on purpose: crypto.subtle.wrapKey requires the
 * key being wrapped to be extractable, since wrapping internally exports the
 * key material before encrypting it. This is only used at account-creation
 * time, immediately followed by wrapVaultKey(). It is not the long-lived
 * in-memory key used for day-to-day entry encryption, see unwrapVaultKey().
 */
export async function generateVaultKey(): Promise<CryptoKey> {
    return crypto.subtle.generateKey({ name: 'AES-GCM', length: 256 }, true, [
        'encrypt',
        'decrypt',
    ]);
}

/**
 * Wraps (encrypts) the Vault Key using the KEK. Produces what gets sent to
 * the server as `wrapped_vault_key`.
 */
export async function wrapVaultKey(
    vaultKey: CryptoKey,
    kek: CryptoKey,
): Promise<{ wrappedKeyHex: string; ivHex: string }> {
    const iv = crypto.getRandomValues(new Uint8Array(12)); // 96-bit IV, standard for AES-GCM

    const wrapped = await crypto.subtle.wrapKey('raw', vaultKey, kek, {
        name: 'AES-GCM',
        iv,
    });

    return {
        wrappedKeyHex: bytesToHex(new Uint8Array(wrapped)),
        ivHex: bytesToHex(iv),
    };
}

/**
 * Unwraps (decrypts) the Vault Key using the KEK. This is what runs on
 * every login / session start, using the `wrapped_vault_key` and its IV
 * fetched from the server.
 *
 * The resulting key defaults to extractable: false, since day-to-day usage
 * only needs it to encrypt/decrypt entries, never to be exported again. Set
 * extractable to true only for the specific case of password rotation,
 * where the Vault Key needs to be re-wrapped with a new KEK.
 */
export async function unwrapVaultKey(
    wrappedKeyHex: string,
    ivHex: string,
    kek: CryptoKey,
    extractable = false,
): Promise<CryptoKey> {
    const wrappedKeyBytes = hexToBytes(wrappedKeyHex);
    const iv = hexToBytes(ivHex);

    return crypto.subtle.unwrapKey(
        'raw',
        wrappedKeyBytes,
        kek,
        { name: 'AES-GCM', iv },
        { name: 'AES-GCM', length: 256 },
        extractable,
        ['encrypt', 'decrypt'],
    );
}

/**
 * Password rotation helper: unwraps the Vault Key with the old KEK, then
 * re-wraps it with the new KEK. Vault entries themselves are never touched.
 */
export async function rewrapVaultKey(
    wrappedKeyHex: string,
    ivHex: string,
    oldKek: CryptoKey,
    newKek: CryptoKey,
): Promise<{ wrappedKeyHex: string; ivHex: string }> {
    // extractable: true is required here because we immediately need to wrap
    // it again with the new KEK.
    const vaultKey = await unwrapVaultKey(wrappedKeyHex, ivHex, oldKek, true);
    return wrapVaultKey(vaultKey, newKek);
}

/**
 * The backend's `wrapped_vault_key` field is a single opaque string
 * (see RegisterRequest.wrapped_vault_key in the API), not a
 * { wrappedKeyHex, ivHex } pair. These helpers pack/unpack the two into one
 * base64 blob for that wire format:
 *
 *   [ 12-byte IV ][ wrapped key bytes ]
 *
 * This mirrors the approach used in payload.ts, but without a version byte
 * since this blob is not stored per-entry and is only ever produced/read by
 * this client codebase, not persisted long-term in a format that needs to
 * evolve independently.
 */
function hexToBytesLocal(hex: string): Uint8Array {
    const bytes = new Uint8Array(hex.length / 2);
    for (let i = 0; i < bytes.length; i++) {
        bytes[i] = parseInt(hex.substring(i * 2, i * 2 + 2), 16);
    }
    return bytes;
}

function bytesToBase64(bytes: Uint8Array): string {
    let binary = '';
    for (const b of bytes) {
        binary += String.fromCharCode(b);
    }
    return btoa(binary);
}

function base64ToBytes(base64: string): Uint8Array {
    const binary = atob(base64);
    const bytes = new Uint8Array(binary.length);
    for (let i = 0; i < binary.length; i++) {
        bytes[i] = binary.charCodeAt(i);
    }
    return bytes;
}

/**
 * Packs { wrappedKeyHex, ivHex } (the output of wrapVaultKey) into the
 * single base64 string sent to the backend as `wrapped_vault_key`.
 */
export function packWrappedVaultKey(wrappedKeyHex: string, ivHex: string): string {
    const iv = hexToBytesLocal(ivHex);
    const wrappedKeyBytes = hexToBytesLocal(wrappedKeyHex);

    const blob = new Uint8Array(iv.length + wrappedKeyBytes.length);
    blob.set(iv, 0);
    blob.set(wrappedKeyBytes, iv.length);

    return bytesToBase64(blob);
}

/**
 * Unpacks the base64 `wrapped_vault_key` string (as fetched from the
 * backend) back into { wrappedKeyHex, ivHex }, ready for unwrapVaultKey().
 */
export function unpackWrappedVaultKey(packedBase64: string): {
    wrappedKeyHex: string;
    ivHex: string;
} {
    const blob = base64ToBytes(packedBase64);
    const iv = blob.slice(0, 12);
    const wrappedKeyBytes = blob.slice(12);

    const bytesToHexLocal = (bytes: Uint8Array) =>
        Array.from(bytes)
            .map((b) => b.toString(16).padStart(2, '0'))
            .join('');

    return {
        ivHex: bytesToHexLocal(iv),
        wrappedKeyHex: bytesToHexLocal(wrappedKeyBytes),
    };
}