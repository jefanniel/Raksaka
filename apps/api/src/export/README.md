# export (Phase 3, not yet implemented)

This module will hold the /export/request-nonce endpoint and any
server-side coordination needed for the export flow described in PRD
section 5.

Note that the actual PDF rendering, encryption, and Google Drive upload
happen client-side (apps/web/src/export), per the zero-knowledge principle.
This backend module's job is limited to nonce issuance for anti-replay
protection, nothing more.

Do not start implementing this until Phase 2 (AI-assisted retrieval) is
working end to end.
