/**
 * Argon2id + HKDF Client Bridge
 *
 * Spawns a fresh isolated Web Worker per derivation call, validates any
 * server-supplied KDF parameters against strict client-side minimum floors
 * (preventing KDF downgrade attacks), imports the returned raw KEK buffer as a
 * non-extractable CryptoKey (immediately zeroing the raw bytes), and
 * unconditionally terminates the worker so no Root Key material lingers in
 * memory (PRD section 3.4).
 */

import type { Argon2WorkerRequest, Argon2WorkerResponse } from './worker';
import { importNonExtractableKek, type DerivedKeys } from './hkdf';

export const ARGON2_PARAMS = {
    parallelism: 1,
    iterations: 3,
    memorySize: 65536, // 64 MiB, in KiB
    hashLength: 32, // 256-bit Root Key
} as const;

export const MIN_KDF_PARAMS = {
    memory_kib: 65536,
    iterations: 3,
    parallelism: 1,
    minSaltHexLength: 32, // 16 random bytes
} as const;

export type BackendKdfParams = {
    algorithm?: string;
    memory_kib: number;
    iterations: number;
    parallelism: number;
};

function validateKdfInputs(saltHex: string, backendParams?: BackendKdfParams): void {
    if (saltHex.length < MIN_KDF_PARAMS.minSaltHexLength || !/^[0-9a-fA-F]+$/.test(saltHex)) {
        throw new Error('Server returned invalid KDF salt parameters.');
    }

    if (!backendParams) return;

    if (backendParams.algorithm && backendParams.algorithm !== 'argon2id') {
        throw new Error(`Unsupported KDF algorithm: ${backendParams.algorithm}`);
    }

    if (
        !Number.isInteger(backendParams.memory_kib) ||
        backendParams.memory_kib < MIN_KDF_PARAMS.memory_kib ||
        !Number.isInteger(backendParams.iterations) ||
        backendParams.iterations < MIN_KDF_PARAMS.iterations ||
        !Number.isInteger(backendParams.parallelism) ||
        backendParams.parallelism < MIN_KDF_PARAMS.parallelism
    ) {
        throw new Error('Server returned KDF parameters below the minimum security threshold.');
    }
}

/**
 * Runs Argon2id + HKDF inside a fresh Web Worker and returns the Auth Hash
 * (hex) and a non-extractable KEK CryptoKey. The worker is always terminated
 * once the call settles.
 */
export function deriveAuthHashAndKekFromPassword(
    password: string,
    saltHex: string,
    backendParams?: BackendKdfParams,
): Promise<DerivedKeys> {
    validateKdfInputs(saltHex, backendParams);

    const params = backendParams
        ? {
              parallelism: backendParams.parallelism,
              iterations: backendParams.iterations,
              memorySize: backendParams.memory_kib,
              hashLength: ARGON2_PARAMS.hashLength,
          }
        : ARGON2_PARAMS;

    return new Promise((resolve, reject) => {
        const w = new Worker(new URL('./worker.ts', import.meta.url));
        const id = crypto.randomUUID();

        const cleanup = () => {
            w.removeEventListener('message', handleMessage);
            w.removeEventListener('error', handleError);
            w.terminate();
        };

        const handleMessage = async (event: MessageEvent<Argon2WorkerResponse>) => {
            if (event.data.id !== id) return;

            cleanup();

            if (!event.data.ok) {
                reject(new Error(event.data.error));
                return;
            }

            try {
                const kekRawBytes = new Uint8Array(event.data.kekRawBuffer);
                const kek = await importNonExtractableKek(kekRawBytes);
                resolve({ authHashHex: event.data.authHashHex, kek });
            } catch (err) {
                reject(err instanceof Error ? err : new Error('Failed to import KEK.'));
            }
        };

        const handleError = (event: ErrorEvent) => {
            cleanup();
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
