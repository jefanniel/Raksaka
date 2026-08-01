/**
 * HKDF Key Derivation
 *
 * The Root Key (output of Argon2id) is derived into two separate keys:
 * - Auth Hash -> sent to the server, re-hashed (bcrypt) there before storage
 * - KEK       -> NEVER leaves the client, used to unwrap the Vault Key (DEK)
 *
 * Domain separation: these two derivations use different `info` strings
 * ("auth-hash-v1" vs "kek-v1"). This is what guarantees that even though
 * both come from the same Root Key, one derivation cannot be used to
 * reconstruct the other.
 *
 * Why native SubtleCrypto (no extra library)?
 * - HKDF is already natively supported by the Web Crypto API. There is no
 *   reason to add a dependency, and its attack surface, for something that
 *   is already built in.
 */

const AUTH_HASH_INFO = 'raksaka-auth-hash-v1';
const KEK_INFO = 'raksaka-kek-v1';

function hexToBytes(hex: string): Uint8Array {
    const bytes = new Uint8Array(hex.length / 2);
    for (let i = 0; i < bytes.length; i++) {
        bytes[i] = parseInt(hex.substring(i * 2, i * 2 + 2), 16);
    }
    return bytes;
}

function bytesToHex(bytes: Uint8Array): string {
    return Array.from(bytes)
        .map((b) => b.toString(16).padStart(2, '0'))
        .join('');
}

/**
 * Imports the Root Key (raw bytes) as HKDF key material. Non-extractable
 * by construction, per how SubtleCrypto treats HKDF base keys.
 */
async function importRootKeyMaterial(rootKeyBytes: Uint8Array): Promise<CryptoKey> {
    return crypto.subtle.importKey('raw', rootKeyBytes, 'HKDF', false, ['deriveBits']);
}

async function deriveBits(
    rootKeyMaterial: CryptoKey,
    info: string,
    lengthBits: number,
): Promise<Uint8Array> {
    const bits = await crypto.subtle.deriveBits(
        {
            name: 'HKDF',
            hash: 'SHA-256',
            salt: new Uint8Array(0), // HKDF salt intentionally empty: domain separation comes from `info`, not this salt
            info: new TextEncoder().encode(info),
        },
        rootKeyMaterial,
        lengthBits,
    );
    return new Uint8Array(bits);
}

export type DerivedKeys = {
    authHashHex: string; // sent to the server as the "password"
    kek: CryptoKey; // non-extractable, stays on the client, used to unwrap the Vault Key
};

/**
 * Derives the Root Key (hex, output of Argon2id) into Auth Hash + KEK.
 *
 * @param rootKeyHex hex string from deriveRootKeyHex() in argon2-client.ts
 */
export async function deriveAuthHashAndKek(rootKeyHex: string): Promise<DerivedKeys> {
    const rootKeyBytes = hexToBytes(rootKeyHex);
    const rootKeyMaterial = await importRootKeyMaterial(rootKeyBytes);

    // Auth Hash: needs to be serialized as hex to be sent over HTTP JSON,
    // so extractability is not a concern here since it must leave the client anyway.
    const authHashBytes = await deriveBits(rootKeyMaterial, AUTH_HASH_INFO, 256);
    const authHashHex = bytesToHex(authHashBytes);

    // KEK: re-imported as a non-extractable CryptoKey (extractable: false).
    // The raw bytes are zeroed out immediately after (PRD section 3.4).
    const kekRawBytes = await deriveBits(rootKeyMaterial, KEK_INFO, 256);
    const kek = await crypto.subtle.importKey(
        'raw',
        kekRawBytes,
        { name: 'AES-GCM', length: 256 },
        false, // extractable: false -> once it becomes a CryptoKey, it cannot be exported again
        ['wrapKey', 'unwrapKey'],
    );
    kekRawBytes.fill(0); // zero out the raw buffer immediately (PRD section 3.4)

    return { authHashHex, kek };
}