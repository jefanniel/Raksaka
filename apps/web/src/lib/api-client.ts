import { clearSession, getSession, updateTokens } from './session';

const _apiBaseUrl = process.env.NEXT_PUBLIC_API_BASE_URL;

if (!_apiBaseUrl) {
    throw new Error('NEXT_PUBLIC_API_BASE_URL is not set. Check apps/web/.env.local');
}

export const API_BASE_URL = _apiBaseUrl.replace(/\/$/, '');

export class SessionExpiredError extends Error {
    constructor(message = 'Your session has expired. Please log in again.') {
        super(message);
        this.name = 'SessionExpiredError';
    }
}

export async function parseErrorDetail(response: Response): Promise<string> {
    try {
        const body = await response.json();
        return typeof body?.detail === 'string'
            ? body.detail
            : `Request failed (${response.status})`;
    } catch {
        return `Request failed (${response.status})`;
    }
}

export function authHeaders(accessToken: string): HeadersInit {
    return {
        'Content-Type': 'application/json',
        Authorization: `Bearer ${accessToken}`,
    };
}

let inflightRefresh: Promise<string | null> | null = null;

async function attemptTokenRefresh(): Promise<string | null> {
    const session = getSession();
    if (!session?.refreshToken) return null;

    if (!inflightRefresh) {
        inflightRefresh = (async () => {
            try {
                const response = await fetch(`${API_BASE_URL}/auth/refresh`, {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({ refresh_token: session.refreshToken }),
                });
                if (!response.ok) return null;
                const data = await response.json();
                if (!data?.access_token || !data?.refresh_token) return null;
                updateTokens(data.access_token, data.refresh_token);
                return data.access_token as string;
            } catch {
                return null;
            } finally {
                inflightRefresh = null;
            }
        })();
    }

    return inflightRefresh;
}

/**
 * Fetches an authenticated backend endpoint, automatically attempting one
 * token refresh via /auth/refresh on a 401 response before clearing the
 * session and throwing SessionExpiredError.
 */
export async function fetchWithAuth(
    path: string,
    accessToken: string,
    init: RequestInit = {},
): Promise<Response> {
    const doRequest = (token: string) =>
        fetch(`${API_BASE_URL}${path}`, {
            ...init,
            headers: {
                ...authHeaders(token),
                ...(init.headers ?? {}),
            },
        });

    const response = await doRequest(accessToken);
    if (response.status !== 401) {
        return response;
    }

    const refreshedToken = await attemptTokenRefresh();
    if (!refreshedToken) {
        clearSession();
        throw new SessionExpiredError();
    }

    const retryResponse = await doRequest(refreshedToken);
    if (retryResponse.status === 401) {
        clearSession();
        throw new SessionExpiredError();
    }
    return retryResponse;
}
