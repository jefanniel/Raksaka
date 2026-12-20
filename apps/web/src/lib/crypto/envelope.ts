/**
 * Envelope Encryption (Vault Key / DEK) — PRD section 3.2, ADR 0001, ADR 0015
 *
 * Wire formats stored in `vault_keys.wrapped_vault_key` (base64):
 * - v1 (legacy read-only, 60 bytes): [ 12-byte IV ][ 48-byte wrappedKey+tag ] (no AAD)
 * - v2 (current write, 61 bytes):    [ 0x02 ][ 12-byte IV ][ 48-byte wrappedKey+tag ]
 *   with AES-GCM AAD: `raksaka:vault-key:v2:${normalizedEmail}:${kdfSalt}`
 */

const WRAPPED_KEY_VERSION_V1 = 1;
const WRAPPED_KEY_VERSION_V2 = 2;
const IV_LENGTH_BYTES = 12;
const WRAPPED_KEY_BYTES = 48; // 32-byte AES-256 key + 16-byte GCM tag
const V1_BLOB_LENGTH = IV_LENGTH_BYTES + WRAPPED_KEY_BYTES; // 60 bytes
const V2_BLOB_LENGTH = 1 + IV_LENGTH_BYTES + WRAPPED_KEY_BYTES; // 61 bytes

export type KeyWrapAadContext = {
    email: string;
    kdfSalt: string;
};

export type WrappedVaultKeyParts = {
    version: 1 | 2;
    wrappedKeyHex: string;
    ivHex: string;
};

function encodeKeyWrapAadV2(context: KeyWrapAadContext): Uint8Array<ArrayBuffer> {
    const normalizedEmail = context.email.trim().toLowerCase();
    const encoded = new TextEncoder().encode(
        `raksaka:vault-key:v2:${normalizedEmail}:${context.kdfSalt}`,
    );
    const out = new Uint8Array(new ArrayBuffer(encoded.byteLength));
    out.set(encoded);
    return out;
}

function bytesToHex(bytes: Uint8Array): string {
    return Array.from(bytes)
        .map((b) => b.toString(16).padStart(2, '0'))
        .join('');
}

