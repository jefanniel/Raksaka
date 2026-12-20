/**
 * Vault page.
 *
 * On mount: verifies an active session exists, fetches and unwraps the Vault
 * Key (with v2 AAD bound to email + kdfSalt, ADR 0015), and loads categories
 * and entries.
 *
 * HITL enforcement (PRD 4.4 / ADR 0004): selecting an entry only triggers a
 * confirmation prompt before calling retrieveEntry().
 *
 * Revealed credentials are masked by default, offer one-click copy, support
 * audited Edit/Delete, and auto-hide after 30 seconds (paused while editing).
 *
 * Export (Pillar 3, PRD 5 / ADR 0008-0011): entries selected via checkbox are
 * exported through ExportModal, which passes only ciphertext and the CryptoKey
 * into the isolated export worker.
 */

'use client';

import { useCallback, useEffect, useState } from 'react';
import { useRouter } from 'next/navigation';
import { getSession, setVaultKey, clearSession } from '@/lib/session';
import { SessionExpiredError } from '@/lib/api-client';
import { rotatePassword } from '@/lib/auth-client';
import {
    fetchAndUnwrapVaultKey,
    fetchCategories,
    listEntries,
    queryVault,
    createEntry,
    retrieveEntry,
    updateEntry,
    deleteEntry,
    type Category,
    type EntryCandidate,
    type EntryPlaintext,
    type MatchConfidence,
} from '@/lib/vault-client';
import { ExportModal } from '@/components/export/ExportModal';

const MIN_MASTER_PASSWORD_LENGTH = 12;
const AUTO_HIDE_SECONDS = 30;

type RevealedEntry = {
    uuid: string;
    categoryLabel: string;
    plaintext: EntryPlaintext;
};

