/**
 * Auth API Client
 *
 * Wires the crypto pipeline (Argon2id + HKDF inside a fresh Web Worker ->
 * Envelope Encryption v2 with AAD) to the backend's /auth endpoints.
 */

import { API_BASE_URL, fetchWithAuth, parseErrorDetail } from './api-client';
import {
    deriveAuthHashAndKekFromPassword,
    type BackendKdfParams,
} from './crypto/argon2-client';
import {
    generateVaultKey,
    wrapVaultKey,
    unwrapVaultKey,
    packWrappedVaultKey,
    unpackWrappedVaultKey,
    rewrapVaultKey,
} from './crypto/envelope';

function randomSaltHex(byteLength = 16): string {
    const bytes = new Uint8Array(byteLength);
    crypto.getRandomValues(bytes);
    return Array.from(bytes)
        .map((b) => b.toString(16).padStart(2, '0'))
        .join('');
}

function normalizeEmail(email: string): string {
    return email.trim().toLowerCase();
}

export type RegisterResult = {
    userId: string;
    email: string;
};

export async function registerUser(email: string, password: string): Promise<RegisterResult> {
    const normalizedEmail = normalizeEmail(email);
    const kdfSalt = randomSaltHex();

    const { authHashHex, kek } = await deriveAuthHashAndKekFromPassword(password, kdfSalt);
    const vaultKey = await generateVaultKey();
    const { wrappedKeyHex, ivHex } = await wrapVaultKey(vaultKey, kek, {
        email: normalizedEmail,
        kdfSalt,
    });
    const wrappedVaultKey = packWrappedVaultKey(wrappedKeyHex, ivHex);

    const response = await fetch(`${API_BASE_URL}/auth/register`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
            email: normalizedEmail,
            kdf_salt: kdfSalt,
            auth_hash: authHashHex,
            wrapped_vault_key: wrappedVaultKey,
        }),
    });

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
    email: string;
    kdfSalt: string;
    kdfParams: BackendKdfParams;
    kek: CryptoKey;
};

export async function loginUser(email: string, password: string): Promise<LoginResult> {
    const normalizedEmail = normalizeEmail(email);

    const saltResponse = await fetch(`${API_BASE_URL}/auth/salt`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ email: normalizedEmail }),
    });

    if (!saltResponse.ok) {
        throw new Error('Invalid email or credentials.');
    }

    const saltData = await saltResponse.json();
    const kdfSalt: string = saltData.kdf_salt;
    const kdfParams: BackendKdfParams = saltData.kdf_params;

    const { authHashHex, kek } = await deriveAuthHashAndKekFromPassword(
        password,
        kdfSalt,
        kdfParams,
    );

    const loginResponse = await fetch(`${API_BASE_URL}/auth/login`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ email: normalizedEmail, auth_hash: authHashHex }),
    });

    if (!loginResponse.ok) {
        throw new Error(await parseErrorDetail(loginResponse));
    }

    const loginData = await loginResponse.json();
    return {
        accessToken: loginData.access_token,
        refreshToken: loginData.refresh_token,
        userId: loginData.user_id,
        email: normalizedEmail,
        kdfSalt,
        kdfParams,
        kek,
    };
}

export { unwrapVaultKey };

export type RotatePasswordResult = {
    newKek: CryptoKey;
    newKdfSalt: string;
};

/**
 * Full client-side password rotation flow:
 * 1. Re-derive the current Auth Hash to prove knowledge of the current password.
 * 2. Generate a fresh kdf_salt and derive a new Auth Hash + new KEK.
 * 3. Fetch the current wrapped_vault_key, unwrap with the old KEK/AAD, and
 *    re-wrap as v2 with the new KEK and new AAD.
 * 4. Submit current_auth_hash + new envelope material to /auth/rotate-password.
 */
export async function rotatePassword(
    accessToken: string,
    email: string,
    oldKdfSalt: string,
    oldKdfParams: BackendKdfParams,
    oldKek: CryptoKey,
    currentPassword: string,
    newPassword: string,
): Promise<RotatePasswordResult> {
    const normalizedEmail = normalizeEmail(email);

    const { authHashHex: currentAuthHashHex } = await deriveAuthHashAndKekFromPassword(
        currentPassword,
        oldKdfSalt,
        oldKdfParams,
    );

    const newKdfSalt = randomSaltHex();
    const { authHashHex: newAuthHashHex, kek: newKek } = await deriveAuthHashAndKekFromPassword(
        newPassword,
        newKdfSalt,
    );

    const keyResponse = await fetchWithAuth('/vault/keys', accessToken, { method: 'GET' });
    if (!keyResponse.ok) {
        throw new Error(await parseErrorDetail(keyResponse));
    }
    const keyData = await keyResponse.json();
    const currentWrapped = unpackWrappedVaultKey(keyData.wrapped_vault_key);

    const { wrappedKeyHex: newWrappedKeyHex, ivHex: newIvHex } = await rewrapVaultKey(
        currentWrapped,
        oldKek,
        { email: normalizedEmail, kdfSalt: oldKdfSalt },
        newKek,
        { email: normalizedEmail, kdfSalt: newKdfSalt },
    );
    const newWrappedVaultKey = packWrappedVaultKey(newWrappedKeyHex, newIvHex);

    const response = await fetchWithAuth('/auth/rotate-password', accessToken, {
        method: 'POST',
        body: JSON.stringify({
            current_auth_hash: currentAuthHashHex,
            new_kdf_salt: newKdfSalt,
            new_auth_hash: newAuthHashHex,
            new_wrapped_vault_key: newWrappedVaultKey,
        }),
    });

    if (!response.ok) {
        throw new Error(await parseErrorDetail(response));
    }

    return { newKek, newKdfSalt };
}
