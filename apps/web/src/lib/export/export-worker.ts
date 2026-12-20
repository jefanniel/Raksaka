/**
 * Dedicated Export Web Worker (Pillar 3, ADR 0009, ADR 0010).
 *
 * Hosts the entire decrypt -> render -> encrypt pipeline inside one isolated
 * worker realm so decrypted plaintext credentials and the unencrypted PDF
 * never exist in main-thread-reachable memory. Spawned fresh per export
 * attempt and terminated unconditionally by export-client.ts.
 */

import { PDFDocument, StandardFonts, rgb, type PDFFont } from 'pdf-lib';
import initQpdf from '@jspawn/qpdf-wasm';
import { decryptEntry } from '../crypto/payload';

export interface ExportWorkerEntry {
    entryId: string;
    categoryLabel: string;
    encryptedPayload: string;
}

export interface ExportWorkerRequest {
    type: 'export';
    vaultKey: CryptoKey;
    userId: string;
    entries: ExportWorkerEntry[];
    password: string;
    exportDateLabel: string;
}

export type ExportWorkerResponse =
    | { type: 'success'; pdfBytes: ArrayBuffer }
    | { type: 'error'; message: string };

interface DecryptedExportEntry {
    categoryLabel: string;
    fields: Array<[string, string]>;
}

const PAGE_MARGIN_X = 50;
const PAGE_TOP_OFFSET = 60;
const FOOTER_SAFE_Y = 55;
const LINE_HEIGHT = 16;

const WATERMARK_TEXT = (dateLabel: string) =>
    `Exported: ${dateLabel}, data may be outdated`;

/**
 * Replaces characters outside printable ASCII and Latin-1 (WinAnsi safe set)
 * so StandardFonts.Helvetica never throws on emoji or non-Latin scripts.
 */
function sanitizeWinAnsi(input: string): string {
    return input
        .replace(/\r\n?/g, '\n')
        .split('')
        .map((ch) => {
            if (ch === '\n' || ch === '\t') return ch;
            const code = ch.charCodeAt(0);
            if ((code >= 0x20 && code <= 0x7e) || (code >= 0xa0 && code <= 0xff)) {
                return ch;
            }
            return '?';
        })
        .join('');
}

function wrapTextLines(
    text: string,
    font: PDFFont,
    fontSize: number,
    maxWidth: number,
): string[] {
    const safe = sanitizeWinAnsi(text).replace(/\t/g, '  ');
    const paragraphs = safe.split('\n');
    const result: string[] = [];

    for (const paragraph of paragraphs) {
        if (!paragraph) {
            result.push('');
            continue;
        }

        const words = paragraph.split(' ');
        let current = '';

        for (const word of words) {
            const candidate = current ? `${current} ${word}` : word;
            if (font.widthOfTextAtSize(candidate, fontSize) <= maxWidth) {
                current = candidate;
                continue;
            }

            if (current) {
                result.push(current);
                current = '';
            }

            // Hard-wrap tokens wider than the page width (e.g., long secrets/URLs).
            if (font.widthOfTextAtSize(word, fontSize) <= maxWidth) {
                current = word;
            } else {
                let chunk = '';
                for (const char of word) {
                    const nextChunk = chunk + char;
                    if (chunk && font.widthOfTextAtSize(nextChunk, fontSize) > maxWidth) {
                        result.push(chunk);
                        chunk = char;
                    } else {
                        chunk = nextChunk;
                    }
                }
                current = chunk;
            }
        }

        if (current) {
            result.push(current);
        }
    }

    return result;
}

