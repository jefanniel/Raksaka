# ADR 0009: PDF Generation via pdf-lib, Encryption via qpdf (WASM), Two Separate Libraries

**Status:** Accepted

## Context

PRD §5.2 requires the export flow to render a PDF client-side (step 4) and
encrypt it with AES-256 using a random password (step 5), such that the
resulting file is a standard, portable PDF: openable in any PDF reader
(Acrobat, Preview, browser viewers) with just the password, not a
proprietary ciphertext format only this app understands. This is a
blocking decision for all frontend export work: no rendering or encryption
code can be written until the library choice is fixed.

Two responsibilities are involved, generation and encryption, and the
question is whether one library should do both or whether they should be
split.

**Generation:** `pdf-lib` is the mature, widely used choice for building
PDFs client-side (text layout, pages, headers/footers for the date
watermark PRD §5.2 step 5 requires). This part is not in dispute.

**Encryption is where the real decision is.** `pdf-lib` itself has no
native AES-256 PDF-standard encryption. Community patches exist to add it
(e.g. `pdf-encrypt-lib`), but they are young, single-maintainer projects.
Given that this is the encryption step protecting the one artifact that
permanently exits the zero-knowledge guarantee (PRD §5.1), correctness and
maturity of the encryption implementation matters more than convenience of
using a single library for both steps.

`qpdf` is a C++ tool with 15+ years of production use, widely relied upon
by other PDF tooling as a correctness-tested backend for PDF encryption
(including real AES-256, PDF 2.0 revision 6), and has WASM builds usable
in-browser. Using it means running two libraries instead of one, but means
the encryption step relies on an implementation with a long track record
instead of a young patch.

A server-assisted encryption step (backend encrypts the PDF) was
considered and rejected outright: it would mean plaintext or the
encryption key crossing the network to the backend, directly violating the
zero-knowledge principle PRD §5.1 states is non-negotiable. Not treated as
a real trade-off, just ruled out.

## Decision

Use two separate libraries, each for a single responsibility:

1. **`pdf-lib`** — builds the PDF from decrypted entry data: page layout,
   credential fields, and the per-page date watermark ("Exported:
   [date], data may be outdated", PRD §5.2 step 5). Output at this stage
   is an unencrypted PDF.
2. **`qpdf` compiled to WASM** — takes the unencrypted PDF bytes from step
   1 and applies real PDF-standard AES-256 encryption with the random
   password generated for this export (PRD §5.2 step 3), producing a PDF
   openable by any standard PDF reader with just that password.

`qpdf`'s WASM module runs inside a dedicated Web Worker, separate from the
existing Argon2id KDF worker, so the temporarily-plaintext PDF buffer
stays scoped to its own worker rather than sharing memory/scope with the
KDF path. This mirrors the existing pattern already established for
Argon2id in Pilar 1 (WASM computation isolated in a Web Worker, not run on
the main thread) rather than introducing a new architectural pattern.

## Consequences

- (+) Encryption correctness rests on a 15+ year, widely-relied-upon
  implementation (`qpdf`) rather than a young single-maintainer patch,
  appropriate given this step protects the one artifact that permanently
  exits the zero-knowledge guarantee.
- (+) Output is a genuinely standard, portable PDF: any PDF reader can
  open it with the password, matching PRD §5.2's intent, not a
  proprietary format requiring this app to decrypt.
- (+) Reuses an already-accepted architectural pattern (WASM-in-Worker)
  instead of introducing a new one, keeping the crypto isolation story
  consistent across Pilar 1 and Pilar 3.
- (-) Two libraries and two dependency surfaces to maintain/update instead
  of one.
- (-) Additional WASM binary adds to bundle size, though it loads inside a
  Worker and does not block the main thread.
- (-) Requires setting up a second, dedicated Web Worker (separate from
  the existing Argon2id worker), rather than reusing existing worker
  infrastructure.
- Revisit trigger: if `pdf-lib` itself ships mature, well-audited native
  AES-256 encryption support in the future, collapsing back to one library
  could be reconsidered — but only if it has a comparable track record to
  `qpdf`'s, not merely native convenience.