/**
 * Thin fetch wrapper for the two Pillar 3 backend export endpoints (ADR 0008).
 * Called only inside ExportModal after the user has completed the
 * point-of-no-return confirmation and generated an export password.
 */

import { fetchWithAuth, parseErrorDetail } from '@/lib/api-client';

export interface RequestNonceResponse {
    nonce: string;
    expiresAt: string;
}

export interface RetrievedEntry {
    entryId: string;
    encryptedPayload: string;
}

export class ExportApiError extends Error {
    constructor(
        message: string,
        public readonly status: number,
    ) {
        super(message);
        this.name = 'ExportApiError';
    }
}

export async function requestExportNonce(
    accessToken: string,
    entryIds: string[],
): Promise<RequestNonceResponse> {
    const response = await fetchWithAuth('/export/request-nonce', accessToken, {
        method: 'POST',
        body: JSON.stringify({ entry_ids: entryIds }),
    });

    if (!response.ok) {
        throw new ExportApiError(await parseErrorDetail(response), response.status);
    }

    const data = await response.json();
    return { nonce: data.nonce, expiresAt: data.expires_at };
}

export async function retrieveExportBatch(
    accessToken: string,
    nonce: string,
): Promise<RetrievedEntry[]> {
    const response = await fetchWithAuth('/export/retrieve-batch', accessToken, {
        method: 'POST',
        body: JSON.stringify({ nonce }),
    });

    if (!response.ok) {
        throw new ExportApiError(await parseErrorDetail(response), response.status);
    }

    const data = await response.json();
    return data.entries.map((e: { entry_id: string; encrypted_payload: string }) => ({
        entryId: e.entry_id,
        encryptedPayload: e.encrypted_payload,
    }));
}
