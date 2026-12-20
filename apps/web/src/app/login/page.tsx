'use client';

import { Suspense, useState } from 'react';
import Link from 'next/link';
import { useRouter, useSearchParams } from 'next/navigation';
import { loginUser } from '@/lib/auth-client';
import { setSession } from '@/lib/session';

function LoginForm() {
    const router = useRouter();
    const searchParams = useSearchParams();
    const justRegistered = searchParams.get('registered') === '1';
    const passwordChanged = searchParams.get('password_changed') === '1';
    const sessionExpired = searchParams.get('expired') === '1';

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
                email: result.email,
                kdfSalt: result.kdfSalt,
                kdfParams: result.kdfParams,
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
        <main className="mx-auto flex min-h-screen w-full max-w-md flex-col justify-center px-6 py-16">
            <div className="space-y-4 rounded-xl border border-neutral-200 bg-white p-8 shadow-sm dark:border-neutral-800 dark:bg-neutral-900">
                <h1 className="text-2xl font-semibold tracking-tight">
                    Log in to Raksaka
                </h1>

                {justRegistered && (
                    <p className="rounded-md bg-emerald-50 px-3 py-2 text-sm text-emerald-700 dark:bg-emerald-950/50 dark:text-emerald-300">
                        Account created. Log in with your Master Password to continue.
                    </p>
                )}

                {passwordChanged && (
                    <p className="rounded-md bg-emerald-50 px-3 py-2 text-sm text-emerald-700 dark:bg-emerald-950/50 dark:text-emerald-300">
                        Master Password updated. Please log in with your new password.
                    </p>
                )}

                {sessionExpired && (
                    <p className="rounded-md bg-amber-50 px-3 py-2 text-sm text-amber-800 dark:bg-amber-950/50 dark:text-amber-300">
                        Your session expired. Please log in again to unlock your vault.
                    </p>
                )}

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
                        <span className="text-sm font-medium">Master Password</span>
                        <input
                            type="password"
                            required
                            autoComplete="current-password"
                            value={password}
                            onChange={(e) => setPassword(e.target.value)}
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
                        {submitting ? 'Unlocking vault...' : 'Log in'}
                    </button>
                </form>

                <p className="text-sm text-neutral-600 dark:text-neutral-400">
                    No account yet?{' '}
                    <Link href="/register" className="underline hover:text-neutral-900 dark:hover:text-neutral-100">
                        Create one
                    </Link>
                </p>
            </div>
        </main>
    );
}

export default function LoginPage() {
    return (
        <Suspense
            fallback={
                <main className="mx-auto flex min-h-screen w-full max-w-md flex-col justify-center px-6 py-16">
                    <p className="text-sm text-neutral-500">Loading...</p>
                </main>
            }
        >
            <LoginForm />
        </Suspense>
    );
}