export default function VaultPage() {
    const router = useRouter();

    const [loading, setLoading] = useState(true);
    const [error, setError] = useState<string | null>(null);

    const [categories, setCategories] = useState<Category[]>([]);
    const [entries, setEntries] = useState<EntryCandidate[]>([]);
    const [allEntries, setAllEntries] = useState<EntryCandidate[]>([]);
    const [searchPrompt, setSearchPrompt] = useState('');
    const [searching, setSearching] = useState(false);
    const [searchActive, setSearchActive] = useState(false);
    const [searchConfidence, setSearchConfidence] = useState<MatchConfidence | null>(null);
    const [aiUnavailableNotice, setAiUnavailableNotice] = useState(false);

    // Add-entry form state
    const [showAddForm, setShowAddForm] = useState(false);
    const [newEntryLabel, setNewEntryLabel] = useState('');
    const [newEntryUsername, setNewEntryUsername] = useState('');
    const [newEntryPassword, setNewEntryPassword] = useState('');
    const [newEntryNotes, setNewEntryNotes] = useState('');
    const [newEntryCategoryId, setNewEntryCategoryId] = useState('');
    const [submittingEntry, setSubmittingEntry] = useState(false);

    // HITL confirmation + revealed entry state
    const [pendingConfirmEntry, setPendingConfirmEntry] = useState<EntryCandidate | null>(null);
    const [revealedEntry, setRevealedEntry] = useState<RevealedEntry | null>(null);
    const [revealing, setRevealing] = useState(false);
    const [showPassword, setShowPassword] = useState(false);
    const [copiedField, setCopiedField] = useState<'username' | 'password' | null>(null);
    const [secondsLeft, setSecondsLeft] = useState(AUTO_HIDE_SECONDS);

    // Edit & Delete state
    const [isEditing, setIsEditing] = useState(false);
    const [editLabel, setEditLabel] = useState('');
    const [editCategoryId, setEditCategoryId] = useState('');
    const [editUsername, setEditUsername] = useState('');
    const [editPassword, setEditPassword] = useState('');
    const [editNotes, setEditNotes] = useState('');
    const [savingEdit, setSavingEdit] = useState(false);
    const [pendingDeleteEntry, setPendingDeleteEntry] = useState<RevealedEntry | null>(null);
    const [deleting, setDeleting] = useState(false);

    // Password rotation state
    const [showRotateForm, setShowRotateForm] = useState(false);
    const [currentMasterPassword, setCurrentMasterPassword] = useState('');
    const [newMasterPassword, setNewMasterPassword] = useState('');
    const [confirmNewMasterPassword, setConfirmNewMasterPassword] = useState('');
    const [rotating, setRotating] = useState(false);

    // Export selection + modal state
    const [selectedUuids, setSelectedUuids] = useState<Set<string>>(new Set());
    const [exportModalOpen, setExportModalOpen] = useState(false);

    const handleSessionExpired = useCallback(() => {
        clearSession();
        router.push('/login?expired=1');
    }, [router]);

    const hideRevealedEntry = useCallback(() => {
        setRevealedEntry(null);
        setShowPassword(false);
        setCopiedField(null);
        setIsEditing(false);
        setSecondsLeft(AUTO_HIDE_SECONDS);
    }, []);

    useEffect(() => {
        async function init() {
            const session = getSession();
            if (!session) {
                router.push('/login');
                return;
            }

            try {
                let vaultKey = session.vaultKey;
                if (!vaultKey) {
                    vaultKey = await fetchAndUnwrapVaultKey(session.accessToken, session.kek, {
                        email: session.email,
                        kdfSalt: session.kdfSalt,
                    });
                    setVaultKey(vaultKey);
                }

                const [cats, ents] = await Promise.all([
                    fetchCategories(session.accessToken),
                    listEntries(session.accessToken),
                ]);
                setCategories(cats);
                setAllEntries(ents);
                setEntries(ents);
                if (cats.length > 0) setNewEntryCategoryId(cats[0].id);
            } catch (err) {
                if (err instanceof SessionExpiredError) {
                    handleSessionExpired();
                    return;
                }
                setError(err instanceof Error ? err.message : 'Failed to load vault.');
            } finally {
                setLoading(false);
            }
        }

        init();
        // eslint-disable-next-line react-hooks/exhaustive-deps
    }, []);

    // Auto-hide revealed credentials after AUTO_HIDE_SECONDS (paused during edit).
    useEffect(() => {
        if (!revealedEntry || isEditing || pendingDeleteEntry) return;

        const interval = setInterval(() => {
            setSecondsLeft((prev) => {
                if (prev <= 1) {
                    clearInterval(interval);
                    setRevealedEntry(null);
                    setShowPassword(false);
                    setCopiedField(null);
                    return AUTO_HIDE_SECONDS;
                }
                return prev - 1;
            });
        }, 1000);

        return () => clearInterval(interval);
    }, [revealedEntry, isEditing, pendingDeleteEntry]);

    // Clear transient "Copied" indicator after 2 seconds.
    useEffect(() => {
        if (!copiedField) return;
        const timer = setTimeout(() => setCopiedField(null), 2000);
        return () => clearTimeout(timer);
    }, [copiedField]);

    async function refreshEntries() {
        const session = getSession();
        if (!session) {
            handleSessionExpired();
            return;
        }
        const ents = await listEntries(session.accessToken);
        setAllEntries(ents);
        setEntries(ents);
        setSearchActive(false);
        setSearchPrompt('');
        setSearchConfidence(null);
        setAiUnavailableNotice(false);
        setSelectedUuids(new Set());
    }

    async function handleAddEntry(e: React.FormEvent) {
        e.preventDefault();
        const session = getSession();
        if (!session || !session.vaultKey) return;

        setSubmittingEntry(true);
        setError(null);
        try {
            await createEntry(
                session.accessToken,
                session.vaultKey,
                session.userId,
                newEntryCategoryId,
                {
                    label: newEntryLabel,
                    username: newEntryUsername,
                    password: newEntryPassword,
                    notes: newEntryNotes.trim() ? newEntryNotes : undefined,
                },
            );
            setNewEntryLabel('');
            setNewEntryUsername('');
            setNewEntryPassword('');
            setNewEntryNotes('');
            setShowAddForm(false);
            await refreshEntries();
        } catch (err) {
            if (err instanceof SessionExpiredError) {
                handleSessionExpired();
                return;
            }
            setError(err instanceof Error ? err.message : 'Failed to create entry.');
        } finally {
            setSubmittingEntry(false);
        }
    }

    async function handleSearch(e: React.FormEvent) {
        e.preventDefault();
        const session = getSession();
        if (!session || !searchPrompt.trim()) return;

        setSearching(true);
        setError(null);
        setAiUnavailableNotice(false);
        setSearchConfidence(null);
        setSelectedUuids(new Set());
        try {
            const result = await queryVault(session.accessToken, searchPrompt.trim());
            setSearchConfidence(result.confidence);
            if (result.aiUnavailable) {
                setAiUnavailableNotice(true);
                setEntries(allEntries);
            } else {
                setEntries(result.candidates);
            }
            setSearchActive(true);
        } catch (err) {
            if (err instanceof SessionExpiredError) {
                handleSessionExpired();
                return;
            }
            setError(err instanceof Error ? err.message : 'Search failed.');
        } finally {
            setSearching(false);
        }
    }

    function handleClearSearch() {
        setSearchPrompt('');
        setSearchActive(false);
        setSearchConfidence(null);
        setAiUnavailableNotice(false);
        setEntries(allEntries);
        setSelectedUuids(new Set());
    }

    function handleEntryClick(entry: EntryCandidate) {
        hideRevealedEntry();
        setPendingConfirmEntry(entry);
    }

    async function handleConfirmReveal() {
        const session = getSession();
        if (!session || !session.vaultKey || !pendingConfirmEntry) return;

        const target = pendingConfirmEntry;
        setRevealing(true);
        setError(null);
        try {
            const plaintext = await retrieveEntry(
                session.accessToken,
                session.vaultKey,
                session.userId,
                target.uuid,
            );
            setRevealedEntry({
                uuid: target.uuid,
                categoryLabel: target.categoryLabel,
                plaintext,
            });
            setShowPassword(false);
            setCopiedField(null);
            setIsEditing(false);
            setSecondsLeft(AUTO_HIDE_SECONDS);
            setPendingConfirmEntry(null);
        } catch (err) {
            if (err instanceof SessionExpiredError) {
                handleSessionExpired();
                return;
            }
            setError(err instanceof Error ? err.message : 'Failed to retrieve entry.');
            setPendingConfirmEntry(null);
        } finally {
            setRevealing(false);
        }
    }

    async function handleCopy(field: 'username' | 'password', value: string) {
        try {
            await navigator.clipboard.writeText(value);
            setCopiedField(field);
        } catch {
            setError('Could not copy to clipboard.');
        }
    }

    function handleStartEdit() {
        if (!revealedEntry) return;
        const matchedCat = categories.find((c) => c.label === revealedEntry.categoryLabel);
        setEditLabel(revealedEntry.plaintext.label);
        setEditCategoryId(matchedCat?.id ?? categories[0]?.id ?? '');
        setEditUsername(revealedEntry.plaintext.username);
        setEditPassword(revealedEntry.plaintext.password);
        setEditNotes(revealedEntry.plaintext.notes ?? '');
        setIsEditing(true);
        setError(null);
    }

    async function handleSaveEdit(e: React.FormEvent) {
        e.preventDefault();
        const session = getSession();
        if (!session || !session.vaultKey || !revealedEntry) return;

        const updatedPlaintext: EntryPlaintext = {
            label: editLabel,
            username: editUsername,
            password: editPassword,
            notes: editNotes.trim() ? editNotes : undefined,
        };

        setSavingEdit(true);
        setError(null);
        try {
            await updateEntry(
                session.accessToken,
                session.vaultKey,
                session.userId,
                revealedEntry.uuid,
                editCategoryId,
                updatedPlaintext,
            );
            const newCategoryLabel =
                categories.find((c) => c.id === editCategoryId)?.label ??
                revealedEntry.categoryLabel;
            setRevealedEntry({
                uuid: revealedEntry.uuid,
                categoryLabel: newCategoryLabel,
                plaintext: updatedPlaintext,
            });
            setIsEditing(false);
            setShowPassword(false);
            setSecondsLeft(AUTO_HIDE_SECONDS);
            await refreshEntries();
        } catch (err) {
            if (err instanceof SessionExpiredError) {
                handleSessionExpired();
                return;
            }
            setError(err instanceof Error ? err.message : 'Failed to update entry.');
        } finally {
            setSavingEdit(false);
        }
    }

    async function handleConfirmDelete() {
        const session = getSession();
        if (!session || !pendingDeleteEntry) return;

        setDeleting(true);
        setError(null);
        try {
            await deleteEntry(session.accessToken, pendingDeleteEntry.uuid);
            setPendingDeleteEntry(null);
            hideRevealedEntry();
            await refreshEntries();
        } catch (err) {
            if (err instanceof SessionExpiredError) {
                handleSessionExpired();
                return;
            }
            setError(err instanceof Error ? err.message : 'Failed to delete entry.');
            setPendingDeleteEntry(null);
        } finally {
            setDeleting(false);
        }
    }

    function handleLogout() {
        clearSession();
        router.push('/login');
    }

    async function handleRotatePassword(e: React.FormEvent) {
        e.preventDefault();
        setError(null);

        if (newMasterPassword !== confirmNewMasterPassword) {
            setError('New passwords do not match.');
            return;
        }
        if (newMasterPassword.length < MIN_MASTER_PASSWORD_LENGTH) {
            setError(
                `New master password must be at least ${MIN_MASTER_PASSWORD_LENGTH} characters.`,
            );
            return;
        }

        const session = getSession();
        if (!session) {
            router.push('/login');
            return;
        }

        setRotating(true);
        try {
            await rotatePassword(
                session.accessToken,
                session.email,
                session.kdfSalt,
                session.kdfParams,
                session.kek,
                currentMasterPassword,
                newMasterPassword,
            );
            clearSession();
            router.push('/login?password_changed=1');
        } catch (err) {
            if (err instanceof SessionExpiredError) {
                handleSessionExpired();
                return;
            }
            setError(err instanceof Error ? err.message : 'Failed to rotate password.');
            setRotating(false);
            setCurrentMasterPassword('');
            setNewMasterPassword('');
            setConfirmNewMasterPassword('');
        }
    }

    function toggleSelected(uuid: string) {
        setSelectedUuids((prev) => {
            const next = new Set(prev);
            if (next.has(uuid)) next.delete(uuid);
            else next.add(uuid);
            return next;
        });
    }

    function handleExportModalClose() {
        setExportModalOpen(false);
        setSelectedUuids(new Set());
    }

    if (loading) {
        return (
            <main className="mx-auto max-w-2xl px-6 py-16">
                <p className="text-sm text-neutral-500">Unlocking vault...</p>
            </main>
        );
    }

    const session = getSession();

    return (
        <main className="mx-auto w-full max-w-2xl px-6 py-12 pb-28">
            <header className="flex items-center justify-between">
                <h1 className="text-2xl font-semibold tracking-tight">Your vault</h1>
                <button
                    type="button"
                    onClick={handleLogout}
                    className="rounded-md border border-neutral-300 px-3 py-1.5 text-sm hover:bg-neutral-100 dark:border-neutral-700 dark:hover:bg-neutral-800"
                >
                    Log out
                </button>
            </header>

            {error && (
                <p className="mt-4 rounded-md bg-red-50 px-3 py-2 text-sm text-red-700 dark:bg-red-950/50 dark:text-red-300">
                    {error}
                </p>
            )}

            <section className="mt-6 flex flex-wrap gap-2">
                <button
                    type="button"
                    onClick={() => setShowAddForm((v) => !v)}
                    className="rounded-md bg-neutral-900 px-4 py-2 text-sm font-medium text-white hover:bg-neutral-800 dark:bg-neutral-100 dark:text-neutral-900 dark:hover:bg-neutral-200"
                >
                    {showAddForm ? 'Cancel' : '+ Add entry'}
                </button>
                <button
                    type="button"
                    onClick={() => setShowRotateForm((v) => !v)}
                    className="rounded-md border border-neutral-300 px-4 py-2 text-sm hover:bg-neutral-100 dark:border-neutral-700 dark:hover:bg-neutral-800"
                >
                    {showRotateForm ? 'Cancel rotation' : 'Change Master Password'}
                </button>
            </section>

            {showRotateForm && (
                <form
                    onSubmit={handleRotatePassword}
                    className="mt-4 space-y-3 rounded-lg border border-neutral-200 bg-white p-4 dark:border-neutral-800 dark:bg-neutral-900"
                >
                    <p className="text-xs text-neutral-500 dark:text-neutral-400">
                        Your existing entries are not re-encrypted. Current password is
                        required to authorize rotation.
                    </p>
                    <label className="block space-y-1">
                        <span className="text-sm font-medium">Current Master Password</span>
                        <input
                            type="password"
                            required
                            autoComplete="current-password"
                            value={currentMasterPassword}
                            onChange={(e) => setCurrentMasterPassword(e.target.value)}
                            className="w-full rounded-md border border-neutral-300 bg-transparent px-3 py-2 text-sm dark:border-neutral-700"
                        />
                    </label>
                    <label className="block space-y-1">
                        <span className="text-sm font-medium">
                            New Master Password (min. {MIN_MASTER_PASSWORD_LENGTH} characters)
                        </span>
                        <input
                            type="password"
                            required
                            minLength={MIN_MASTER_PASSWORD_LENGTH}
                            autoComplete="new-password"
                            value={newMasterPassword}
                            onChange={(e) => setNewMasterPassword(e.target.value)}
                            className="w-full rounded-md border border-neutral-300 bg-transparent px-3 py-2 text-sm dark:border-neutral-700"
                        />
                    </label>
                    <label className="block space-y-1">
                        <span className="text-sm font-medium">Confirm New Master Password</span>
                        <input
                            type="password"
                            required
                            minLength={MIN_MASTER_PASSWORD_LENGTH}
                            autoComplete="new-password"
                            value={confirmNewMasterPassword}
                            onChange={(e) => setConfirmNewMasterPassword(e.target.value)}
                            className="w-full rounded-md border border-neutral-300 bg-transparent px-3 py-2 text-sm dark:border-neutral-700"
                        />
                    </label>
                    <button
                        type="submit"
                        disabled={rotating}
                        className="rounded-md bg-neutral-900 px-4 py-2 text-sm font-medium text-white hover:bg-neutral-800 disabled:opacity-60 dark:bg-neutral-100 dark:text-neutral-900 dark:hover:bg-neutral-200"
                    >
                        {rotating ? 'Rotating password...' : 'Confirm change'}
                    </button>
                </form>
            )}

            {showAddForm && (
                <form
                    onSubmit={handleAddEntry}
                    className="mt-4 space-y-3 rounded-lg border border-neutral-200 bg-white p-4 dark:border-neutral-800 dark:bg-neutral-900"
                >
                    <label className="block space-y-1">
                        <span className="text-sm font-medium">Label</span>
                        <input
                            required
                            value={newEntryLabel}
                            onChange={(e) => setNewEntryLabel(e.target.value)}
                            className="w-full rounded-md border border-neutral-300 bg-transparent px-3 py-2 text-sm dark:border-neutral-700"
                        />
                    </label>
                    <label className="block space-y-1">
                        <span className="text-sm font-medium">Category</span>
                        <select
                            required
                            value={newEntryCategoryId}
                            onChange={(e) => setNewEntryCategoryId(e.target.value)}
                            className="w-full rounded-md border border-neutral-300 bg-white px-3 py-2 text-sm dark:border-neutral-700 dark:bg-neutral-900"
                        >
                            {categories.map((cat) => (
                                <option key={cat.id} value={cat.id}>
                                    {cat.label}
                                </option>
                            ))}
                        </select>
                    </label>
                    <label className="block space-y-1">
                        <span className="text-sm font-medium">Username</span>
                        <input
                            required
                            value={newEntryUsername}
                            onChange={(e) => setNewEntryUsername(e.target.value)}
                            className="w-full rounded-md border border-neutral-300 bg-transparent px-3 py-2 text-sm dark:border-neutral-700"
                        />
                    </label>
                    <label className="block space-y-1">
                        <span className="text-sm font-medium">Password</span>
                        <input
                            required
                            type="password"
                            value={newEntryPassword}
                            onChange={(e) => setNewEntryPassword(e.target.value)}
                            className="w-full rounded-md border border-neutral-300 bg-transparent px-3 py-2 text-sm dark:border-neutral-700"
                        />
                    </label>
                    <label className="block space-y-1">
                        <span className="text-sm font-medium">Notes (optional)</span>
                        <textarea
                            rows={2}
                            value={newEntryNotes}
                            onChange={(e) => setNewEntryNotes(e.target.value)}
                            className="w-full rounded-md border border-neutral-300 bg-transparent px-3 py-2 text-sm dark:border-neutral-700"
                        />
                    </label>
                    <button
                        type="submit"
                        disabled={submittingEntry}
                        className="rounded-md bg-neutral-900 px-4 py-2 text-sm font-medium text-white hover:bg-neutral-800 disabled:opacity-60 dark:bg-neutral-100 dark:text-neutral-900 dark:hover:bg-neutral-200"
                    >
                        {submittingEntry ? 'Encrypting & saving...' : 'Save entry'}
                    </button>
                </form>
            )}

            <section className="mt-6">
                <form onSubmit={handleSearch} className="flex gap-2">
                    <input
                        placeholder="Search by category intent (e.g. 'banking login')"
                        value={searchPrompt}
                        onChange={(e) => setSearchPrompt(e.target.value)}
                        className="flex-1 rounded-md border border-neutral-300 bg-white px-3 py-2 text-sm dark:border-neutral-700 dark:bg-neutral-900"
                        maxLength={500}
                    />
                    <button
                        type="submit"
                        disabled={searching || !searchPrompt.trim()}
                        className="rounded-md bg-neutral-900 px-4 py-2 text-sm font-medium text-white hover:bg-neutral-800 disabled:opacity-60 dark:bg-neutral-100 dark:text-neutral-900 dark:hover:bg-neutral-200"
                    >
                        {searching ? 'Searching...' : 'Search'}
                    </button>
                    {searchActive && (
                        <button
                            type="button"
                            onClick={handleClearSearch}
                            className="rounded-md border border-neutral-300 px-4 py-2 text-sm hover:bg-neutral-100 dark:border-neutral-700 dark:hover:bg-neutral-800"
                        >
                            Clear
                        </button>
                    )}
                </form>

                {aiUnavailableNotice && (
                    <p className="mt-2 text-xs text-amber-700 dark:text-amber-400">
                        AI search is temporarily unavailable — showing all entries instead.
                    </p>
                )}

                {searchActive && !aiUnavailableNotice && (
                    <p className="mt-2 text-xs text-neutral-500 dark:text-neutral-400">
                        {searchConfidence === 'confident' &&
                            entries.length === 1 &&
                            `High-confidence match: Did you mean "${entries[0].categoryLabel}"? Click to confirm before decrypting.`}
                        {searchConfidence === 'ambiguous' &&
                            'Multiple possible matches found. Select the right entry to confirm before decrypting.'}
                        {(searchConfidence === 'no_match' || entries.length === 0) &&
                            'No confident match found. Try browsing manually or rephrasing.'}
                    </p>
                )}
            </section>

            <section className="mt-8">
                <h2 className="text-sm font-semibold uppercase tracking-wide text-neutral-500 dark:text-neutral-400">
                    {searchActive
                        ? `Search results (${entries.length})`
                        : `Entries (${entries.length})`}
                </h2>
                {entries.length === 0 && (
                    <p className="mt-3 text-sm text-neutral-500">
                        {searchActive ? 'No matching entries.' : 'No entries yet.'}
                    </p>
                )}
                <ul className="mt-3 space-y-2">
                    {entries.map((entry) => (
                        <li key={entry.uuid} className="flex items-center gap-3">
                            <input
                                type="checkbox"
                                checked={selectedUuids.has(entry.uuid)}
                                onChange={() => toggleSelected(entry.uuid)}
                                aria-label={`Select ${entry.categoryLabel} for export`}
                                className="h-4 w-4 rounded border-neutral-300"
                            />
                            <button
                                type="button"
                                onClick={() => handleEntryClick(entry)}
                                className="flex-1 rounded-lg border border-neutral-200 bg-white px-4 py-3 text-left text-sm transition hover:bg-neutral-50 dark:border-neutral-800 dark:bg-neutral-900 dark:hover:bg-neutral-800"
                            >
                                <span className="font-medium">{entry.categoryLabel}</span>{' '}
                                <span className="font-mono text-xs text-neutral-400">
                                    ({entry.uuid.slice(0, 8)})
                                </span>
                            </button>
                        </li>
                    ))}
                </ul>
            </section>

            {pendingConfirmEntry && (
                <div className="fixed inset-0 z-40 flex items-center justify-center bg-black/50 p-4">
                    <div className="w-full max-w-sm space-y-4 rounded-lg bg-white p-6 shadow-xl dark:bg-neutral-900 dark:ring-1 dark:ring-neutral-800">
                        <h3 className="text-base font-semibold">Confirm decryption</h3>
                        <p className="text-sm text-neutral-600 dark:text-neutral-300">
                            Did you mean{' '}
                            <span className="font-medium">
                                {pendingConfirmEntry.categoryLabel}
                            </span>{' '}
                            <span className="font-mono text-xs text-neutral-400">
                                ({pendingConfirmEntry.uuid.slice(0, 8)})
                            </span>
                            ? Decrypting will record an entry in the audit log.
                        </p>
                        <div className="flex gap-2">
                            <button
                                type="button"
                                onClick={handleConfirmReveal}
                                disabled={revealing}
                                className="flex-1 rounded-md bg-neutral-900 px-4 py-2 text-sm font-medium text-white hover:bg-neutral-800 disabled:opacity-60 dark:bg-neutral-100 dark:text-neutral-900 dark:hover:bg-neutral-200"
                            >
                                {revealing ? 'Decrypting...' : 'Yes, reveal'}
                            </button>
                            <button
                                type="button"
                                onClick={() => setPendingConfirmEntry(null)}
                                className="flex-1 rounded-md border border-neutral-300 px-4 py-2 text-sm hover:bg-neutral-100 dark:border-neutral-700 dark:hover:bg-neutral-800"
                            >
                                Cancel
                            </button>
                        </div>
                    </div>
                </div>
            )}

            {revealedEntry && !isEditing && (
                <section className="mt-6 space-y-3 rounded-lg border border-amber-200 bg-amber-50 p-4 text-sm text-neutral-900 dark:border-amber-900 dark:bg-amber-950/40 dark:text-neutral-100">
                    <div className="flex items-start justify-between gap-2">
                        <div>
                            <p className="font-semibold">{revealedEntry.plaintext.label}</p>
                            <p className="text-xs text-neutral-500 dark:text-neutral-400">
                                {revealedEntry.categoryLabel}
                            </p>
                        </div>
                        <span className="text-xs font-medium text-amber-800 dark:text-amber-300">
                            Auto-hides in {secondsLeft}s
                        </span>
                    </div>

                    <div className="flex items-center justify-between gap-2">
                        <p className="min-w-0 break-all">
                            <span className="text-neutral-500 dark:text-neutral-400">
                                Username:
                            </span>{' '}
                            <span className="font-mono">{revealedEntry.plaintext.username}</span>
                        </p>
                        <button
                            type="button"
                            onClick={() =>
                                handleCopy('username', revealedEntry.plaintext.username)
                            }
                            className="shrink-0 rounded border border-neutral-400 px-2.5 py-1 text-xs hover:bg-neutral-200/50 dark:border-neutral-600"
                        >
                            {copiedField === 'username' ? 'Copied' : 'Copy'}
                        </button>
                    </div>

                    <div className="flex items-center justify-between gap-2">
                        <p className="min-w-0 break-all">
                            <span className="text-neutral-500 dark:text-neutral-400">
                                Password:
                            </span>{' '}
                            <span className="font-mono">
                                {showPassword ? revealedEntry.plaintext.password : '••••••••'}
                            </span>
                        </p>
                        <div className="flex shrink-0 gap-1.5">
                            <button
                                type="button"
                                onClick={() => setShowPassword((v) => !v)}
                                className="rounded border border-neutral-400 px-2.5 py-1 text-xs hover:bg-neutral-200/50 dark:border-neutral-600"
                            >
                                {showPassword ? 'Hide' : 'Show'}
                            </button>
                            <button
                                type="button"
                                onClick={() =>
                                    handleCopy('password', revealedEntry.plaintext.password)
                                }
                                className="rounded border border-neutral-400 px-2.5 py-1 text-xs hover:bg-neutral-200/50 dark:border-neutral-600"
                            >
                                {copiedField === 'password' ? 'Copied' : 'Copy'}
                            </button>
                        </div>
                    </div>

                    {revealedEntry.plaintext.notes && (
                        <p className="whitespace-pre-wrap">
                            <span className="text-neutral-500 dark:text-neutral-400">Notes:</span>{' '}
                            {revealedEntry.plaintext.notes}
                        </p>
                    )}

                    <div className="flex flex-wrap gap-2 pt-1">
                        <button
                            type="button"
                            onClick={handleStartEdit}
                            className="rounded-md border border-neutral-400 px-3 py-1.5 text-xs font-medium hover:bg-neutral-200/50 dark:border-neutral-600"
                        >
                            Edit
                        </button>
                        <button
                            type="button"
                            onClick={() => setPendingDeleteEntry(revealedEntry)}
                            className="rounded-md border border-red-400 px-3 py-1.5 text-xs font-medium text-red-700 hover:bg-red-100/70 dark:border-red-800 dark:text-red-300 dark:hover:bg-red-950/60"
                        >
                            Delete
                        </button>
                        <button
                            type="button"
                            onClick={hideRevealedEntry}
                            className="ml-auto rounded-md border border-neutral-400 px-3 py-1.5 text-xs hover:bg-neutral-200/50 dark:border-neutral-600"
                        >
                            Hide now
                        </button>
                    </div>
                </section>
            )}

            {revealedEntry && isEditing && (
                <form
                    onSubmit={handleSaveEdit}
                    className="mt-6 space-y-3 rounded-lg border border-neutral-300 bg-white p-4 dark:border-neutral-700 dark:bg-neutral-900"
                >
                    <h3 className="text-sm font-semibold">Edit entry</h3>
                    <label className="block space-y-1">
                        <span className="text-sm font-medium">Label</span>
                        <input
                            required
                            value={editLabel}
                            onChange={(e) => setEditLabel(e.target.value)}
                            className="w-full rounded-md border border-neutral-300 bg-transparent px-3 py-2 text-sm dark:border-neutral-700"
                        />
                    </label>
                    <label className="block space-y-1">
                        <span className="text-sm font-medium">Category</span>
                        <select
                            required
                            value={editCategoryId}
                            onChange={(e) => setEditCategoryId(e.target.value)}
                            className="w-full rounded-md border border-neutral-300 bg-white px-3 py-2 text-sm dark:border-neutral-700 dark:bg-neutral-900"
                        >
                            {categories.map((cat) => (
                                <option key={cat.id} value={cat.id}>
                                    {cat.label}
                                </option>
                            ))}
                        </select>
                    </label>
                    <label className="block space-y-1">
                        <span className="text-sm font-medium">Username</span>
                        <input
                            required
                            value={editUsername}
                            onChange={(e) => setEditUsername(e.target.value)}
                            className="w-full rounded-md border border-neutral-300 bg-transparent px-3 py-2 text-sm dark:border-neutral-700"
                        />
                    </label>
                    <label className="block space-y-1">
                        <span className="text-sm font-medium">Password</span>
                        <input
                            required
                            type="password"
                            value={editPassword}
                            onChange={(e) => setEditPassword(e.target.value)}
                            className="w-full rounded-md border border-neutral-300 bg-transparent px-3 py-2 text-sm dark:border-neutral-700"
                        />
                    </label>
                    <label className="block space-y-1">
                        <span className="text-sm font-medium">Notes (optional)</span>
                        <textarea
                            rows={2}
                            value={editNotes}
                            onChange={(e) => setEditNotes(e.target.value)}
                            className="w-full rounded-md border border-neutral-300 bg-transparent px-3 py-2 text-sm dark:border-neutral-700"
                        />
                    </label>
                    <div className="flex gap-2">
                        <button
                            type="submit"
                            disabled={savingEdit}
                            className="rounded-md bg-neutral-900 px-4 py-2 text-sm font-medium text-white hover:bg-neutral-800 disabled:opacity-60 dark:bg-neutral-100 dark:text-neutral-900 dark:hover:bg-neutral-200"
                        >
                            {savingEdit ? 'Re-encrypting & saving...' : 'Save changes'}
                        </button>
                        <button
                            type="button"
                            onClick={() => setIsEditing(false)}
                            className="rounded-md border border-neutral-300 px-4 py-2 text-sm hover:bg-neutral-100 dark:border-neutral-700 dark:hover:bg-neutral-800"
                        >
                            Cancel
                        </button>
                    </div>
                </form>
            )}

            {pendingDeleteEntry && (
                <div className="fixed inset-0 z-40 flex items-center justify-center bg-black/50 p-4">
                    <div className="w-full max-w-sm space-y-4 rounded-lg bg-white p-6 shadow-xl dark:bg-neutral-900 dark:ring-1 dark:ring-neutral-800">
                        <h3 className="text-base font-semibold text-red-600 dark:text-red-400">
                            Delete credential
                        </h3>
                        <p className="text-sm text-neutral-600 dark:text-neutral-300">
                            Delete{' '}
                            <span className="font-medium">
                                {pendingDeleteEntry.plaintext.label}
                            </span>{' '}
                            permanently? This cannot be undone and will be recorded in the
                            audit log.
                        </p>
                        <div className="flex gap-2">
                            <button
                                type="button"
                                onClick={handleConfirmDelete}
                                disabled={deleting}
                                className="flex-1 rounded-md bg-red-600 px-4 py-2 text-sm font-medium text-white hover:bg-red-700 disabled:opacity-60"
                            >
                                {deleting ? 'Deleting...' : 'Delete permanently'}
                            </button>
                            <button
                                type="button"
                                onClick={() => setPendingDeleteEntry(null)}
                                className="flex-1 rounded-md border border-neutral-300 px-4 py-2 text-sm hover:bg-neutral-100 dark:border-neutral-700 dark:hover:bg-neutral-800"
                            >
                                Cancel
                            </button>
                        </div>
                    </div>
                </div>
            )}

            {selectedUuids.size > 0 && (
                <div className="fixed inset-x-0 bottom-0 z-30 flex items-center justify-center gap-4 bg-neutral-900 px-4 py-4 text-sm text-white shadow-lg">
                    <span>{selectedUuids.size} selected</span>
                    <button
                        type="button"
                        onClick={() => setExportModalOpen(true)}
                        className="rounded-md bg-white px-4 py-1.5 font-medium text-neutral-900 hover:bg-neutral-200"
                    >
                        Export selected
                    </button>
                    <button
                        type="button"
                        onClick={() => setSelectedUuids(new Set())}
                        className="rounded-md border border-neutral-600 px-4 py-1.5 hover:bg-neutral-800"
                    >
                        Clear selection
                    </button>
                </div>
            )}

            {exportModalOpen && session && session.vaultKey && (
                <ExportModal
                    entryIds={Array.from(selectedUuids)}
                    categoryLabels={Object.fromEntries(
                        allEntries.map((e) => [e.uuid, e.categoryLabel]),
                    )}
                    vaultKey={session.vaultKey}
                    userId={session.userId}
                    accessToken={session.accessToken}
                    onSessionExpired={handleSessionExpired}
                    onClose={handleExportModalClose}
                />
            )}
        </main>
    );
}
