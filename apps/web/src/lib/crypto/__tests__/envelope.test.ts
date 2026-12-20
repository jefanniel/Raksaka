// @vitest-environment node
import { describe, expect, it } from 'vitest';
import {
    generateVaultKey,
    packWrappedVaultKey,
    rewrapVaultKey,
    unpackWrappedVaultKey,
    unwrapVaultKey,
    wrapVaultKey,
} from '../envelope';

async function makeKek(): Promise<CryptoKey> {
    return crypto.subtle.generateKey({ name: 'AES-GCM', length: 256 }, false, [
        'wrapKey',
        'unwrapKey',
    ]);
}

async function wrapLegacyV1(vaultKey: CryptoKey, kek: CryptoKey): Promise<string> {
    const iv = crypto.getRandomValues(new Uint8Array(new ArrayBuffer(12)));
    const wrapped = await crypto.subtle.wrapKey('raw', vaultKey, kek, {
        name: 'AES-GCM',
        iv,
    });
    const blob = new Uint8Array(12 + wrapped.byteLength);
    blob.set(iv, 0);
    blob.set(new Uint8Array(wrapped), 12);
    return Buffer.from(blob).toString('base64');
}

describe('envelope encryption (ADR 0001, ADR 0015)', () => {
    const aad = {
        email: 'Alice@Example.COM',
        kdfSalt: '0123456789abcdef0123456789abcdef',
    };

    it('packs v2 wrapped keys as 61 bytes and unwraps with normalized email AAD', async () => {
        const kek = await makeKek();
        const dek = await generateVaultKey();

        const wrapped = await wrapVaultKey(dek, kek, aad);
        const packed = packWrappedVaultKey(wrapped.wrappedKeyHex, wrapped.ivHex);
        const raw = Buffer.from(packed, 'base64');
        expect(raw.length).toBe(61);
        expect(raw[0]).toBe(2);

        const unpacked = unpackWrappedVaultKey(packed);
        expect(unpacked.version).toBe(2);

        const unwrappedDek = await unwrapVaultKey(
            unpacked.wrappedKeyHex,
            unpacked.ivHex,
            kek,
            {
                version: unpacked.version,
                aadContext: { email: '  alice@example.com ', kdfSalt: aad.kdfSalt },
            },
        );
        expect(unwrappedDek.extractable).toBe(false);
    });

    it('rejects v2 unwrap when email or kdfSalt differs', async () => {
        const kek = await makeKek();
        const dek = await generateVaultKey();
        const wrapped = await wrapVaultKey(dek, kek, aad);

        await expect(
            unwrapVaultKey(wrapped.wrappedKeyHex, wrapped.ivHex, kek, {
                version: 2,
                aadContext: { email: 'mallory@example.com', kdfSalt: aad.kdfSalt },
            }),
        ).rejects.toThrow();

        await expect(
            unwrapVaultKey(wrapped.wrappedKeyHex, wrapped.ivHex, kek, {
                version: 2,
                aadContext: { email: aad.email, kdfSalt: 'fedcba9876543210fedcba9876543210' },
            }),
        ).rejects.toThrow();
    });

    it('supports legacy 60-byte v1 wrapped keys and upgrades to v2 on rewrap', async () => {
        const oldKek = await makeKek();
        const newKek = await makeKek();
        const dek = await generateVaultKey();
        const sample = new TextEncoder().encode('check-same-dek');
        const iv = crypto.getRandomValues(new Uint8Array(new ArrayBuffer(12)));
        const ct = await crypto.subtle.encrypt({ name: 'AES-GCM', iv }, dek, sample);

        const legacyPacked = await wrapLegacyV1(dek, oldKek);
        expect(Buffer.from(legacyPacked, 'base64').length).toBe(60);

        const unpackedV1 = unpackWrappedVaultKey(legacyPacked);
        expect(unpackedV1.version).toBe(1);

        const newAad = {
            email: 'alice@example.com',
            kdfSalt: 'abcdef0123456789abcdef0123456789',
        };
        const rewrapped = await rewrapVaultKey(unpackedV1, oldKek, aad, newKek, newAad);
        expect(rewrapped.version).toBe(2);

        const upgradedDek = await unwrapVaultKey(
            rewrapped.wrappedKeyHex,
            rewrapped.ivHex,
            newKek,
            { version: 2, aadContext: newAad },
        );
        const decrypted = await crypto.subtle.decrypt(
            { name: 'AES-GCM', iv },
            upgradedDek,
            ct,
        );
        expect(new TextDecoder().decode(decrypted)).toBe('check-same-dek');
    });

    it('rejects malformed wrapped vault key lengths', () => {
        const bad = Buffer.alloc(40).toString('base64');
        expect(() => unpackWrappedVaultKey(bad)).toThrow(/Unsupported wrapped vault key format/i);
    });
});
