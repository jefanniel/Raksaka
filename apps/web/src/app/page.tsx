import Link from 'next/link';

export default function Home() {
  return (
    <main className="mx-auto flex min-h-screen w-full max-w-xl flex-col justify-center px-6 py-16">
      <div className="space-y-6 rounded-xl border border-neutral-200 bg-white p-8 shadow-sm dark:border-neutral-800 dark:bg-neutral-900">
        <div className="space-y-2">
          <h1 className="text-3xl font-semibold tracking-tight">Raksaka</h1>
          <p className="text-sm text-neutral-600 dark:text-neutral-400">
            Zero-knowledge credential vault engine. Encryption and decryption
            happen entirely on your device; the backend only stores ciphertext.
          </p>
        </div>

        <div className="flex flex-col gap-3 sm:flex-row">
          <Link
            href="/login"
            className="flex-1 rounded-md bg-neutral-900 px-4 py-2.5 text-center text-sm font-medium text-white hover:bg-neutral-800 dark:bg-neutral-100 dark:text-neutral-900 dark:hover:bg-neutral-200"
          >
            Log in
          </Link>
          <Link
            href="/register"
            className="flex-1 rounded-md border border-neutral-300 px-4 py-2.5 text-center text-sm font-medium hover:bg-neutral-100 dark:border-neutral-700 dark:hover:bg-neutral-800"
          >
            Create vault
          </Link>
        </div>
      </div>
    </main>
  );
}
