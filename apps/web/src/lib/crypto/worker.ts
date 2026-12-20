/**
 * Argon2id + HKDF Web Worker
 *
 * Keeps both Argon2id and the HKDF split off the main thread so the raw Root
 * Key never leaves this isolated worker realm and is zeroed immediately after
 * deriving Auth Hash and raw KEK bytes (PRD section 3.4).
 */

import { argon2id } from 'hash-wasm';
import { deriveAuthHashAndRawKek } from './hkdf';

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
    | { id: string; ok: true; authHashHex: string; kekRawBuffer: ArrayBuffer }
    | { id: string; ok: false; error: string };

self.onmessage = async (event: MessageEvent<Argon2WorkerRequest>) => {
    const { id, password, salt, parallelism, iterations, memorySize, hashLength } = event.data;
    let rootKeyCopy: Uint8Array<ArrayBuffer> | null = null;

    try {
        const rootKey = await argon2id({
            password,
            salt,
            parallelism,
            iterations,
            memorySize,
            hashLength,
            outputType: 'binary',
        });

        // Copy into a dedicated ArrayBuffer-backed view so SubtleCrypto typing
        // is guaranteed and we can reliably wipe the buffer in finally.
        rootKeyCopy = new Uint8Array(new ArrayBuffer(rootKey.byteLength));
        rootKeyCopy.set(rootKey);
        rootKey.fill(0);

        const { authHashHex, kekRawBytes } = await deriveAuthHashAndRawKek(rootKeyCopy);
        const kekRawBuffer = kekRawBytes.buffer;

        const response: Argon2WorkerResponse = {
            id,
            ok: true,
            authHashHex,
            kekRawBuffer,
        };
        (self as unknown as Worker).postMessage(response, [kekRawBuffer]);
    } catch (err) {
        const response: Argon2WorkerResponse = {
            id,
            ok: false,
            error: err instanceof Error ? err.message : 'Unknown Argon2id error',
        };
        (self as unknown as Worker).postMessage(response);
    } finally {
        rootKeyCopy?.fill(0);
    }
};
