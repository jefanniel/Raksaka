/**
 * Auth API Client
 *
 * Wires the crypto pipeline (Argon2id -> HKDF -> Envelope Encryption) to the
 * backend's /auth endpoints. See routes.py / schemas.py / service.py for the
 * exact contract this matches.
 *
 * Important: register() does NOT return a session (the backend's
 * RegisterResponse only has user_id + email), so a successful register is
 * immediately followed by a login() call to obtain tokens.
 */

import { deriveRootKeyHex } from './crypto/argon2-client';
import { deriveAuthHashAndKek } from './crypto/hkdf';
import {
    generateVaultKey,
    wrapVaultKey,
    unwrapVaultKey,
    packWrappedVaultKey,
    unpackWrappedVaultKey,
    rewrapVaultKey,
} from './crypto/envelope';
import { fetchWrappedVaultKey } from './vault-client';

const API_BASE_URL = process.env.NEXT_PUBLIC_API_BASE_URL;

if (!API_BASE_URL) {
    // Fails loudly at import time in dev rather than silently hitting a
    // relative URL that happens to 404.
    throw new Error('NEXT_PUBLIC_API_BASE_URL is not set. Check apps/web/.env.local');
}

function randomSaltHex(byteLength = 16): string {
    const bytes = new Uint8Array(byteLength);
    crypto.getRandomValues(bytes);
    return Array.from(bytes)
        .map((b) => b.toString(16).padStart(2, '0'))
        .join('');
}

async function parseErrorDetail(response: Response): Promise<string> {
    try {
        const body = await response.json();
        return typeof body?.detail === 'string' ? body.detail : `Request failed (${response.status})`;
    } catch {
        return `Request failed (${response.status})`;
    }
}

function authHeaders(accessToken: string): HeadersInit {
    return {
        'Content-Type': 'application/json',
        Authorization: `Bearer ${accessToken}`,
    };
}

export type RegisterResult = {
    userId: string;
    email: string;
};

/**
 * Full client-side registration flow:
 * 1. Generate a fresh kdf_salt.
 * 2. Derive Root Key (Argon2id) -> Auth Hash + KEK (HKDF).
 * 3. Generate a Vault Key (DEK) and wrap it with the KEK.
 * 4. POST everything (never the raw password) to /auth/register.
 *
 * The raw `password` argument is only read here; the caller should drop its
 * own reference to it right after calling this.
 */
export async function registerUser(email: string, password: string): Promise<RegisterResult> {
    console.log('[registerUser] start');
    const kdfSalt = randomSaltHex();
    console.log('[registerUser] salt generated', kdfSalt);

    const rootKeyHex = await deriveRootKeyHex(password, kdfSalt);
    console.log('[registerUser] root key derived');

    const { authHashHex, kek } = await deriveAuthHashAndKek(rootKeyHex);
    console.log('[registerUser] auth hash + kek derived');

    const vaultKey = await generateVaultKey();
    console.log('[registerUser] vault key generated');

    const { wrappedKeyHex, ivHex } = await wrapVaultKey(vaultKey, kek);
    console.log('[registerUser] vault key wrapped');

    const wrappedVaultKey = packWrappedVaultKey(wrappedKeyHex, ivHex);
    console.log('[registerUser] about to fetch /auth/register', `${API_BASE_URL}/auth/register`);

    const response = await fetch(`${API_BASE_URL}/auth/register`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
            email,
            kdf_salt: kdfSalt,
            auth_hash: authHashHex,
            wrapped_vault_key: wrappedVaultKey,
        }),
    });
    console.log('[registerUser] fetch returned', response.status);

    if (!response.ok) {
        throw new Error(await parseErrorDetail(response));
    }

    const data = await response.json();
    return { userId: data.user_id, email: data.email };
}

export type LoginResult = {
    accessToken: string;
    refreshToken: string;
    userId: string;
    kek: CryptoKey;
};

/**
 * Full client-side login flow:
 * 1. GET the account's kdf_salt + kdf_params from /auth/salt.
 * 2. Derive Root Key (Argon2id, using the fetched params) -> Auth Hash + KEK.
 * 3. POST Auth Hash to /auth/login to obtain a session.
 *
 * Returns the KEK alongside the session tokens, since the caller will need
 * it right after to unwrap the Vault Key (fetched separately from
 * vault_keys, not part of this response).
 */
