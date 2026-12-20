// Design references:
// - PRD 5.2 step 2: point-of-no-return modal requiring typed "I UNDERSTAND".
// - PRD 5.2 step 3: random PDF password generated client-side, shown once.
// - PRD 5.2 steps 6-8 / ADR 0011: OAuth popup triggered synchronously inside
//   an explicit user click handler (ready_to_upload stage), narrowing token
//   lifetime and avoiding browser popup blockers.
// - PRD 5.3 (Strict Manual Retry): any failure collapses state all the way
//   back to the confirmation step.
// - ADR 0008 / 0009 / 0010: nonce batch retrieve + worker-only decrypt,
//   render (pdf-lib), and AES-256 encrypt (qpdf WASM).

'use client';

import { useCallback, useRef, useState } from 'react';

import { SessionExpiredError } from '@/lib/api-client';
import {
    requestExportNonce,
    retrieveExportBatch,
    ExportApiError,
} from '@/lib/export/export-api';
import {
    runExport,
    ExportFailedError,
    ExportTimeoutError,
} from '@/lib/export/export-client';
import type { ExportWorkerEntry } from '@/lib/export/export-worker';
import {
    uploadToDrive,
    DriveAuthError,
    DriveUploadError,
} from '@/lib/export/drive-upload';

const GOOGLE_OAUTH_CLIENT_ID =
    process.env.NEXT_PUBLIC_GOOGLE_OAUTH_CLIENT_ID ?? '';

const CONFIRMATION_PHRASE = 'I UNDERSTAND';

const PASSWORD_ALPHABET =
    'ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz23456789';
const PASSWORD_LENGTH = 24;

/**
 * Generates an unbiased random export password using CSPRNG rejection sampling.
 */
function generateExportPassword(): string {
    const alphabetLen = PASSWORD_ALPHABET.length;
    const maxUnbiased = 256 - (256 % alphabetLen);
    let result = '';
    const buf = new Uint8Array(PASSWORD_LENGTH * 2);

    while (result.length < PASSWORD_LENGTH) {
        crypto.getRandomValues(buf);
        for (const byte of buf) {
            if (byte >= maxUnbiased) continue;
            result += PASSWORD_ALPHABET[byte % alphabetLen];
            if (result.length === PASSWORD_LENGTH) break;
        }
    }

    return result;
}

type ExportStage =
    | { step: 'confirm' }
    | { step: 'password'; password: string }
    | { step: 'exporting'; detail: string }
    | { step: 'ready_to_upload'; pdfBytes: ArrayBuffer }
    | { step: 'uploading' }
    | { step: 'failed'; message: string }
    | { step: 'done' };

export interface ExportModalProps {
    entryIds: string[];
    categoryLabels: Record<string, string>;
    vaultKey: CryptoKey;
    userId: string;
    accessToken: string;
    onSessionExpired: () => void;
    onClose: () => void;
}

