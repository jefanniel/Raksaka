/**
 * HKDF Key Derivation
 *
 * The Root Key (output of Argon2id) is derived into two separate keys:
 * - Auth Hash -> sent to the server, re-hashed (bcrypt by GoTrue) before storage
 * - KEK       -> NEVER leaves the client, used to unwrap the Vault Key (DEK)
 *
 * Domain separation comes from distinct `info` strings ("raksaka-auth-hash-v1"
 * vs "raksaka-kek-v1").
 *
 * Memory hygiene (PRD section 3.4):
 * - deriveAuthHashAndRawKek() runs INSIDE the Argon2id Web Worker so the raw
 *   Root Key bytes never cross into the main thread and are zeroed immediately
 *   inside the worker.
 * - importNonExtractableKek() runs on the main thread, imports the transferred
 *   raw KEK buffer as a non-extractable CryptoKey, and zeroes the raw buffer
 *   immediately in a finally block.
 */

const AUTH_HASH_INFO = 'raksaka-auth-hash-v1';
const KEK_INFO = 'raksaka-kek-v1';

function bytesToHex(bytes: Uint8Array): string {
    return Array.from(bytes)
        .map((b) => b.toString(16).padStart(2, '0'))
        .join('');
}

async function importRootKeyMaterial(
    rootKeyBytes: Uint8Array<ArrayBuffer>,
): Promise<CryptoKey> {
    return crypto.subtle.importKey('raw', rootKeyBytes, 'HKDF', false, ['deriveBits']);
}

async function deriveBits(
    rootKeyMaterial: CryptoKey,
    info: string,
    lengthBits: number,
): Promise<Uint8Array<ArrayBuffer>> {
    const bits = await crypto.subtle.deriveBits(
        {
            name: 'HKDF',
            hash: 'SHA-256',
            salt: new Uint8Array(new ArrayBuffer(0)),
            info: new TextEncoder().encode(info),
        },
        rootKeyMaterial,
        lengthBits,
    );
    return new Uint8Array(bits);
}

export type RawDerivedKeys = {
    authHashHex: string;
    kekRawBytes: Uint8Array<ArrayBuffer>;
};

export type DerivedKeys = {
    authHashHex: string;
    kek: CryptoKey;
};

/**
 * Derives Auth Hash (hex) and raw KEK bytes from raw Root Key bytes.
 * Intended to execute inside the Argon2id Web Worker so the Root Key never
 * leaves the worker context.
 */
export async function deriveAuthHashAndRawKek(
    rootKeyBytes: Uint8Array<ArrayBuffer>,
): Promise<RawDerivedKeys> {
    const rootKeyMaterial = await importRootKeyMaterial(rootKeyBytes);

    const authHashBytes = await deriveBits(rootKeyMaterial, AUTH_HASH_INFO, 256);
    const authHashHex = bytesToHex(authHashBytes);
    authHashBytes.fill(0);

    const kekRawBytes = await deriveBits(rootKeyMaterial, KEK_INFO, 256);
    return { authHashHex, kekRawBytes };
}

/**
 * Imports raw KEK bytes as a non-extractable AES-256-GCM CryptoKey and zeroes
 * the input buffer unconditionally before returning.
 */
export async function importNonExtractableKek(
    kekRawBytes: Uint8Array<ArrayBuffer>,
): Promise<CryptoKey> {
    try {
        return await crypto.subtle.importKey(
            'raw',
            kekRawBytes,
            { name: 'AES-GCM', length: 256 },
            false,
            ['wrapKey', 'unwrapKey'],
        );
    } finally {
        kekRawBytes.fill(0);
    }
}