export async function loginUser(email: string, password: string): Promise<LoginResult> {
    const saltResponse = await fetch(`${API_BASE_URL}/auth/salt`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ email }),
    });

    if (!saltResponse.ok) {
        // Deliberately generic: the backend itself returns a 404 with a generic
        // message for unknown emails specifically to avoid confirming account
        // existence (PRD section 3.5). Do not make this message more specific
        // client-side either.
        throw new Error('Invalid email or credentials.');
    }

    const saltData = await saltResponse.json();
    const kdfSalt: string = saltData.kdf_salt;
    const kdfParams: { memory_kib: number; iterations: number; parallelism: number } =
        saltData.kdf_params;

    const rootKeyHex = await deriveRootKeyHex(password, kdfSalt, kdfParams);
    const { authHashHex, kek } = await deriveAuthHashAndKek(rootKeyHex);

    const loginResponse = await fetch(`${API_BASE_URL}/auth/login`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ email, auth_hash: authHashHex }),
    });

    if (!loginResponse.ok) {
        throw new Error(await parseErrorDetail(loginResponse));
    }

    const loginData = await loginResponse.json();
    return {
        accessToken: loginData.access_token,
        refreshToken: loginData.refresh_token,
        userId: loginData.user_id,
        kek,
    };
}

// Re-exported for pages that need to unwrap the Vault Key right after login
// once they've separately fetched wrapped_vault_key from the backend.
export { unwrapVaultKey };

export type RotatePasswordResult = {
    newKek: CryptoKey;
};

/**
 * Full client-side password rotation flow:
 * 1. Generate a fresh kdf_salt (never reuse the old one).
 * 2. Derive a new Root Key -> new Auth Hash + new KEK from the new password.
 * 3. Fetch the CURRENT wrapped_vault_key (raw, not the already-unwrapped
 *    Vault Key from session, which is non-extractable and cannot be
 *    re-wrapped directly).
 * 4. Re-wrap: unwrap with the OLD KEK (from the active session), wrap with
 *    the NEW KEK. The underlying Vault Key (DEK) itself never changes, so
 *    existing vault entries do not need to be touched or re-encrypted, per
 *    PRD section 3.2.
 * 5. Send the new salt, new Auth Hash, and newly wrapped key to the backend.
 *
 * The caller is responsible for dropping its reference to the raw new
 * password right after this resolves, and for updating the session's KEK
 * (see session.ts) with the returned newKek. The session's Vault Key itself
 * does not need to change, only the KEK does.
 */
export async function rotatePassword(
    accessToken: string,
    oldKek: CryptoKey,
    newPassword: string,
): Promise<RotatePasswordResult> {
    const newKdfSalt = randomSaltHex();

    const newRootKeyHex = await deriveRootKeyHex(newPassword, newKdfSalt);
    const { authHashHex: newAuthHashHex, kek: newKek } = await deriveAuthHashAndKek(newRootKeyHex);

    const currentWrappedVaultKey = await fetchWrappedVaultKey(accessToken);
    const { wrappedKeyHex, ivHex } = unpackWrappedVaultKey(currentWrappedVaultKey);

    const { wrappedKeyHex: newWrappedKeyHex, ivHex: newIvHex } = await rewrapVaultKey(
        wrappedKeyHex,
        ivHex,
        oldKek,
        newKek,
    );
    const newWrappedVaultKey = packWrappedVaultKey(newWrappedKeyHex, newIvHex);

    const response = await fetch(`${API_BASE_URL}/auth/rotate-password`, {
        method: 'POST',
        headers: authHeaders(accessToken),
        body: JSON.stringify({
            new_kdf_salt: newKdfSalt,
            new_auth_hash: newAuthHashHex,
            new_wrapped_vault_key: newWrappedVaultKey,
        }),
    });

    if (!response.ok) {
        throw new Error(await parseErrorDetail(response));
    }

    return { newKek };
}