function hexToBytes(hex: string): Uint8Array<ArrayBuffer> {
    const bytes = new Uint8Array(new ArrayBuffer(hex.length / 2));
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

function base64ToBytes(base64: string): Uint8Array<ArrayBuffer> {
    const binary = atob(base64);
    const bytes = new Uint8Array(new ArrayBuffer(binary.length));
    for (let i = 0; i < binary.length; i++) {
        bytes[i] = binary.charCodeAt(i);
    }
    return bytes;
}

/**
 * Generates a new extractable Vault Key (DEK) for immediate wrapping at
 * account creation time.
 */
export async function generateVaultKey(): Promise<CryptoKey> {
    return crypto.subtle.generateKey({ name: 'AES-GCM', length: 256 }, true, [
        'encrypt',
        'decrypt',
    ]);
}

/**
 * Wraps the Vault Key using the KEK with v2 AAD bound to { email, kdfSalt }.
 */
export async function wrapVaultKey(
    vaultKey: CryptoKey,
    kek: CryptoKey,
    aadContext: KeyWrapAadContext,
): Promise<WrappedVaultKeyParts> {
    const iv = crypto.getRandomValues(new Uint8Array(new ArrayBuffer(IV_LENGTH_BYTES)));

    const wrapped = await crypto.subtle.wrapKey('raw', vaultKey, kek, {
        name: 'AES-GCM',
        iv,
        additionalData: encodeKeyWrapAadV2(aadContext),
    });

    return {
        version: WRAPPED_KEY_VERSION_V2,
        wrappedKeyHex: bytesToHex(new Uint8Array(wrapped)),
        ivHex: bytesToHex(iv),
    };
}

/**
 * Unwraps the Vault Key using the KEK. Supports both v2 (with AAD) and legacy
 * v1 (without AAD).
 */
export async function unwrapVaultKey(
    wrappedKeyHex: string,
    ivHex: string,
    kek: CryptoKey,
    options?: {
        version?: 1 | 2;
        aadContext?: KeyWrapAadContext;
        extractable?: boolean;
    },
): Promise<CryptoKey> {
    const version = options?.version ?? WRAPPED_KEY_VERSION_V1;
    const extractable = options?.extractable ?? false;
    const wrappedKeyBytes = hexToBytes(wrappedKeyHex);
    const iv = hexToBytes(ivHex);

    let algorithm: AesGcmParams;
    if (version === WRAPPED_KEY_VERSION_V2) {
        if (!options?.aadContext) {
            throw new Error('AAD context (email, kdfSalt) is required to unwrap a v2 vault key.');
        }
        algorithm = {
            name: 'AES-GCM',
            iv,
            additionalData: encodeKeyWrapAadV2(options.aadContext),
        };
    } else {
        algorithm = { name: 'AES-GCM', iv };
    }

    return crypto.subtle.unwrapKey(
        'raw',
        wrappedKeyBytes,
        kek,
        algorithm,
        { name: 'AES-GCM', length: 256 },
        extractable,
        ['encrypt', 'decrypt'],
    );
}

/**
 * Password rotation helper: unwraps with old KEK/version/AAD and re-wraps as
 * v2 with new KEK and new AAD.
 */
export async function rewrapVaultKey(
    wrapped: WrappedVaultKeyParts,
    oldKek: CryptoKey,
    oldAadContext: KeyWrapAadContext,
    newKek: CryptoKey,
    newAadContext: KeyWrapAadContext,
): Promise<WrappedVaultKeyParts> {
    const vaultKey = await unwrapVaultKey(wrapped.wrappedKeyHex, wrapped.ivHex, oldKek, {
        version: wrapped.version,
        aadContext: oldAadContext,
        extractable: true,
    });
    return wrapVaultKey(vaultKey, newKek, newAadContext);
}

/**
 * Packs a wrapped key (v2: [0x02][12B IV][48B wrappedKey]) into base64.
 */
export function packWrappedVaultKey(wrappedKeyHex: string, ivHex: string): string {
    const iv = hexToBytes(ivHex);
    const wrappedKeyBytes = hexToBytes(wrappedKeyHex);

    const blob = new Uint8Array(1 + iv.length + wrappedKeyBytes.length);
    blob[0] = WRAPPED_KEY_VERSION_V2;
    blob.set(iv, 1);
    blob.set(wrappedKeyBytes, 1 + iv.length);

    return bytesToBase64(blob);
}

/**
 * Unpacks a base64 `wrapped_vault_key` string, detecting v2 (61 bytes starting
 * with 0x02) vs legacy v1 (60 bytes without a version byte).
 */
export function unpackWrappedVaultKey(packedBase64: string): WrappedVaultKeyParts {
    const blob = base64ToBytes(packedBase64);

    if (blob.length === V2_BLOB_LENGTH && blob[0] === WRAPPED_KEY_VERSION_V2) {
        const iv = blob.slice(1, 1 + IV_LENGTH_BYTES);
        const wrappedKeyBytes = blob.slice(1 + IV_LENGTH_BYTES);
        return {
            version: WRAPPED_KEY_VERSION_V2,
            ivHex: bytesToHex(iv),
            wrappedKeyHex: bytesToHex(wrappedKeyBytes),
        };
    }

    if (blob.length === V1_BLOB_LENGTH) {
        const iv = blob.slice(0, IV_LENGTH_BYTES);
        const wrappedKeyBytes = blob.slice(IV_LENGTH_BYTES);
        return {
            version: WRAPPED_KEY_VERSION_V1,
            ivHex: bytesToHex(iv),
            wrappedKeyHex: bytesToHex(wrappedKeyBytes),
        };
    }

    throw new Error(`Unsupported wrapped vault key format (length ${blob.length}).`);
}
