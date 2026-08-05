/**
 * Vault page.
 *
 * On mount: verifies an active session exists (redirects to /login if not),
 * fetches + unwraps the Vault Key if not already in session, then loads
 * categories and the entry list.
 *
 * HITL enforcement (PRD section 4.4 / ADR 0004): clicking an entry only
 * shows a confirmation step ("Did you mean: X?") before actually calling
 * retrieveEntry(). There is no auto-fill or auto-reveal.
 */

'use client';

import { useEffect, useState } from 'react';
import { useRouter } from 'next/navigation';
import { getSession, setVaultKey, clearSession } from '@/lib/session';
import { rotatePassword } from '@/lib/auth-client';
import {
    fetchAndUnwrapVaultKey,
    fetchCategories,
    listEntries,
    queryVault,
    createEntry,
    retrieveEntry,
    type Category,
    type EntryCandidate,
    type EntryPlaintext,
} from '@/lib/vault-client';

export default function VaultPage() {
    const router = useRouter();

    const [loading, setLoading] = useState(true);
    const [error, setError] = useState<string | null>(null);

    const [categories, setCategories] = useState<Category[]>([]);
    const [entries, setEntries] = useState<EntryCandidate[]>([]);
    const [allEntries, setAllEntries] = useState<EntryCandidate[]>([]); // full browse list, untouched by search
    const [searchPrompt, setSearchPrompt] = useState('');
    const [searching, setSearching] = useState(false);
    const [searchActive, setSearchActive] = useState(false);
    const [aiUnavailableNotice, setAiUnavailableNotice] = useState(false);

    // Add-entry form state
    const [showAddForm, setShowAddForm] = useState(false);
    const [newEntryLabel, setNewEntryLabel] = useState('');
    const [newEntryUsername, setNewEntryUsername] = useState('');
    const [newEntryPassword, setNewEntryPassword] = useState('');
    const [newEntryCategoryId, setNewEntryCategoryId] = useState('');
    const [submittingEntry, setSubmittingEntry] = useState(false);

    // HITL confirmation + reveal state
    const [pendingConfirmUuid, setPendingConfirmUuid] = useState<string | null>(null);
    const [revealed, setRevealed] = useState<EntryPlaintext | null>(null);
    const [revealing, setRevealing] = useState(false);

    // Password rotation state
    const [showRotateForm, setShowRotateForm] = useState(false);
    const [newMasterPassword, setNewMasterPassword] = useState('');
    const [confirmNewMasterPassword, setConfirmNewMasterPassword] = useState('');
    const [rotating, setRotating] = useState(false);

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
                    vaultKey = await fetchAndUnwrapVaultKey(session.accessToken, session.kek);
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
                setError(err instanceof Error ? err.message : 'Failed to load vault.');
            } finally {
                setLoading(false);
            }
        }

        init();
        // eslint-disable-next-line react-hooks/exhaustive-deps
    }, []);

    async function refreshEntries() {
        const session = getSession();
        if (!session) return;
        const ents = await listEntries(session.accessToken);
        setAllEntries(ents);
        setEntries(ents);
        setSearchActive(false);
        setSearchPrompt('');
        setAiUnavailableNotice(false);
    }

    async function handleAddEntry(e: React.FormEvent) {
        e.preventDefault();
        const session = getSession();
        if (!session || !session.vaultKey) return;

        setSubmittingEntry(true);
        setError(null);
        try {
            await createEntry(session.accessToken, session.vaultKey, newEntryCategoryId, {
                label: newEntryLabel,
                username: newEntryUsername,
                password: newEntryPassword,
            });
            setNewEntryLabel('');
            setNewEntryUsername('');
            setNewEntryPassword('');
            setShowAddForm(false);
            await refreshEntries();
        } catch (err) {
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
        try {
            const result = await queryVault(session.accessToken, searchPrompt.trim());
            if (result.aiUnavailable) {
                // PRD 4.2 fail-safe: fall back to manual browse, but tell the
                // user why they're seeing the full list instead of search
                // results.
                setAiUnavailableNotice(true);
                setEntries(allEntries);
            } else {
                setEntries(result.candidates);
            }
            setSearchActive(true);
        } catch (err) {
            setError(err instanceof Error ? err.message : 'Search failed.');
        } finally {
            setSearching(false);
        }
    }

    function handleClearSearch() {
        setSearchPrompt('');
        setSearchActive(false);
        setAiUnavailableNotice(false);
        setEntries(allEntries);
    }

    // Step 1 of HITL: user clicks an entry, we only ask for confirmation here.
    function handleEntryClick(uuid: string) {
        setRevealed(null);
        setPendingConfirmUuid(uuid);
    }

    // Step 2 of HITL: only on explicit confirmation do we actually decrypt.
    async function handleConfirmReveal() {
        const session = getSession();
        if (!session || !session.vaultKey || !pendingConfirmUuid) return;

        setRevealing(true);
        setError(null);
        try {
            const plaintext = await retrieveEntry(
                session.accessToken,
                session.vaultKey,
                pendingConfirmUuid,
            );
            setRevealed(plaintext);
            setPendingConfirmUuid(null);
        } catch (err) {
            setError(err instanceof Error ? err.message : 'Failed to retrieve entry.');
            setPendingConfirmUuid(null);
        } finally {
            setRevealing(false);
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
        if (newMasterPassword.length < 8) {
            setError('New master password must be at least 8 characters.');
            return;
        }

        const session = getSession();
        if (!session) {
            router.push('/login');
            return;
        }

        setRotating(true);
        try {
            await rotatePassword(session.accessToken, session.kek, newMasterPassword);
            // Supabase invalidates the old session's access token as soon as the
            // password changes (confirmed via backend logs: every request after
            // a successful rotation returns 401 until a fresh login). Rather than
            // let the app silently start failing, force a clean re-login instead
            // of trying to keep the old session alive.
            clearSession();
            router.push('/login?password_changed=1');
        } catch (err) {
            setError(err instanceof Error ? err.message : 'Failed to rotate password.');
            setRotating(false);
            setNewMasterPassword('');
            setConfirmNewMasterPassword('');
        }
    }

    if (loading) {
        return (
            <main style={{ maxWidth: 600, margin: '64px auto', padding: 24 }}>
                <p>Unlocking vault...</p>
            </main>
        );
    }

    return (
        <main style={{ maxWidth: 600, margin: '48px auto', padding: 24 }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                <h1>Your vault</h1>
                <button onClick={handleLogout} style={{ padding: '6px 12px' }}>
                    Log out
                </button>
            </div>

            {error && <p style={{ color: 'crimson', fontSize: 14 }}>{error}</p>}
            <section style={{ marginTop: 16 }}>
                <button onClick={() => setShowRotateForm((v) => !v)} style={{ padding: '6px 12px' }}>
                    {showRotateForm ? 'Cancel' : 'Change Master Password'}
                </button>

                {showRotateForm && (
                    <form
                        onSubmit={handleRotatePassword}
                        style={{
                            display: 'flex',
                            flexDirection: 'column',
                            gap: 10,
                            marginTop: 12,
                            padding: 16,
                            border: '1px solid #ddd',
                            borderRadius: 8,
                        }}
                    >
                        <p style={{ fontSize: 13, color: '#666', margin: 0 }}>
                            Your existing entries are not re-encrypted or affected by this change.
                        </p>
                        <label>
                            New Master Password
                            <input
                                type="password"
                                required
                                value={newMasterPassword}
                                onChange={(e) => setNewMasterPassword(e.target.value)}
                                style={{ width: '100%', padding: 8, marginTop: 4 }}
                            />
                        </label>
                        <label>
                            Confirm New Master Password
                            <input
                                type="password"
                                required
                                value={confirmNewMasterPassword}
                                onChange={(e) => setConfirmNewMasterPassword(e.target.value)}
                                style={{ width: '100%', padding: 8, marginTop: 4 }}
                            />
                        </label>
                        <button type="submit" disabled={rotating} style={{ padding: 10 }}>
                            {rotating ? 'Rotating password...' : 'Confirm change'}
                        </button>
                    </form>
                )}
            </section>

            <section style={{ marginTop: 24 }}>
                <button onClick={() => setShowAddForm((v) => !v)} style={{ padding: 10 }}>
                    {showAddForm ? 'Cancel' : '+ Add entry'}
                </button>

                {showAddForm && (
                    <form
                        onSubmit={handleAddEntry}
                        style={{
                            display: 'flex',
                            flexDirection: 'column',
                            gap: 10,
                            marginTop: 12,
                            padding: 16,
                            border: '1px solid #ddd',
                            borderRadius: 8,
                        }}
                    >
                        <label>
                            Label
                            <input
                                required
                                value={newEntryLabel}
                                onChange={(e) => setNewEntryLabel(e.target.value)}
                                style={{ width: '100%', padding: 8, marginTop: 4 }}
                            />
                        </label>
                        <label>
                            Category
                            <select
                                required
                                value={newEntryCategoryId}
                                onChange={(e) => setNewEntryCategoryId(e.target.value)}
                                style={{ width: '100%', padding: 8, marginTop: 4 }}
                            >
                                {categories.map((cat) => (
                                    <option key={cat.id} value={cat.id}>
                                        {cat.label}
                                    </option>
                                ))}
                            </select>
                        </label>
                        <label>
                            Username
                            <input
                                required
                                value={newEntryUsername}
                                onChange={(e) => setNewEntryUsername(e.target.value)}
                                style={{ width: '100%', padding: 8, marginTop: 4 }}
                            />
                        </label>
                        <label>
                            Password
                            <input
                                required
                                type="password"
                                value={newEntryPassword}
                                onChange={(e) => setNewEntryPassword(e.target.value)}
                                style={{ width: '100%', padding: 8, marginTop: 4 }}
                            />
                        </label>
                        <button type="submit" disabled={submittingEntry} style={{ padding: 10 }}>
                            {submittingEntry ? 'Encrypting & saving...' : 'Save entry'}
                        </button>
                    </form>
                )}
            </section>

            <section style={{ marginTop: 24 }}>
                <form onSubmit={handleSearch} style={{ display: 'flex', gap: 8 }}>
                    <input
                        placeholder="Search your vault (e.g. 'my BCA banking login')"
                        value={searchPrompt}
                        onChange={(e) => setSearchPrompt(e.target.value)}
                        style={{ flex: 1, padding: 10 }}
                        maxLength={500}
                    />
                    <button type="submit" disabled={searching || !searchPrompt.trim()} style={{ padding: '10px 16px' }}>
                        {searching ? 'Searching...' : 'Search'}
                    </button>
                    {searchActive && (
                        <button type="button" onClick={handleClearSearch} style={{ padding: '10px 16px' }}>
                            Clear
                        </button>
                    )}
                </form>
                {aiUnavailableNotice && (
                    <p style={{ color: '#a15c00', fontSize: 13, marginTop: 8 }}>
                        AI search is temporarily unavailable, showing all entries instead.
                    </p>
                )}
                {searchActive && !aiUnavailableNotice && (
                    <p style={{ color: '#666', fontSize: 13, marginTop: 8 }}>
                        Showing search results for &quot;{searchPrompt}&quot;.
                        {entries.length === 0 && ' No confident match, try browsing manually or rephrasing.'}
                    </p>
                )}
            </section>

            <section style={{ marginTop: 32 }}>
                <h2 style={{ fontSize: 16 }}>
                    {searchActive ? `Search results (${entries.length})` : `Entries (${entries.length})`}
                </h2>
                {entries.length === 0 && (
                    <p style={{ color: '#666' }}>
                        {searchActive ? 'No matching entries.' : 'No entries yet.'}
                    </p>
                )}
                <ul style={{ listStyle: 'none', padding: 0 }}>
                    {entries.map((entry) => (
                        <li key={entry.uuid} style={{ marginBottom: 8 }}>
                            <button
                                onClick={() => handleEntryClick(entry.uuid)}
                                style={{
                                    width: '100%',
                                    textAlign: 'left',
                                    padding: 12,
                                    border: '1px solid #ddd',
                                    borderRadius: 8,
                                    background: '#fafafa',
                                }}
                            >
                                {entry.categoryLabel} <span style={{ color: '#999' }}>({entry.uuid.slice(0, 8)})</span>
                            </button>
                        </li>
                    ))}
                </ul>
            </section>

            {/* HITL confirmation step, PRD section 4.4 / ADR 0004: never decrypt
          without an explicit confirmation click first. */}
            {pendingConfirmUuid && (
                <div
                    style={{
                        position: 'fixed',
                        inset: 0,
                        background: 'rgba(0,0,0,0.4)',
                        display: 'flex',
                        alignItems: 'center',
                        justifyContent: 'center',
                    }}
                >
                    <div style={{ background: 'white', padding: 24, borderRadius: 8, maxWidth: 360 }}>
                        <p>Reveal credentials for this entry?</p>
                        <div style={{ display: 'flex', gap: 8, marginTop: 16 }}>
                            <button onClick={handleConfirmReveal} disabled={revealing} style={{ padding: 10 }}>
                                {revealing ? 'Decrypting...' : 'Yes, reveal'}
                            </button>
                            <button onClick={() => setPendingConfirmUuid(null)} style={{ padding: 10 }}>
                                Cancel
                            </button>
                        </div>
                    </div>
                </div>
            )}

            {revealed && (
                <div
                    style={{
                        marginTop: 24,
                        padding: 16,
                        border: '1px solid #ddd',
                        borderRadius: 8,
                        background: '#fffef0',
                    }}
                >
                    <p>
                        <strong>{revealed.label}</strong>
                    </p>
                    <p>Username: {revealed.username}</p>
                    <p>Password: {revealed.password}</p>
                    <button onClick={() => setRevealed(null)} style={{ marginTop: 8, padding: 8 }}>
                        Hide
                    </button>
                </div>
            )}
        </main>
    );
}