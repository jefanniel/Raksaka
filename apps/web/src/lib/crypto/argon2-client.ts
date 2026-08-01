/**
 * Argon2id Client Bridge
 *
 * Bridge from the main thread to worker.ts. Web Workers only communicate
 * via postMessage (async, message-based), not regular function calls. This
 * file wraps that into a Promise so it can be used like a normal async
 * function:
 *
 *   const hash = await deriveRootKeyHex(password, salt);
 *
 * Cost parameters (parallelism/iterations/memorySize) MUST match exactly
 * between:
 * - the real path (actual login/register)
 * - the dummy path (the /auth/salt endpoint when the email is not found,
 *   see PRD section 3.5)
 * If they differ, the timing-attack mitigation the PRD relies on is
 * effectively undone.
 */

import type { Argon2WorkerRequest, Argon2WorkerResponse } from './worker';

// Argon2id cost parameters. This is the SINGLE SOURCE OF TRUTH for these
// numbers; the /auth/salt dummy-hash endpoint must use the exact same values.
export const ARGON2_PARAMS = {
    parallelism: 1,
    iterations: 3,
    memorySize: 65536, // 64 MiB, in KiB
    hashLength: 32, // 256-bit Root Key
} as const;

let worker: Worker | null = null;

function getWorker(): Worker {
    if (!worker) {
        worker = new Worker(new URL('./worker.ts', import.meta.url));
    }
    return worker;
}

// Shape of kdf_params as returned by the backend's /auth/salt endpoint
// (see SaltResponse / DEFAULT_KDF_PARAMS in the API). Field names differ
// from ARGON2_PARAMS (snake_case, memory_kib vs memorySize) since they come
// straight off the wire.
export type BackendKdfParams = {
    memory_kib: number;
    iterations: number;
    parallelism: number;
};

/**
 * Runs Argon2id in the Web Worker and returns the Root Key as a hex string.
 *
 * By default uses ARGON2_PARAMS (the client's own defaults, used at
 * registration time when there is no account to fetch params from yet). At
 * login time, callers should instead pass the kdf_params returned by
 * /auth/salt, so accounts created under older cost parameters (e.g. after a
 * future migration) still derive the correct Root Key instead of silently
 * using the client's current defaults.
 *
 * IMPORTANT: the caller is responsible for dropping the reference to
 * `password` as soon as this resolves. JS strings are immutable so they
 * cannot truly be overwritten in memory, but at minimum it should not be
 * held onto longer than necessary.
 */
export function deriveRootKeyHex(
    password: string,
    saltHex: string,
    backendParams?: BackendKdfParams,
): Promise<string> {
    const params = backendParams
        ? {
            parallelism: backendParams.parallelism,
            iterations: backendParams.iterations,
            memorySize: backendParams.memory_kib,
            hashLength: ARGON2_PARAMS.hashLength,
        }
        : ARGON2_PARAMS;

    return new Promise((resolve, reject) => {
        const w = getWorker();
        const id = crypto.randomUUID();

        const handleMessage = (event: MessageEvent<Argon2WorkerResponse>) => {
            if (event.data.id !== id) return; // not the response for our request, ignore

            w.removeEventListener('message', handleMessage);
            w.removeEventListener('error', handleError);

            if (event.data.ok) {
                resolve(event.data.hash);
            } else {
                reject(new Error(event.data.error));
            }
        };

        // Without this, a worker construction/script-load failure (e.g. wrong
        // path, blocked by CSP) causes the returned Promise to hang forever
        // instead of rejecting, since no 'message' event will ever arrive.
        const handleError = (event: ErrorEvent) => {
            w.removeEventListener('message', handleMessage);
            w.removeEventListener('error', handleError);
            reject(new Error(`Argon2id worker failed to run: ${event.message}`));
        };

        w.addEventListener('message', handleMessage);
        w.addEventListener('error', handleError);

        const request: Argon2WorkerRequest = {
            id,
            password,
            salt: saltHex,
            ...params,
        };

        w.postMessage(request);
    });
}

/**
 * Tears down the worker instance. Call this on component unmount if needed
 * to free resources, though for a single-page-flow this is usually optional.
 */
export function terminateArgon2Worker(): void {
    worker?.terminate();
    worker = null;
}