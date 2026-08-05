import { unpackWrappedVaultKey, unwrapVaultKey } from './crypto/envelope';
import { encryptEntry, decryptEntry } from './crypto/payload';

const API_BASE_URL = process.env.NEXT_PUBLIC_API_BASE_URL;

if (!API_BASE_URL) {
    throw new Error('NEXT_PUBLIC_API_BASE_URL is not set. Check apps/web/.env.local');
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

/**
 * Fetches the current user's wrapped_vault_key as the raw packed base64
 * string (not yet unwrapped). Used both by fetchAndUnwrapVaultKey (login
 * flow) and by the password rotation flow, which needs the raw wrapped
 * form to re-wrap with a new KEK, not an already-unwrapped Vault Key
 * (which is non-extractable and cannot be re-wrapped directly).
 */
export async function fetchWrappedVaultKey(accessToken: string): Promise<string> {
    const response = await fetch(`${API_BASE_URL}/vault/keys`, {
        headers: authHeaders(accessToken),
    });

    if (!response.ok) {
        throw new Error(await parseErrorDetail(response));
    }

    const data = await response.json();
    return data.wrapped_vault_key;
}

/**
 * Fetches the current user's wrapped_vault_key and unwraps it using the
 * given KEK, returning a ready-to-use Vault Key CryptoKey.
 *
 * Called once right after login, result should be stored in the session
 * (see session.ts, setVaultKey) rather than re-fetched on every action.
 */
export async function fetchAndUnwrapVaultKey(
    accessToken: string,
    kek: CryptoKey,
): Promise<CryptoKey> {
    const packed = await fetchWrappedVaultKey(accessToken);
    const { wrappedKeyHex, ivHex } = unpackWrappedVaultKey(packed);
    return unwrapVaultKey(wrappedKeyHex, ivHex, kek);
}

export type Category = {
    id: string;
    label: string;
};

export async function fetchCategories(accessToken: string): Promise<Category[]> {
    const response = await fetch(`${API_BASE_URL}/categories`, {
        headers: authHeaders(accessToken),
    });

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

export async function listEntries(accessToken: string): Promise<EntryCandidate[]> {
    // Manual browse (PRD 4.2 fallback UI, and ordinary browsing). Moved from
    // POST /vault/query to GET /vault/entries once /vault/query became true
    // semantic search (Pilar 2). Response shape (candidates[]) is unchanged.
    const response = await fetch(`${API_BASE_URL}/vault/entries`, {
        method: 'GET',
        headers: authHeaders(accessToken),
    });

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
    categoryId: string,
    entry: EntryPlaintext,
): Promise<string> {
    const encryptedPayload = await encryptEntry(vaultKey, JSON.stringify(entry));

    const response = await fetch(`${API_BASE_URL}/vault/entries`, {
        method: 'POST',
        headers: authHeaders(accessToken),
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

export async function retrieveEntry(
    accessToken: string,
    vaultKey: CryptoKey,
    entryId: string,
): Promise<EntryPlaintext> {
    const response = await fetch(`${API_BASE_URL}/vault/retrieve/${entryId}`, {
        headers: authHeaders(accessToken),
    });

    if (!response.ok) {
        throw new Error(await parseErrorDetail(response));
    }

    const data = await response.json();
    const plaintext = await decryptEntry(vaultKey, data.encrypted_payload);
    return JSON.parse(plaintext);
}

export interface QueryResult {
    candidates: EntryCandidate[];
    aiUnavailable: boolean;
}

export async function queryVault(accessToken: string, prompt: string): Promise<QueryResult> {
    // Semantic search (Pilar 2 / Contextual Router). Per PRD 4.4 (HITL),
    // this never returns ciphertext, only {uuid, category_label} candidates.
    // Per PRD 4.2, aiUnavailable=true means the embedding provider was down;
    // the caller should fall back to listEntries() for manual browse.
    const response = await fetch(`${API_BASE_URL}/vault/query`, {
        method: 'POST',
        headers: authHeaders(accessToken),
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
        aiUnavailable: data.ai_unavailable,
    };
}