// @vitest-environment node
import { describe, expect, it } from 'vitest';
import { deriveAuthHashAndKekFromPassword, MIN_KDF_PARAMS } from '../argon2-client';
import { deriveAuthHashAndRawKek, importNonExtractableKek } from '../hkdf';

describe('HKDF and memory hygiene', () => {
    it('derives distinct auth hash and KEK from the same root key', async () => {
        const rootKey = new Uint8Array(new ArrayBuffer(32));
        rootKey.fill(0x42);

        const first = await deriveAuthHashAndRawKek(rootKey);
        const second = await deriveAuthHashAndRawKek(rootKey);

        expect(first.authHashHex).toHaveLength(64);
        expect(first.authHashHex).toBe(second.authHashHex);
        expect(Buffer.from(first.kekRawBytes).toString('hex')).not.toBe(first.authHashHex);
    });

    it('imports KEK as non-extractable and zeroes raw buffer immediately', async () => {
        const raw = new Uint8Array(new ArrayBuffer(32));
        raw.fill(0xab);

        const kek = await importNonExtractableKek(raw);

        expect(kek.extractable).toBe(false);
        expect(raw.every((b) => b === 0)).toBe(true);
    });
});

describe('KDF minimum floor validation', () => {
    const validSalt = '0123456789abcdef0123456789abcdef';

    it('rejects short or non-hex salts before spawning a worker', () => {
        expect(() => deriveAuthHashAndKekFromPassword('secret-passphrase', 'abcd')).toThrow(
            /invalid KDF salt/i,
        );
        expect(() =>
            deriveAuthHashAndKekFromPassword('secret-passphrase', 'z'.repeat(32)),
        ).toThrow(/invalid KDF salt/i);
    });

    it('rejects downgraded KDF parameters or unsupported algorithm', () => {
        expect(() =>
            deriveAuthHashAndKekFromPassword('secret-passphrase', validSalt, {
                algorithm: 'argon2id',
                memory_kib: MIN_KDF_PARAMS.memory_kib - 1,
                iterations: MIN_KDF_PARAMS.iterations,
                parallelism: MIN_KDF_PARAMS.parallelism,
            }),
        ).toThrow(/minimum security threshold/i);

        expect(() =>
            deriveAuthHashAndKekFromPassword('secret-passphrase', validSalt, {
                algorithm: 'argon2id',
                memory_kib: MIN_KDF_PARAMS.memory_kib,
                iterations: MIN_KDF_PARAMS.iterations - 1,
                parallelism: MIN_KDF_PARAMS.parallelism,
            }),
        ).toThrow(/minimum security threshold/i);

        expect(() =>
            deriveAuthHashAndKekFromPassword('secret-passphrase', validSalt, {
                algorithm: 'pbkdf2',
                memory_kib: MIN_KDF_PARAMS.memory_kib,
                iterations: MIN_KDF_PARAMS.iterations,
                parallelism: MIN_KDF_PARAMS.parallelism,
            }),
        ).toThrow(/Unsupported KDF algorithm/i);
    });
});