export function ExportModal({
    entryIds,
    categoryLabels,
    vaultKey,
    userId,
    accessToken,
    onSessionExpired,
    onClose,
}: ExportModalProps) {
    const [stage, setStage] = useState<ExportStage>({ step: 'confirm' });
    const [confirmText, setConfirmText] = useState('');
    const [copied, setCopied] = useState(false);

    const resetToConfirm = useCallback(() => {
        setStage({ step: 'confirm' });
        setConfirmText('');
        setCopied(false);
    }, []);

    const handleConfirm = useCallback(() => {
        if (confirmText !== CONFIRMATION_PHRASE) return;
        setStage({ step: 'password', password: generateExportPassword() });
    }, [confirmText]);

    const handleCopyPassword = useCallback(async (password: string) => {
        await navigator.clipboard.writeText(password);
        setCopied(true);
    }, []);

    const handleBuildEncryptedPdf = useCallback(
        async (password: string) => {
            setStage({ step: 'exporting', detail: 'Requesting export session...' });
            let ciphertextEntries: Awaited<ReturnType<typeof retrieveExportBatch>>;
            try {
                const { nonce } = await requestExportNonce(accessToken, entryIds);
                setStage({ step: 'exporting', detail: 'Retrieving encrypted entries...' });
                ciphertextEntries = await retrieveExportBatch(accessToken, nonce);
            } catch (err) {
                if (err instanceof SessionExpiredError) {
                    onSessionExpired();
                    return;
                }
                const message =
                    err instanceof ExportApiError
                        ? err.message
                        : 'Could not prepare your export. Please try again.';
                setStage({ step: 'failed', message });
                return;
            }

            // Pass only ciphertext and the CryptoKey into the dedicated worker;
            // plaintext never enters the main thread (ADR 0010).
            const workerEntries: ExportWorkerEntry[] = ciphertextEntries.map((e) => ({
                entryId: e.entryId,
                categoryLabel: categoryLabels[e.entryId] ?? 'Unknown',
                encryptedPayload: e.encryptedPayload,
            }));

            setStage({ step: 'exporting', detail: 'Decrypting, rendering, and encrypting PDF...' });
            try {
                const exportDateLabel = new Date().toISOString().slice(0, 10);
                const pdfBytes = await runExport(
                    vaultKey,
                    userId,
                    workerEntries,
                    password,
                    exportDateLabel,
                );
                // Password is not carried past encryption.
                setStage({ step: 'ready_to_upload', pdfBytes });
            } catch (err) {
                const message =
                    err instanceof ExportTimeoutError
                        ? 'The export took too long and was cancelled.'
                        : err instanceof ExportFailedError
                          ? err.message
                          : 'PDF export failed.';
                setStage({ step: 'failed', message });
            }
        },
        [accessToken, entryIds, categoryLabels, vaultKey, userId, onSessionExpired],
    );

    const handleAuthorizeAndUpload = useCallback(async (pdfBytes: ArrayBuffer) => {
        setStage({ step: 'uploading' });
        try {
            const filename = `raksaka-export-${new Date().toISOString().slice(0, 10)}.pdf`;
            await uploadToDrive(GOOGLE_OAUTH_CLIENT_ID, pdfBytes, filename);
            setStage({ step: 'done' });
        } catch (err) {
            const message =
                err instanceof DriveAuthError
                    ? `Could not authorize Google Drive access: ${err.message}`
                    : err instanceof DriveUploadError
                      ? err.message
                      : 'Upload to Google Drive failed.';
            setStage({ step: 'failed', message });
        }
    }, []);

    return (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/80 p-4">
            <div className="w-full max-w-md rounded-lg bg-neutral-950 p-6 text-neutral-100 shadow-xl ring-1 ring-neutral-800">
                {stage.step === 'confirm' && (
                    <ConfirmStep
                        confirmText={confirmText}
                        onConfirmTextChange={setConfirmText}
                        onConfirm={handleConfirm}
                        onCancel={onClose}
                    />
                )}

                {stage.step === 'password' && (
                    <PasswordStep
                        password={stage.password}
                        copied={copied}
                        onCopy={() => handleCopyPassword(stage.password)}
                        onContinue={() => handleBuildEncryptedPdf(stage.password)}
                        onCancel={resetToConfirm}
                    />
                )}

                {stage.step === 'exporting' && <ProgressStep text={stage.detail} />}

                {stage.step === 'ready_to_upload' && (
                    <ReadyToUploadStep
                        onUpload={() => handleAuthorizeAndUpload(stage.pdfBytes)}
                        onCancel={resetToConfirm}
                    />
                )}

                {stage.step === 'uploading' && (
                    <ProgressStep text="Uploading encrypted PDF to Google Drive..." />
                )}

                {stage.step === 'failed' && (
                    <FailedStep message={stage.message} onRestart={resetToConfirm} />
                )}

                {stage.step === 'done' && (
                    <div className="space-y-4">
                        <h2 className="text-lg font-semibold text-emerald-400">
                            Export uploaded
                        </h2>
                        <p className="text-sm text-neutral-300">
                            Your encrypted export was uploaded to Google Drive. Remember: the
                            password you saved is the only way to open it.
                        </p>
                        <button
                            type="button"
                            onClick={onClose}
                            className="w-full rounded-md bg-neutral-100 px-4 py-2 text-sm font-medium text-neutral-900 hover:bg-neutral-200"
                        >
                            Close
                        </button>
                    </div>
                )}
            </div>
        </div>
    );
}

