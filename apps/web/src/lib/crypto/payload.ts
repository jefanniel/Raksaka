/**
 * Per-Entry Payload Encryption (PRD section 3.3, ADR 0015)
 *
 * Formats:
 * - v1 (legacy read-only): [ 0x01 ][ 12-byte IV ][ ciphertext ][ 16-byte AuthTag ] (no AAD)
 * - v2 (current write):    [ 0x02 ][ 12-byte IV ][ ciphertext ][ 16-byte AuthTag ]
 *   with AES-GCM Additional Authenticated Data (AAD):
 *     `raksaka:entry:v2:${userId}:${entryId}`
 *
 * Binding ciphertext to user_id and entry_id prevents a compromised server
 * from swapping ciphertext blobs between entries or accounts undetected.
 */

const PAYLOAD_VERSION_V1 = 1;
const PAYLOAD_VERSION_V2 = 2;
const IV_LENGTH_BYTES = 12;

export type EntryAadContext = {
    userId: string;
    entryId: string;
};

function encodeEntryAadV2(context: EntryAadContext): Uint8Array<ArrayBuffer> {
    const encoded = new TextEncoder().encode(
        `raksaka:entry:v2:${context.userId}:${context.entryId}`,
    );
    const out = new Uint8Array(new ArrayBuffer(encoded.byteLength));
    out.set(encoded);
    return out;
}

function bytesToBase64(bytes: Uint8Array): string {
    let binary = '';
    for (const b of bytes) {
        binary += String.fromCharCode(b);
    }
    return btoa(binary);
}

function base64ToBytes(base64: string): Uint8Array<ArrayBuffer> {
    const binary = atob(base64);
    const bytes = new Uint8Array(new ArrayBuffer(binary.length));
    for (let i = 0; i < binary.length; i++) {
        bytes[i] = binary.charCodeAt(i);
    }
    return bytes;
}

/**
 * Encrypts a plaintext credential entry using payload format v2 with AAD
 * bound to { userId, entryId }.
 */
export async function encryptEntry(
    vaultKey: CryptoKey,
    plaintext: string,
    aadContext: EntryAadContext,
): Promise<string> {
    const iv = crypto.getRandomValues(new Uint8Array(new ArrayBuffer(IV_LENGTH_BYTES)));
    const encoded = new TextEncoder().encode(plaintext);
    const additionalData = encodeEntryAadV2(aadContext);

    const ciphertextWithTag = await crypto.subtle.encrypt(
        { name: 'AES-GCM', iv, additionalData },
        vaultKey,
        encoded,
    );

    const blob = new Uint8Array(1 + iv.length + ciphertextWithTag.byteLength);
    blob[0] = PAYLOAD_VERSION_V2;
    blob.set(iv, 1);
    blob.set(new Uint8Array(ciphertextWithTag), 1 + iv.length);

    return bytesToBase64(blob);
}

/**
 * Decrypts a payload blob back into plaintext.
 * - v2 requires `aadContext` and enforces AES-GCM AAD verification.
 * - v1 remains readable for backward compatibility with pre-ADR-0015 entries.
 */
export async function decryptEntry(
    vaultKey: CryptoKey,
    payloadBase64: string,
    aadContext?: EntryAadContext,
): Promise<string> {
    const blob = base64ToBytes(payloadBase64);
    if (blob.length < 1 + IV_LENGTH_BYTES + 16) {
        throw new Error('Invalid encrypted payload length.');
    }

    const version = blob[0];
    const iv = blob.slice(1, 1 + IV_LENGTH_BYTES);
    const ciphertextWithTag = blob.slice(1 + IV_LENGTH_BYTES);

    let algorithm: AesGcmParams;
    if (version === PAYLOAD_VERSION_V2) {
        if (!aadContext) {
            throw new Error('AAD context (userId, entryId) is required for v2 payloads.');
        }
        algorithm = { name: 'AES-GCM', iv, additionalData: encodeEntryAadV2(aadContext) };
    } else if (version === PAYLOAD_VERSION_V1) {
        algorithm = { name: 'AES-GCM', iv };
    } else {
        throw new Error(`Unsupported payload version: ${version}`);
    }

    const decrypted = await crypto.subtle.decrypt(algorithm, vaultKey, ciphertextWithTag);
    return new TextDecoder().decode(decrypted);
}
