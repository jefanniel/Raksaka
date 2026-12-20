'use client';

import { useState } from 'react';
import Link from 'next/link';
import { useRouter } from 'next/navigation';
import { registerUser } from '@/lib/auth-client';

const MIN_MASTER_PASSWORD_LENGTH = 12;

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

        if (password.length < MIN_MASTER_PASSWORD_LENGTH) {
            setError(
                `Master password must be at least ${MIN_MASTER_PASSWORD_LENGTH} characters.`,
            );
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
        <main className="mx-auto flex min-h-screen w-full max-w-md flex-col justify-center px-6 py-16">
            <div className="space-y-4 rounded-xl border border-neutral-200 bg-white p-8 shadow-sm dark:border-neutral-800 dark:bg-neutral-900">
                <h1 className="text-2xl font-semibold tracking-tight">
                    Create your Raksaka vault
                </h1>
                <p className="text-sm text-neutral-600 dark:text-neutral-400">
                    Your Master Password never leaves this device. Losing it means your
                    vault cannot be recovered.
                </p>

                <form onSubmit={handleSubmit} className="space-y-4">
                    <label className="block space-y-1">
                        <span className="text-sm font-medium">Email</span>
                        <input
                            type="email"
                            required
                            autoComplete="email"
                            value={email}
                            onChange={(e) => setEmail(e.target.value)}
                            className="w-full rounded-md border border-neutral-300 bg-transparent px-3 py-2 text-sm dark:border-neutral-700"
                        />
                    </label>

                    <label className="block space-y-1">
                        <span className="text-sm font-medium">
                            Master Password (min. {MIN_MASTER_PASSWORD_LENGTH} characters)
                        </span>
                        <input
                            type="password"
                            required
                            minLength={MIN_MASTER_PASSWORD_LENGTH}
                            autoComplete="new-password"
                            value={password}
                            onChange={(e) => setPassword(e.target.value)}
                            className="w-full rounded-md border border-neutral-300 bg-transparent px-3 py-2 text-sm dark:border-neutral-700"
                        />
                    </label>

                    <label className="block space-y-1">
                        <span className="text-sm font-medium">Confirm Master Password</span>
                        <input
                            type="password"
                            required
                            minLength={MIN_MASTER_PASSWORD_LENGTH}
                            autoComplete="new-password"
                            value={confirmPassword}
                            onChange={(e) => setConfirmPassword(e.target.value)}
                            className="w-full rounded-md border border-neutral-300 bg-transparent px-3 py-2 text-sm dark:border-neutral-700"
                        />
                    </label>

                    {error && (
                        <p className="text-sm text-red-600 dark:text-red-400">{error}</p>
                    )}

                    <button
                        type="submit"
                        disabled={submitting}
                        className="w-full rounded-md bg-neutral-900 px-4 py-2.5 text-sm font-medium text-white hover:bg-neutral-800 disabled:opacity-60 dark:bg-neutral-100 dark:text-neutral-900 dark:hover:bg-neutral-200"
                    >
                        {submitting ? 'Setting up your vault...' : 'Create account'}
                    </button>
                </form>

                <p className="text-sm text-neutral-600 dark:text-neutral-400">
                    Already have an account?{' '}
                    <Link href="/login" className="underline hover:text-neutral-900 dark:hover:text-neutral-100">
                        Log in
                    </Link>
                </p>
            </div>
        </main>
    );
}
