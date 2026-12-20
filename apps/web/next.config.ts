import type { NextConfig } from 'next';

// Trusted Types (Webpack's output.trustedTypes) intentionally not
// configured here. Turbopack, the default bundler in Next.js 16, has no
// equivalent policy-registration mechanism yet. See src/proxy.ts.
const nextConfig: NextConfig = {
    turbopack: {
        resolveAlias: {
            fs: { browser: './src/lib/empty_module.ts' },
            path: { browser: './src/lib/empty_module.ts' },
            module: { browser: './src/lib/empty_module.ts' },
        },
    },
};

export default nextConfig;
