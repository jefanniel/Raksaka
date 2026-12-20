// @vitest-environment jsdom
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vitest';
import { ExportModal } from '../ExportModal';

const mockRequestNonce = vi.fn();
const mockRetrieveBatch = vi.fn();
const mockRunExport = vi.fn();
const mockUploadToDrive = vi.fn();

vi.mock('@/lib/export/export-api', async () => {
    const actual = await vi.importActual<typeof import('@/lib/export/export-api')>(
        '@/lib/export/export-api',
    );
    return {
        ...actual,
        requestExportNonce: (...args: unknown[]) => mockRequestNonce(...args),
        retrieveExportBatch: (...args: unknown[]) => mockRetrieveBatch(...args),
    };
});

vi.mock('@/lib/export/export-client', async () => {
    const actual = await vi.importActual<typeof import('@/lib/export/export-client')>(
        '@/lib/export/export-client',
    );
    return {
        ...actual,
        runExport: (...args: unknown[]) => mockRunExport(...args),
    };
});

vi.mock('@/lib/export/drive-upload', async () => {
    const actual = await vi.importActual<typeof import('@/lib/export/drive-upload')>(
        '@/lib/export/drive-upload',
    );
    return {
        ...actual,
        uploadToDrive: (...args: unknown[]) => mockUploadToDrive(...args),
    };
});

describe('ExportModal', () => {
    const fakeVaultKey = { type: 'secret' } as unknown as CryptoKey;
    const baseProps = {
        entryIds: ['entry-1'],
        categoryLabels: { 'entry-1': 'Tier 1 Financial App' },
        vaultKey: fakeVaultKey,
        userId: 'user-1',
        accessToken: 'token-1',
        onSessionExpired: vi.fn(),
        onClose: vi.fn(),
    };

    it('keeps Continue disabled until exact I UNDERSTAND phrase is typed', async () => {
        const user = userEvent.setup();
        render(<ExportModal {...baseProps} />);

        const continueBtn = screen.getByRole('button', { name: 'Continue' });
        expect(continueBtn).toBeDisabled();

        const input = screen.getByRole('textbox');
        await user.type(input, 'i understand');
        expect(continueBtn).toBeDisabled();

        await user.clear(input);
        await user.type(input, 'I UNDERSTAND');
        expect(continueBtn).toBeEnabled();
    });

    it('requires copying the generated 24-char password and completes full worker-based export', async () => {
        const user = userEvent.setup();
        const encryptedBytes = new ArrayBuffer(16);

        mockRequestNonce.mockResolvedValue({ nonce: 'nonce-1', expiresAt: '2026-12-20T00:00:00Z' });
        mockRetrieveBatch.mockResolvedValue([
            { entryId: 'entry-1', encryptedPayload: 'ciphertext-1' },
        ]);
        mockRunExport.mockResolvedValue(encryptedBytes);
        mockUploadToDrive.mockResolvedValue(undefined);

        render(<ExportModal {...baseProps} />);

        await user.type(screen.getByRole('textbox'), 'I UNDERSTAND');
        await user.click(screen.getByRole('button', { name: 'Continue' }));

        const passwordEl = screen.getByText(/^[A-Za-z0-9]{24}$/);
        const generatedPassword = passwordEl.textContent ?? '';
        expect(generatedPassword).toHaveLength(24);

        const continueBtn = screen.getByRole('button', { name: 'Continue' });
        expect(continueBtn).toBeDisabled();

        const writeTextSpy = vi.spyOn(navigator.clipboard, 'writeText');
        await user.click(screen.getByRole('button', { name: 'Copy' }));
        expect(writeTextSpy).toHaveBeenCalledWith(generatedPassword);
        expect(continueBtn).toBeEnabled();

        await user.click(continueBtn);

        await waitFor(() => {
            expect(screen.getByRole('button', { name: 'Authorize & Upload' })).toBeInTheDocument();
        });

        // Verifies ADR 0010: ciphertext + CryptoKey passed directly to worker.
        expect(mockRunExport).toHaveBeenCalledWith(
            fakeVaultKey,
            'user-1',
            [
                {
                    entryId: 'entry-1',
                    categoryLabel: 'Tier 1 Financial App',
                    encryptedPayload: 'ciphertext-1',
                },
            ],
            generatedPassword,
            expect.stringMatching(/^\d{4}-\d{2}-\d{2}$/),
        );
        expect(mockUploadToDrive).not.toHaveBeenCalled();

        await user.click(screen.getByRole('button', { name: 'Authorize & Upload' }));

        await waitFor(() => {
            expect(screen.getByText('Export uploaded')).toBeInTheDocument();
        });
        expect(mockUploadToDrive).toHaveBeenCalledTimes(1);
    });

    it('enforces Strict Manual Retry by resetting to confirm step after upload failure', async () => {
        const user = userEvent.setup();
        const { DriveUploadError } = await import('@/lib/export/drive-upload');

        mockRequestNonce.mockResolvedValue({ nonce: 'nonce-2', expiresAt: '2026-12-20T00:00:00Z' });
        mockRetrieveBatch.mockResolvedValue([
            { entryId: 'entry-1', encryptedPayload: 'ciphertext-1' },
        ]);
        mockRunExport.mockResolvedValue(new ArrayBuffer(16));
        mockUploadToDrive.mockRejectedValue(new DriveUploadError('Network dropped'));

        render(<ExportModal {...baseProps} />);

        await user.type(screen.getByRole('textbox'), 'I UNDERSTAND');
        await user.click(screen.getByRole('button', { name: 'Continue' }));
        await user.click(screen.getByRole('button', { name: 'Copy' }));
        await user.click(screen.getByRole('button', { name: 'Continue' }));

        await waitFor(() => {
            expect(screen.getByRole('button', { name: 'Authorize & Upload' })).toBeInTheDocument();
        });
        await user.click(screen.getByRole('button', { name: 'Authorize & Upload' }));

        await waitFor(() => {
            expect(screen.getByText('Export failed')).toBeInTheDocument();
            expect(screen.getByText('Network dropped')).toBeInTheDocument();
        });

        await user.click(screen.getByRole('button', { name: 'Start over' }));

        expect(screen.getByText('This file will become plain text')).toBeInTheDocument();
        expect(screen.getByRole('textbox')).toHaveValue('');
        expect(screen.getByRole('button', { name: 'Continue' })).toBeDisabled();
    });
});
