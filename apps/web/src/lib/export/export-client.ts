/**
 * Client wrapper around export-worker.ts (Pillar 3, ADR 0010).
 *
 * Spawns a fresh dedicated worker per export attempt and terminates it
 * unconditionally on success, error, worker crash, or 30-second timeout.
 */

import type { ExportWorkerEntry, ExportWorkerRequest, ExportWorkerResponse } from './export-worker';

const EXPORT_TIMEOUT_MS = 30_000;

export class ExportTimeoutError extends Error {
    constructor() {
        super('PDF export timed out');
        this.name = 'ExportTimeoutError';
    }
}

export class ExportFailedError extends Error {
    constructor(message: string) {
        super(message);
        this.name = 'ExportFailedError';
    }
}

export function runExport(
    vaultKey: CryptoKey,
    userId: string,
    entries: ExportWorkerEntry[],
    password: string,
    exportDateLabel: string,
): Promise<ArrayBuffer> {
    return new Promise((resolve, reject) => {
        const worker = new Worker(
            new URL('./export-worker.ts', import.meta.url),
            { type: 'module' },
        );

        let settled = false;

        const finish = (fn: () => void) => {
            if (settled) return;
            settled = true;
            clearTimeout(timer);
            worker.terminate();
            fn();
        };

        const timer = setTimeout(() => {
            finish(() => reject(new ExportTimeoutError()));
        }, EXPORT_TIMEOUT_MS);

        worker.onmessage = (event: MessageEvent<ExportWorkerResponse>) => {
            const data = event.data;
            if (data.type === 'success') {
                finish(() => resolve(data.pdfBytes));
            } else {
                finish(() => reject(new ExportFailedError(data.message)));
            }
        };

        worker.onerror = (event: ErrorEvent) => {
            finish(() => reject(new ExportFailedError(event.message || 'Export worker error')));
        };

        const request: ExportWorkerRequest = {
            type: 'export',
            vaultKey,
            userId,
            entries,
            password,
            exportDateLabel,
        };
        worker.postMessage(request);
    });
}
