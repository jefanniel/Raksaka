/**
 * Per-Entry Payload Encryption
 *
 * Encrypts a single credential entry using the Vault Key (DEK), producing
 * the exact blob format stored in `vault_entries.encrypted_payload`
 * (PRD section 3.3):
 *
 *   [ 1-byte version ][ 12-byte IV ][ ciphertext ][ 16-byte AuthTag ]
 *
 * This is stored as ONE base64 string in a `text` column, not separate
 * columns (PRD: no separate IV column). The backend never decodes or
 * inspects this blob, it is fully opaque to the server.
 *
 * Implementation note: SubtleCrypto's AES-GCM encrypt() already returns
 * ciphertext with the 16-byte auth tag appended at the end. That happens to
 * match the [ciphertext][AuthTag] tail of the format above exactly, so no
 * manual splitting/concatenation of the tag is needed, only version + IV
 * need to be prepended.
 */

const PAYLOAD_VERSION = 1;
const IV_LENGTH_BYTES = 12;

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
 * Encrypts a plaintext credential entry (typically a JSON string containing
 * fields like username/password/notes) with the Vault Key.
 *
 * Returns a single base64 string, ready to send as
 * `vault_entries.encrypted_payload`.
 */
export async function encryptEntry(vaultKey: CryptoKey, plaintext: string): Promise<string> {
    const iv = crypto.getRandomValues(new Uint8Array(IV_LENGTH_BYTES));
    const encoded = new TextEncoder().encode(plaintext);

    const ciphertextWithTag = await crypto.subtle.encrypt({ name: 'AES-GCM', iv }, vaultKey, encoded);

    const blob = new Uint8Array(1 + iv.length + ciphertextWithTag.byteLength);
    blob[0] = PAYLOAD_VERSION;
    blob.set(iv, 1);
    blob.set(new Uint8Array(ciphertextWithTag), 1 + iv.length);

    return bytesToBase64(blob);
}

/**
 * Decrypts a payload blob (as read from `vault_entries.encrypted_payload`)
 * back into plaintext.
 *
 * Throws if the version byte is unrecognized, or if AES-GCM authentication
 * fails (tampered or corrupted ciphertext, or wrong key).
 */
export async function decryptEntry(vaultKey: CryptoKey, payloadBase64: string): Promise<string> {
    const blob = base64ToBytes(payloadBase64);

    const version = blob[0];
    if (version !== PAYLOAD_VERSION) {
        throw new Error(`Unsupported payload version: ${version}`);
    }

    const iv = blob.slice(1, 1 + IV_LENGTH_BYTES);
    const ciphertextWithTag = blob.slice(1 + IV_LENGTH_BYTES);

    const decrypted = await crypto.subtle.decrypt(
        { name: 'AES-GCM', iv },
        vaultKey,
        ciphertextWithTag,
    );

    return new TextDecoder().decode(decrypted);
}