async function renderPdf(
    entries: DecryptedExportEntry[],
    exportDateLabel: string,
): Promise<Uint8Array> {
    const doc = await PDFDocument.create();
    const font = await doc.embedFont(StandardFonts.Helvetica);
    const boldFont = await doc.embedFont(StandardFonts.HelveticaBold);
    const watermark = sanitizeWinAnsi(WATERMARK_TEXT(exportDateLabel));

    const drawFooter = (page: ReturnType<PDFDocument['addPage']>) => {
        page.drawText(watermark, {
            x: PAGE_MARGIN_X,
            y: 30,
            size: 9,
            font,
            color: rgb(0.45, 0.45, 0.45),
        });
    };

    for (const entry of entries) {
        let page = doc.addPage();
        let { width, height } = page.getSize();
        const maxWidth = width - PAGE_MARGIN_X * 2;
        let y = height - PAGE_TOP_OFFSET;

        const addContinuationPage = () => {
            drawFooter(page);
            page = doc.addPage();
            ({ width, height } = page.getSize());
            y = height - PAGE_TOP_OFFSET;
            page.drawText(sanitizeWinAnsi(`${entry.categoryLabel} (cont.)`), {
                x: PAGE_MARGIN_X,
                y,
                size: 13,
                font: boldFont,
                color: rgb(0.2, 0.2, 0.2),
            });
            y -= 26;
        };

        page.drawText(sanitizeWinAnsi(entry.categoryLabel), {
            x: PAGE_MARGIN_X,
            y,
            size: 16,
            font: boldFont,
            color: rgb(0, 0, 0),
        });
        y -= 28;

        for (const [key, value] of entry.fields) {
            const lines = wrapTextLines(`${key}: ${value}`, font, 11, maxWidth);
            for (const line of lines) {
                if (y < FOOTER_SAFE_Y) {
                    addContinuationPage();
                }
                page.drawText(line, {
                    x: PAGE_MARGIN_X,
                    y,
                    size: 11,
                    font,
                    color: rgb(0, 0, 0),
                });
                y -= LINE_HEIGHT;
            }
            y -= 6;
        }

        drawFooter(page);
    }

    return doc.save();
}

async function encryptPdf(
    pdfBytes: Uint8Array,
    password: string,
): Promise<Uint8Array<ArrayBuffer>> {
    const qpdf = await initQpdf({
        locateFile: (path: string) =>
            path.endsWith('.wasm') ? '/wasm/qpdf.wasm' : path,
    });

    qpdf.FS.writeFile('/input.pdf', pdfBytes);
    try {
        const exitCode = qpdf.callMain([
            '/input.pdf',
            '--encrypt',
            password,
            password,
            '256',
            '--',
            '/output.pdf',
        ]);

        // qpdf exits with 0 on clean success, 3 on warnings with valid output.
        if (exitCode !== 0 && exitCode !== 3) {
            throw new Error(`PDF encryption failed (qpdf exit code ${exitCode}).`);
        }

        const encrypted = qpdf.FS.readFile('/output.pdf');
        const outputCopy = new Uint8Array(new ArrayBuffer(encrypted.byteLength));
        outputCopy.set(encrypted);
        return outputCopy;
    } finally {
        try {
            qpdf.FS.unlink('/input.pdf');
        } catch {
            // Ignore if write failed before file creation.
        }
        try {
            qpdf.FS.unlink('/output.pdf');
        } catch {
            // Ignore if qpdf failed before creating output.
        }
    }
}

self.onmessage = async (event: MessageEvent<ExportWorkerRequest>) => {
    const { vaultKey, userId, entries, password, exportDateLabel } = event.data;
    let unencrypted: Uint8Array | null = null;

    try {
        const decryptedEntries: DecryptedExportEntry[] = [];
        for (const entry of entries) {
            const raw = await decryptEntry(vaultKey, entry.encryptedPayload, {
                userId,
                entryId: entry.entryId,
            });
            const parsed = JSON.parse(raw) as {
                label?: string;
                username?: string;
                password?: string;
                notes?: string;
            };
            const fields: Array<[string, string]> = [
                ['Label', parsed.label ?? ''],
                ['Username', parsed.username ?? ''],
                ['Password', parsed.password ?? ''],
            ];
            if (parsed.notes && parsed.notes.trim().length > 0) {
                fields.push(['Notes', parsed.notes]);
            }
            decryptedEntries.push({
                categoryLabel: entry.categoryLabel,
                fields,
            });
        }

        unencrypted = await renderPdf(decryptedEntries, exportDateLabel);
        const encrypted = await encryptPdf(unencrypted, password);

        const response: ExportWorkerResponse = {
            type: 'success',
            pdfBytes: encrypted.buffer,
        };
        (self as unknown as Worker).postMessage(response, [encrypted.buffer]);
    } catch (err) {
        const response: ExportWorkerResponse = {
            type: 'error',
            message: err instanceof Error ? err.message : 'PDF export failed',
        };
        (self as unknown as Worker).postMessage(response);
    } finally {
        unencrypted?.fill(0);
    }
};
