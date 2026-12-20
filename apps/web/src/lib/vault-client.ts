import { fetchWithAuth, parseErrorDetail } from './api-client';
import {
    unpackWrappedVaultKey,
    unwrapVaultKey,
    type KeyWrapAadContext,
} from './crypto/envelope';
import { encryptEntry, decryptEntry } from './crypto/payload';

export async function fetchWrappedVaultKey(accessToken: string): Promise<string> {
    const response = await fetchWithAuth('/vault/keys', accessToken, { method: 'GET' });

    if (!response.ok) {
        throw new Error(await parseErrorDetail(response));
    }

    const data = await response.json();
    return data.wrapped_vault_key;
}

export async function fetchAndUnwrapVaultKey(
    accessToken: string,
    kek: CryptoKey,
    aadContext: KeyWrapAadContext,
): Promise<CryptoKey> {
    const packed = await fetchWrappedVaultKey(accessToken);
    const { version, wrappedKeyHex, ivHex } = unpackWrappedVaultKey(packed);
    return unwrapVaultKey(wrappedKeyHex, ivHex, kek, { version, aadContext });
}

export type Category = {
    id: string;
    label: string;
};

export async function fetchCategories(accessToken: string): Promise<Category[]> {
    const response = await fetchWithAuth('/categories', accessToken, { method: 'GET' });

    if (!response.ok) {
        throw new Error(await parseErrorDetail(response));
    }

    const data = await response.json();
    return data.categories;
}

export type EntryCandidate = {
    uuid: string;
    categoryLabel: string;
};

export type MatchConfidence = 'no_match' | 'ambiguous' | 'confident';

export async function listEntries(accessToken: string): Promise<EntryCandidate[]> {
    const response = await fetchWithAuth('/vault/entries', accessToken, { method: 'GET' });

    if (!response.ok) {
        throw new Error(await parseErrorDetail(response));
    }

    const data = await response.json();
    return data.candidates.map((c: { uuid: string; category_label: string }) => ({
        uuid: c.uuid,
        categoryLabel: c.category_label,
    }));
}

export type EntryPlaintext = {
    label: string;
    username: string;
    password: string;
    notes?: string;
};

export async function createEntry(
    accessToken: string,
    vaultKey: CryptoKey,
    userId: string,
    categoryId: string,
    entry: EntryPlaintext,
): Promise<string> {
    // Generate entryId client-side so v2 AES-GCM AAD binds ciphertext to
    // both user_id and entry_id (ADR 0015).
    const entryId = crypto.randomUUID();
    const encryptedPayload = await encryptEntry(vaultKey, JSON.stringify(entry), {
        userId,
        entryId,
    });

    const response = await fetchWithAuth('/vault/entries', accessToken, {
        method: 'POST',
        body: JSON.stringify({
            id: entryId,
            category_id: categoryId,
            encrypted_payload: encryptedPayload,
        }),
    });

    if (!response.ok) {
        throw new Error(await parseErrorDetail(response));
    }

    const data = await response.json();
    return data.id;
}

export async function retrieveEntry(
    accessToken: string,
    vaultKey: CryptoKey,
    userId: string,
    entryId: string,
): Promise<EntryPlaintext> {
    const response = await fetchWithAuth(`/vault/retrieve/${entryId}`, accessToken, {
        method: 'GET',
    });

    if (!response.ok) {
        throw new Error(await parseErrorDetail(response));
    }

    const data = await response.json();
    const plaintext = await decryptEntry(vaultKey, data.encrypted_payload, {
        userId,
        entryId,
    });
    return JSON.parse(plaintext) as EntryPlaintext;
}

export async function updateEntry(
    accessToken: string,
    vaultKey: CryptoKey,
    userId: string,
    entryId: string,
    categoryId: string,
    entry: EntryPlaintext,
): Promise<string> {
    // Re-encrypt with a fresh IV while keeping v2 AAD bound to the same
    // { userId, entryId } (ADR 0015).
    const encryptedPayload = await encryptEntry(vaultKey, JSON.stringify(entry), {
        userId,
        entryId,
    });

    const response = await fetchWithAuth(`/vault/entries/${entryId}`, accessToken, {
        method: 'PATCH',
        body: JSON.stringify({
            category_id: categoryId,
            encrypted_payload: encryptedPayload,
        }),
    });

    if (!response.ok) {
        throw new Error(await parseErrorDetail(response));
    }

    const data = await response.json();
    return data.id;
}

export async function deleteEntry(accessToken: string, entryId: string): Promise<void> {
    const response = await fetchWithAuth(`/vault/entries/${entryId}`, accessToken, {
        method: 'DELETE',
    });

    if (!response.ok) {
        throw new Error(await parseErrorDetail(response));
    }
}

export interface QueryResult {
    candidates: EntryCandidate[];
    confidence: MatchConfidence | null;
    aiUnavailable: boolean;
}

export async function queryVault(accessToken: string, prompt: string): Promise<QueryResult> {
    const response = await fetchWithAuth('/vault/query', accessToken, {
        method: 'POST',
        body: JSON.stringify({ prompt }),
    });

    if (!response.ok) {
        throw new Error(await parseErrorDetail(response));
    }

    const data = await response.json();
    return {
        candidates: data.candidates.map((c: { uuid: string; category_label: string }) => ({
            uuid: c.uuid,
            categoryLabel: c.category_label,
        })),
        confidence: data.confidence ?? null,
        aiUnavailable: data.ai_unavailable,
    };
}
