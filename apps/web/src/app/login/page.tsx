/**
 * Login page.
 *
 * Wires the login form to loginUser() in auth-client.ts (fetches kdf_salt,
 * re-derives Root Key/Auth Hash/KEK, authenticates against the backend),
 * then stores the resulting session in-memory via session.ts.
 *
 * Note: this page only establishes the session and holds the KEK. The
 * Vault Key itself is fetched + unwrapped on the vault page, since that
 * requires a separate call to retrieve `wrapped_vault_key`, which is not
 * part of the /auth/login response.
 */

'use client';

import { useState } from 'react';
import { useRouter, useSearchParams } from 'next/navigation';
import { loginUser } from '@/lib/auth-client';
import { setSession } from '@/lib/session';

export default function LoginPage() {
    const router = useRouter();
    const searchParams = useSearchParams();
    const justRegistered = searchParams.get('registered') === '1';
    const passwordChanged = searchParams.get('password_changed') === '1';

    const [email, setEmail] = useState('');
    const [password, setPassword] = useState('');
    const [error, setError] = useState<string | null>(null);
    const [submitting, setSubmitting] = useState(false);

    async function handleSubmit(e: React.FormEvent) {
        e.preventDefault();
        setError(null);
        setSubmitting(true);

        try {
            const result = await loginUser(email, password);
            setSession({
                accessToken: result.accessToken,
                refreshToken: result.refreshToken,
                userId: result.userId,
                kek: result.kek,
                vaultKey: null,
            });
            router.push('/vault');
        } catch (err) {
            setError(err instanceof Error ? err.message : 'Login failed.');
        } finally {
            setSubmitting(false);
            setPassword('');
        }
    }

    return (
        <main style={{ maxWidth: 400, margin: '64px auto', padding: 24 }}>
            <h1>Log in to Raksaka</h1>

            {justRegistered && (
                <p style={{ color: 'seagreen', fontSize: 14 }}>
                    Account created. Log in with your Master Password to continue.
                </p>
            )}

            {passwordChanged && (
                <p style={{ color: 'seagreen', fontSize: 14 }}>
                    Master Password updated. Please log in with your new password.
                </p>
            )}

            <form onSubmit={handleSubmit} style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
                <label>
                    Email
                    <input
                        type="email"
                        required
                        value={email}
                        onChange={(e) => setEmail(e.target.value)}
                        style={{ width: '100%', padding: 8, marginTop: 4 }}
                    />
                </label>

                <label>
                    Master Password
                    <input
                        type="password"
                        required
                        value={password}
                        onChange={(e) => setPassword(e.target.value)}
                        style={{ width: '100%', padding: 8, marginTop: 4 }}
                    />
                </label>

                {error && <p style={{ color: 'crimson', fontSize: 14 }}>{error}</p>}

                <button type="submit" disabled={submitting} style={{ padding: 10 }}>
                    {submitting ? 'Unlocking vault...' : 'Log in'}
                </button>
            </form>

            <p style={{ fontSize: 14, marginTop: 16 }}>
                No account yet? <a href="/register">Create one</a>
            </p>
        </main>
    );
}