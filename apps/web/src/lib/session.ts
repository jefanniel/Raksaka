import type { BackendKdfParams } from './crypto/argon2-client';

export type Session = {
    accessToken: string;
    refreshToken: string;
    userId: string;
    email: string;
    kdfSalt: string;
    kdfParams: BackendKdfParams;
    kek: CryptoKey;
    vaultKey: CryptoKey | null;
};

let currentSession: Session | null = null;

export function setSession(session: Session): void {
    currentSession = session;
}

export function getSession(): Session | null {
    return currentSession;
}

export function updateTokens(accessToken: string, refreshToken: string): void {
    if (!currentSession) {
        throw new Error('Cannot update tokens: no active session.');
    }
    currentSession = { ...currentSession, accessToken, refreshToken };
}

export function setVaultKey(vaultKey: CryptoKey): void {
    if (!currentSession) {
        throw new Error('Cannot set vault key: no active session.');
    }
    currentSession = { ...currentSession, vaultKey };
}

export function setKek(kek: CryptoKey): void {
    if (!currentSession) {
        throw new Error('Cannot set KEK: no active session.');
    }
    currentSession = { ...currentSession, kek };
}

export function clearSession(): void {
    currentSession = null;
}

export function isAuthenticated(): boolean {
    return currentSession !== null;
}
