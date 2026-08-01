'use client';

import { useState } from 'react';
import { useRouter } from 'next/navigation';
import { registerUser } from '@/lib/auth-client';

export default function RegisterPage() {
    const router = useRouter();
    const [email, setEmail] = useState('');
    const [password, setPassword] = useState('');
    const [confirmPassword, setConfirmPassword] = useState('');
    const [error, setError] = useState<string | null>(null);
    const [submitting, setSubmitting] = useState(false);

    async function handleSubmit(e: React.FormEvent) {
        e.preventDefault();
        setError(null);

        if (password !== confirmPassword) {
            setError('Passwords do not match.');
            return;
        }

        if (password.length < 8) {
            setError('Master password must be at least 8 characters.');
            return;
        }

        setSubmitting(true);
        try {
            await registerUser(email, password);
            router.push('/login?registered=1');
        } catch (err) {
            setError(err instanceof Error ? err.message : 'Registration failed.');
        } finally {
            setSubmitting(false);
            setPassword('');
            setConfirmPassword('');
        }
    }

    return (
        <main style={{ maxWidth: 400, margin: '64px auto', padding: 24 }}>
            <h1>Create your Raksaka vault</h1>
            <p style={{ color: '#666', fontSize: 14 }}>
                Your Master Password never leaves this device. Losing it means your vault cannot be
                recovered.
            </p>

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

                <label>
                    Confirm Master Password
                    <input
                        type="password"
                        required
                        value={confirmPassword}
                        onChange={(e) => setConfirmPassword(e.target.value)}
                        style={{ width: '100%', padding: 8, marginTop: 4 }}
                    />
                </label>

                {error && <p style={{ color: 'crimson', fontSize: 14 }}>{error}</p>}

                <button type="submit" disabled={submitting} style={{ padding: 10 }}>
                    {submitting ? 'Setting up your vault...' : 'Create account'}
                </button>
            </form>

            <p style={{ fontSize: 14, marginTop: 16 }}>
                Already have an account? <a href="/login">Log in</a>
            </p>
        </main>
    );
}