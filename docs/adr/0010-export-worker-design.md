# ADR 0010: Single Dedicated Export Worker for PDF Render + Encrypt, Spawned Fresh Per Attempt

**Status:** Accepted

## Context

ADR 0009 fixed the library choice (`pdf-lib` for generation, `qpdf` via
WASM for encryption) but not how they're wired together at runtime. Two
open questions block writing the worker code:

1. Does PDF rendering happen on the main thread (with only encryption
   offloaded to a worker), or does the whole pipeline run inside a worker?
2. Is the worker long-lived and reused across export attempts, or spawned
   fresh each time?

The existing precedent is Argon2id in Pilar 1: run via WASM in an
isolated Web Worker specifically for memory isolation, not performance.
Decrypted vault entry plaintext (the credential data itself) is exactly
the class of sensitive material that precedent was established for. If
rendering happens on the main thread, plaintext credentials sit in
main-thread-reachable memory (component state, closures) for the entire
render step before ever reaching a worker, only becoming isolated once
encryption starts, if at all. This narrows the isolation benefit to just
the encryption step, when the same reasoning applies just as much to
rendering.

PRD §5.3 (Strict Manual Retry) also bears on the worker's lifecycle: a
failed export restarts entirely from step 1, no resumption. A worker
design that persists across attempts, or that could be resumed mid-way,
would work against that principle at the implementation level even if the
UI enforces "start over" on paper.

## Decision

**One dedicated export worker**, separate from the existing Argon2id
worker, hosts the entire render-then-encrypt pipeline:

- Main thread sends the worker: the non-extractable `vaultKey` (`CryptoKey`,
  transferable via structured clone), `userId`, ciphertext entries from
  `retrieve-batch` (`{ entryId, categoryLabel, encryptedPayload }`), the
  random PDF password (PRD §5.2 step 3), and the export date for the watermark.
- Inside the worker: each entry is decrypted using `vaultKey` (with v2 AAD
  verification per ADR 0015), `pdf-lib` builds the PDF (pages, fields,
  per-page date watermark), then `qpdf` (WASM) encrypts the resulting bytes
  with the given password. The unencrypted PDF buffer is zeroed in `finally`.
- The worker posts back either `{ type: 'success', pdfBytes }` (the
  encrypted PDF, as a transferable `ArrayBuffer`) or
  `{ type: 'error', message }`. No partial/intermediate results are ever
  posted back.
- The main thread never holds decrypted plaintext credential data or an
  unencrypted PDF at any point. It only ever holds: ciphertext (from
  `retrieve-batch`), the random password (for display/copy and to pass to
  the worker), and the final encrypted PDF bytes.

**Lifecycle:** a new worker instance is created for every export attempt.
Immediately after receiving either a `success` or `error` message, the
main thread calls `worker.terminate()` unconditionally. The worker is
never reused across attempts and never kept alive past that point.
`terminate()` is used specifically because it tears down the worker's
entire memory realm deterministically, rather than relying on the
plaintext buffer going out of scope and waiting on garbage collection
timing.

**Timeout safeguard:** the main thread starts a timer (30 seconds) when
dispatching the export message. If no response arrives before it fires,
the worker is force-`terminate()`'d and the attempt is treated as failed,
routing into the same PRD §5.3 restart-from-step-1 path as any other
failure. This bounds how long a hung `qpdf` WASM call (or any other stuck
worker state) can hold plaintext in memory.

## Consequences

- (+) Plaintext credential data and the unencrypted PDF never exist in
  main-thread-reachable memory at any point in the flow, not just during
  encryption. This is consistent isolation across the whole export
  pipeline, matching the reasoning already established for Argon2id in
  Pilar 1, rather than isolation that only covers half the sensitive data
  path.
- (+) `terminate()` after every attempt (success or failure) gives a
  deterministic memory-teardown point instead of depending on GC timing,
  narrowing PRD §5.4 vulnerability window #2 (plaintext assembled during
  rendering) as much as is practical without eliminating it entirely (the
  PRD is explicit these windows cannot be eliminated, only narrowed).
- (+) A fresh worker per attempt mechanically enforces PRD §5.3: there is
  no persistent worker state that could allow a resumed or partial retry,
  even if someone later tried to add one at the UI layer by mistake.
- (+) The 30-second timeout bounds worst-case plaintext exposure time to
  a fixed, small window even under a stuck WASM call.
- (-) Every export attempt pays worker spin-up cost (loading and
  instantiating the `qpdf` WASM module) from scratch, since the worker is
  never reused. Accepted given export is an infrequent, deliberate user
  action, not a hot path where this cost matters.
- (-) `pdf-lib` now runs inside a worker rather than the main thread,
  which is a departure from how `pdf-lib` is typically used in examples
  (main-thread DOM-adjacent code). No functional limitation results,
  since `pdf-lib` doesn't need DOM access, but it does mean errors from
  it surface only through the worker's message-passing boundary, not
  directly as thrown exceptions in application code.
- Revisit trigger: if profiling ever shows worker spin-up cost is a real
  UX problem (unlikely given export's low frequency), a pooled/reused
  worker could be reconsidered, but only alongside a corresponding
  explicit memory-flush call between attempts to preserve the isolation
  guarantee this ADR establishes.