/**
 * Argon2id Web Worker
 *
 * Why a dedicated Web Worker (not the main thread)?
 * - Argon2id is deliberately computationally expensive (that is the point,
 *   it makes brute-forcing costly). Running it on the main thread would
 *   freeze the UI for the entire duration.
 * - Extra isolation: heavy crypto work stays out of the same thread as UI code.
 */

import { argon2id } from 'hash-wasm';

export type Argon2WorkerRequest = {
    id: string;
    password: string;
    salt: string; // hex string
    parallelism: number;
    iterations: number;
    memorySize: number; // in KiB
    hashLength: number; // in bytes
};

export type Argon2WorkerResponse =
    | { id: string; ok: true; hash: string } // hash: hex string
    | { id: string; ok: false; error: string };

self.onmessage = async (event: MessageEvent<Argon2WorkerRequest>) => {
    const { id, password, salt, parallelism, iterations, memorySize, hashLength } = event.data;

    try {
        const hash = await argon2id({
            password,
            salt,
            parallelism,
            iterations,
            memorySize,
            hashLength,
            outputType: 'hex',
        });

        const response: Argon2WorkerResponse = { id, ok: true, hash };
        self.postMessage(response);
    } catch (err) {
        const response: Argon2WorkerResponse = {
            id,
            ok: false,
            error: err instanceof Error ? err.message : 'Unknown Argon2id error',
        };
        self.postMessage(response);
    }
};