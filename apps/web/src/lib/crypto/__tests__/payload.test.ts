// @vitest-environment node
import { describe, expect, it } from 'vitest';
import { decryptEntry, encryptEntry } from '../payload';

async function makeVaultKey(): Promise<CryptoKey> {
    return crypto.subtle.generateKey({ name: 'AES-GCM', length: 256 }, true, [
        'encrypt',
        'decrypt',
    ]);
}

async function encryptLegacyV1(vaultKey: CryptoKey, plaintext: string): Promise<string> {
    const iv = crypto.getRandomValues(new Uint8Array(new ArrayBuffer(12)));
    const encoded = new TextEncoder().encode(plaintext);
    const ctWithTag = await crypto.subtle.encrypt({ name: 'AES-GCM', iv }, vaultKey, encoded);
    const blob = new Uint8Array(1 + iv.length + ctWithTag.byteLength);
    blob[0] = 1;
    blob.set(iv, 1);
    blob.set(new Uint8Array(ctWithTag), 1 + iv.length);
    return Buffer.from(blob).toString('base64');
}

describe('payload encryption (ADR 0015)', () => {
    const ctx = {
        userId: '00000000-0000-0000-0000-000000000001',
        entryId: '11111111-1111-1111-1111-111111111111',
    };

    it('round-trips v2 encrypted payloads with matching AAD', async () => {
        const key = await makeVaultKey();
        const plaintext = JSON.stringify({
            label: 'Bank',
            username: 'alice',
            password: 'secret-password',
            notes: '2FA backup',
        });

        const encrypted = await encryptEntry(key, plaintext, ctx);
        const bytes = Buffer.from(encrypted, 'base64');
        expect(bytes[0]).toBe(2);

        const decrypted = await decryptEntry(key, encrypted, ctx);
        expect(decrypted).toBe(plaintext);
    });

    it('detects ciphertext swap across entries or users', async () => {
        const key = await makeVaultKey();
        const encrypted = await encryptEntry(key, 'secret', ctx);

        await expect(
            decryptEntry(key, encrypted, {
                userId: ctx.userId,
                entryId: '22222222-2222-2222-2222-222222222222',
            }),
        ).rejects.toThrow();

        await expect(
            decryptEntry(key, encrypted, {
                userId: '99999999-9999-9999-9999-999999999999',
                entryId: ctx.entryId,
            }),
        ).rejects.toThrow();
    });

    it('rejects tampered ciphertext or tampered version byte', async () => {
        const key = await makeVaultKey();
        const encrypted = await encryptEntry(key, 'secret', ctx);
        const tampered = Buffer.from(encrypted, 'base64');
        tampered[tampered.length - 1] ^= 0xff;
        await expect(
            decryptEntry(key, tampered.toString('base64'), ctx),
        ).rejects.toThrow();

        const flippedVersion = Buffer.from(encrypted, 'base64');
        flippedVersion[0] = 1;
        await expect(
            decryptEntry(key, flippedVersion.toString('base64'), ctx),
        ).rejects.toThrow();
    });

    it('rejects v2 payload when aadContext is omitted', async () => {
        const key = await makeVaultKey();
        const encrypted = await encryptEntry(key, 'secret', ctx);
        await expect(decryptEntry(key, encrypted)).rejects.toThrow(/AAD context/i);
    });

    it('decrypts legacy v1 payloads without AAD', async () => {
        const key = await makeVaultKey();
        const legacy = await encryptLegacyV1(key, 'legacy-secret');
        const decrypted = await decryptEntry(key, legacy, ctx);
        expect(decrypted).toBe('legacy-secret');
    });

    it('rejects unsupported payload version bytes', async () => {
        const key = await makeVaultKey();
        const encrypted = await encryptEntry(key, 'secret', ctx);
        const bad = Buffer.from(encrypted, 'base64');
        bad[0] = 99;
        await expect(decryptEntry(key, bad.toString('base64'), ctx)).rejects.toThrow(
            /Unsupported payload version/i,
        );
    });
});
