# ADR 0011: Client-Side-Only OAuth via Google Identity Services Token Client, No Refresh Token

**Status:** Accepted

## Context

PRD §5.2 steps 6-8 require requesting an OAuth token scoped to `drive.file`
only, with a short lifetime, uploading the encrypted PDF, then flushing the
token from memory immediately after. The PRD does not specify who requests
the token (client vs. backend), and this is a blocking decision for the
final piece of the frontend export flow.

Two architectures were considered:

1. **Client-side only**, using Google Identity Services' (GIS) OAuth 2.0
   token client (`google.accounts.oauth2.initTokenClient`). This is a
   public-client flow: no client secret in the browser, returns a
   short-lived access token directly to JavaScript, and does not issue a
   refresh token by design.
2. **Backend-mediated**, using the authorization code flow: the client
   gets an auth code, sends it to the backend, the backend exchanges it
   (using a client secret held server-side) for an access token and a
   refresh token, then either proxies the upload itself or returns the
   access token to the client for a client-side upload.

Every other step in the export flow (PRD §5.2 steps 1-5, 7-8) is
explicitly client-side: render, encrypt, upload, flush. The backend's role
in Pilar 3 elsewhere (ADR 0008) is narrowly scoped to nonce issuance and
ciphertext retrieval; it has no involvement in rendering, encryption, or
now, by extension, upload credentials.

Option 2 would mean the backend starts handling OAuth tokens and, worse,
a refresh token, for the first time in this codebase's Drive integration.
A refresh token is long-lived by definition, which directly conflicts with
PRD §5.2 step 6's "very short lifetime" requirement and PRD §5.4's stated
goal of narrowing (not widening) the export flow's vulnerability windows.
Introducing a long-lived credential into the system to support a step the
PRD describes as short-lived and client-side would be a regression, not a
neutral trade-off.

A Google Sign-In JS library (the old, now-deprecated approach) was not
considered, since it was deprecated in 2023 with Google Identity Services
as its stated replacement.

## Decision

Use **Google Identity Services' OAuth 2.0 token client**, entirely
client-side:

- `google.accounts.oauth2.initTokenClient` is configured with scope
  `https://www.googleapis.com/auth/drive.file` only (no broader Drive
  scope), per PRD §5.2 step 6.
- The token callback fires with a short-lived access token (no refresh
  token is issued in this flow; none is requested or expected).
- The access token is held only in a local JS variable for the duration
  of the upload call (`multipart/related` upload to
  `https://www.googleapis.com/upload/drive/v3/files`), then the variable
  is cleared (set to `undefined`) immediately after the upload settles,
  success or failure, per PRD §5.2 step 8.
- The backend is never involved in this step. It has no route, no
  stored client secret, and no visibility into the token, upload, or
  Drive file created.

## Consequences

- (+) No refresh token ever exists anywhere in the system for this flow,
  which is a stronger match to PRD §5.2 step 6 ("very short lifetime")
  than a backend-mediated flow that would introduce one as a byproduct of
  supporting server-side token exchange.
- (+) No client secret needs to be provisioned or protected anywhere;
  GIS's token client is designed for public clients (browser apps) and
  does not require one.
- (+) Backend's Pilar 3 responsibility stays exactly what ADR 0008
  already scoped it to: nonces and ciphertext. No new backend surface
  (routes, stored credentials, logging considerations for OAuth tokens)
  is introduced.
- (+) "Flush the token from memory" (PRD §5.2 step 8) is straightforward
  to actually guarantee: the token only ever existed in one client-side
  variable, not copied across a network hop to a backend and back.
- (-) The access token is genuinely only available in the browser tab
  that requested it; if the user navigates away or the export worker's
  timeout/failure path fires mid-upload, the token cannot be recovered or
  reused; a fresh consent/token request is needed on retry. This is
  accepted as consistent with PRD §5.3 (Strict Manual Retry) rather than
  treated as a gap.
- (-) Every export requires a fresh OAuth consent/token grant from the
  user (no refresh token means no silent re-authorization). Accepted:
  export is an infrequent, deliberate action, and repeated consent
  prompts are a reasonable cost for not holding a long-lived credential.
- Revisit trigger: if a future requirement needs unattended/background
  export (no user present to grant consent), this ADR would need to be
  revisited alongside a real discussion of whether a refresh token's
  long-lived nature is acceptable for that use case - it should not be
  introduced quietly as a side effect of a different feature.