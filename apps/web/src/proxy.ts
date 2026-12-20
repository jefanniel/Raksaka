/**
 * Content Security Policy (CSP) proxy (Next.js 16 convention).
 *
 * Lives at src/proxy.ts alongside src/app so Next.js 16 actually executes it.
 * Replaces the deprecated root middleware.ts, which was silently ignored
 * because this project uses the src/ directory layout.
 *
 * Trusted Types (require-trusted-types-for 'script') is NOT enabled here.
 * Turbopack, the default bundler in Next.js 16, has no equivalent to
 * Webpack's `output.trustedTypes` policy registration yet.
 * Tracked as a backlog item until Turbopack supports Trusted Types.
 */

import { NextRequest, NextResponse } from 'next/server';

const API_BASE_URL = process.env.NEXT_PUBLIC_API_BASE_URL ?? '';

export function proxy(request: NextRequest) {
    const nonce = Buffer.from(crypto.randomUUID()).toString('base64');
    const isDev = process.env.NODE_ENV === 'development';

    const cspHeader = `
    default-src 'self';
    script-src 'self' 'nonce-${nonce}' 'strict-dynamic' 'wasm-unsafe-eval'${isDev ? " 'unsafe-eval'" : ''};
    style-src 'self' 'nonce-${nonce}';
    img-src 'self' blob: data:;
    font-src 'self';
    worker-src 'self' blob:;
    connect-src 'self' ${API_BASE_URL} https://www.googleapis.com https://accounts.google.com;
    frame-src https://accounts.google.com;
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
        {
            source: '/((?!api|_next/static|_next/image|favicon.ico|wasm/).*)',
            missing: [
                { type: 'header', key: 'next-router-prefetch' },
                { type: 'header', key: 'purpose', value: 'prefetch' },
            ],
        },
    ],
};