function ConfirmStep({
    confirmText,
    onConfirmTextChange,
    onConfirm,
    onCancel,
}: {
    confirmText: string;
    onConfirmTextChange: (value: string) => void;
    onConfirm: () => void;
    onCancel: () => void;
}) {
    const inputRef = useRef<HTMLInputElement>(null);
    const isValid = confirmText === CONFIRMATION_PHRASE;

    return (
        <div className="space-y-4">
            <h2 className="text-lg font-semibold text-red-400">
                This file will become plain text
            </h2>
            <p className="text-sm text-neutral-300">
                Once exported, this data permanently exits Raksaka&apos;s
                zero-knowledge protection. Anyone with the file and its password can
                read it, including if that password is ever shared or leaked. This
                cannot be undone after upload.
            </p>
            <label className="block space-y-1">
                <span className="text-xs text-neutral-400">
                    Type <span className="font-mono text-neutral-200">I UNDERSTAND</span>{' '}
                    to continue
                </span>
                <input
                    ref={inputRef}
                    type="text"
                    value={confirmText}
                    onChange={(e) => onConfirmTextChange(e.target.value)}
                    className="w-full rounded-md border border-neutral-700 bg-neutral-900 px-3 py-2 font-mono text-sm text-neutral-100"
                    autoComplete="off"
                    spellCheck={false}
                />
            </label>
            <div className="flex gap-2">
                <button
                    type="button"
                    onClick={onCancel}
                    className="flex-1 rounded-md bg-neutral-800 px-4 py-2 text-sm font-medium hover:bg-neutral-700"
                >
                    Cancel
                </button>
                <button
                    type="button"
                    disabled={!isValid}
                    onClick={onConfirm}
                    className="flex-1 rounded-md bg-red-600 px-4 py-2 text-sm font-medium text-white disabled:cursor-not-allowed disabled:bg-neutral-800 disabled:text-neutral-500"
                >
                    Continue
                </button>
            </div>
        </div>
    );
}

function PasswordStep({
    password,
    copied,
    onCopy,
    onContinue,
    onCancel,
}: {
    password: string;
    copied: boolean;
    onCopy: () => void;
    onContinue: () => void;
    onCancel: () => void;
}) {
    return (
        <div className="space-y-4">
            <h2 className="text-lg font-semibold">Your export password</h2>
            <p className="text-sm text-neutral-300">
                This password is shown once. Save it now — if you lose it, you will
                need to export again. It is not sent by email or SMS.
            </p>
            <div className="flex items-center gap-2 rounded-md border border-neutral-700 bg-neutral-900 px-3 py-2">
                <code className="flex-1 select-all break-all font-mono text-sm">
                    {password}
                </code>
                <button
                    type="button"
                    onClick={onCopy}
                    className="shrink-0 rounded bg-neutral-800 px-2 py-1 text-xs hover:bg-neutral-700"
                >
                    {copied ? 'Copied' : 'Copy'}
                </button>
            </div>
            <div className="flex gap-2">
                <button
                    type="button"
                    onClick={onCancel}
                    className="flex-1 rounded-md bg-neutral-800 px-4 py-2 text-sm font-medium hover:bg-neutral-700"
                >
                    Cancel
                </button>
                <button
                    type="button"
                    disabled={!copied}
                    onClick={onContinue}
                    className="flex-1 rounded-md bg-neutral-100 px-4 py-2 text-sm font-medium text-neutral-900 disabled:cursor-not-allowed disabled:bg-neutral-800 disabled:text-neutral-500"
                    title={copied ? undefined : 'Copy the password first'}
                >
                    Continue
                </button>
            </div>
        </div>
    );
}

function ReadyToUploadStep({
    onUpload,
    onCancel,
}: {
    onUpload: () => void;
    onCancel: () => void;
}) {
    return (
        <div className="space-y-4">
            <h2 className="text-lg font-semibold">Encrypted PDF ready</h2>
            <p className="text-sm text-neutral-300">
                Your PDF has been encrypted with AES-256 inside an isolated worker.
                Authorize Google Drive (limited to files created by Raksaka) to upload it.
            </p>
            <div className="flex gap-2">
                <button
                    type="button"
                    onClick={onCancel}
                    className="flex-1 rounded-md bg-neutral-800 px-4 py-2 text-sm font-medium hover:bg-neutral-700"
                >
                    Cancel
                </button>
                <button
                    type="button"
                    onClick={onUpload}
                    className="flex-1 rounded-md bg-neutral-100 px-4 py-2 text-sm font-medium text-neutral-900 hover:bg-neutral-200"
                >
                    Authorize &amp; Upload
                </button>
            </div>
        </div>
    );
}

function ProgressStep({ text }: { text: string }) {
    return (
        <div className="space-y-3 py-4 text-center">
            <p className="text-sm text-neutral-300">{text}</p>
            <p className="text-xs text-neutral-500">Do not close this window.</p>
        </div>
    );
}

function FailedStep({
    message,
    onRestart,
}: {
    message: string;
    onRestart: () => void;
}) {
    return (
        <div className="space-y-4">
            <h2 className="text-lg font-semibold text-red-400">Export failed</h2>
            <p className="text-sm text-neutral-300">{message}</p>
            <p className="text-xs text-neutral-500">
                Per Raksaka&apos;s export policy, this cannot be resumed. You&apos;ll
                need to start over.
            </p>
            <button
                type="button"
                onClick={onRestart}
                className="w-full rounded-md bg-neutral-100 px-4 py-2 text-sm font-medium text-neutral-900 hover:bg-neutral-200"
            >
                Start over
            </button>
        </div>
    );
}
