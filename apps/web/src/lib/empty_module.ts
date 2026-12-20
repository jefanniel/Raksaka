// Turbopack (Next.js 16) statically resolves every `require(...)` it sees,
// even ones guarded by a runtime check that never actually executes in the
// browser. @jspawn/qpdf-wasm's Emscripten-generated glue code has exactly
// this pattern: it require()s `fs` and `path` inside an
// `if (ENVIRONMENT_IS_NODE)` branch, meant only for a Node.js target, but
// Turbopack tries to resolve those modules for the client bundle anyway
// and fails the build since browsers have no `fs`/`path`.
//
// This file is aliased in next.config.ts so that when the client bundle
// asks for `fs` or `path`, it gets this harmless empty module instead of
// a resolution error. This is safe specifically because the real
// require("fs")/require("path") calls in qpdf's glue code are provably
// unreachable in a browser context (ENVIRONMENT_IS_NODE is false) - this
// is not "silencing a real dependency", it's satisfying a bundler that
// can't see that the code path is dead.
export { };