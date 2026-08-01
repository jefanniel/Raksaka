import type { NextConfig } from 'next';

// Trusted Types (Webpack's output.trustedTypes) intentionally not
// configured here. Turbopack, the default bundler in Next.js 16, has no
// equivalent policy-registration mechanism yet, and forcing the project
// onto Webpack just for this was rejected. See middleware.ts for the full
const nextConfig: NextConfig = {};

export default nextConfig;