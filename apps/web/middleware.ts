/**
 * Content Security Policy (CSP) middleware.
 *
 * Trusted Types (require-trusted-types-for 'script') is NOT enabled here.
 * Turbopack, the default bundler as of Next.js 16, has no equivalent to
 * Webpack's `output.trustedTypes` policy registration, so enforcing this
 * would break Turbopack's own chunk loading in dev and prod. Forcing the
 * project onto Webpack (via --webpack) just for this was considered and
 * rejected: it goes against Next.js's own recommended direction and risks
 * unrelated Webpack-specific breakage for a single defense-in-depth layer.
 * Tracked as a backlog item, to revisit once Turbopack supports Trusted
 * Types (Turbopack has been actively gaining feature parity, e.g. SRI
 * support landed in 16.2).
 *
 * Approach follows the official Next.js CSP guide: generate a per-request
 * nonce, put it in both the CSP response header and an x-nonce request
 * header. Next.js automatically applies the nonce to its own
 * framework-injected inline scripts when it detects the nonce in the CSP
 * response header, no manual wiring needed in individual pages.
 *
 * connect-src explicitly whitelists the backend API origin
 * (NEXT_PUBLIC_API_BASE_URL). Without this, all fetch() calls to the
 * backend would be blocked by CSP even though CORS allows them, since CSP
 * and CORS are enforced independently by the browser.
 *
 * worker-src allows spawning the Argon2id Web Worker (see
 * src/lib/crypto/worker.ts). wasm-unsafe-eval is required for hash-wasm to
 * compile/instantiate WebAssembly, some browsers block Wasm compilation
 * under a strict script-src without this.
 */

import { NextRequest, NextResponse } from 'next/server';

const API_BASE_URL = process.env.NEXT_PUBLIC_API_BASE_URL ?? '';

export function middleware(request: NextRequest) {
    const nonce = Buffer.from(crypto.randomUUID()).toString('base64');

    const cspHeader = `
    default-src 'self';
    script-src 'self' 'nonce-${nonce}' 'strict-dynamic' 'wasm-unsafe-eval';
    style-src 'self' 'nonce-${nonce}';
    img-src 'self' blob: data:;
    font-src 'self';
    worker-src 'self' blob:;
    connect-src 'self' ${API_BASE_URL};
    object-src 'none';
    base-uri 'self';
    form-action 'self';
    frame-ancestors 'none';
  `;
    const contentSecurityPolicyHeaderValue = cspHeader.replace(/\s{2,}/g, ' ').trim();

    const requestHeaders = new Headers(request.headers);
    requestHeaders.set('x-nonce', nonce);
    requestHeaders.set('Content-Security-Policy', contentSecurityPolicyHeaderValue);

    const response = NextResponse.next({
        request: { headers: requestHeaders },
    });
    response.headers.set('Content-Security-Policy', contentSecurityPolicyHeaderValue);

    return response;
}

export const config = {
    matcher: [
        // Apply to everything except static assets and Next.js internals,
        // matching the pattern from the official Next.js CSP guide.
        '/((?!_next/static|_next/image|favicon.ico).*)',
    ],
};