/**
 * Client-side Google Drive upload via Google Identity Services (ADR 0011).
 *
 * Uses the short-lived OAuth 2.0 token client with `drive.file` scope only
 * (no refresh token, no backend involvement). Must be invoked from an explicit
 * user gesture so browsers do not block the OAuth popup.
 */

declare global {
    interface Window {
        google?: {
            accounts: {
                oauth2: {
                    initTokenClient(config: {
                        client_id: string;
                        scope: string;
                        callback: (response: { access_token?: string; error?: string }) => void;
                        error_callback?: (error: { type: string; message?: string }) => void;
                    }): { requestAccessToken: () => void };
                };
            };
        };
    }
}

const DRIVE_FILE_SCOPE = 'https://www.googleapis.com/auth/drive.file';
const DRIVE_UPLOAD_URL =
    'https://www.googleapis.com/upload/drive/v3/files?uploadType=multipart';

export class DriveAuthError extends Error {
    constructor(message: string) {
        super(message);
        this.name = 'DriveAuthError';
    }
}

export class DriveUploadError extends Error {
    constructor(message: string) {
        super(message);
        this.name = 'DriveUploadError';
    }
}

function requestDriveAccessToken(clientId: string): Promise<string> {
    return new Promise((resolve, reject) => {
        if (!clientId.trim()) {
            reject(
                new DriveAuthError(
                    'Google OAuth Client ID is not configured (NEXT_PUBLIC_GOOGLE_OAUTH_CLIENT_ID).',
                ),
            );
            return;
        }

        if (!window.google?.accounts?.oauth2) {
            reject(new DriveAuthError('Google Identity Services script is not loaded.'));
            return;
        }

        let settled = false;
        const client = window.google.accounts.oauth2.initTokenClient({
            client_id: clientId,
            scope: DRIVE_FILE_SCOPE,
            callback: (response) => {
                if (settled) return;
                settled = true;
                if (response.error || !response.access_token) {
                    reject(new DriveAuthError(response.error ?? 'Authorization failed.'));
                    return;
                }
                resolve(response.access_token);
            },
            error_callback: (error) => {
                if (settled) return;
                settled = true;
                reject(
                    new DriveAuthError(
                        error.message ?? `Google authorization cancelled (${error.type}).`,
                    ),
                );
            },
        });

        client.requestAccessToken();
    });
}

async function uploadPdfBytes(
    accessToken: string,
    pdfBytes: ArrayBuffer,
    filename: string,
): Promise<void> {
    const metadata = { name: filename, mimeType: 'application/pdf' };
    const boundary = `raksaka-export-${crypto.randomUUID()}`;

    const body = new Blob(
        [
            `--${boundary}\r\n`,
            'Content-Type: application/json; charset=UTF-8\r\n\r\n',
            `${JSON.stringify(metadata)}\r\n`,
            `--${boundary}\r\n`,
            'Content-Type: application/pdf\r\n\r\n',
            pdfBytes,
            `\r\n--${boundary}--`,
        ],
        { type: `multipart/related; boundary=${boundary}` },
    );

    const response = await fetch(DRIVE_UPLOAD_URL, {
        method: 'POST',
        headers: {
            Authorization: `Bearer ${accessToken}`,
            'Content-Type': `multipart/related; boundary=${boundary}`,
        },
        body,
    });

    if (!response.ok) {
        const detail = await response.text().catch(() => '');
        throw new DriveUploadError(
            `Drive upload failed (${response.status}): ${detail || response.statusText}`,
        );
    }
}

export async function uploadToDrive(
    clientId: string,
    pdfBytes: ArrayBuffer,
    filename: string,
): Promise<void> {
    let accessToken: string | undefined = await requestDriveAccessToken(clientId);

    try {
        await uploadPdfBytes(accessToken, pdfBytes, filename);
    } finally {
        accessToken = undefined;
    }
}
