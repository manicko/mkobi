/**
 * Narrow ambient declaration for the one Node builtin the managed export
 * inspection surface uses (task 084).
 *
 * `tsconfig.app.json` types the `src` tree as `vite/client` only, so the
 * browser modules cannot reach `node:crypto` at all. The PNG inspector is the
 * documented exception: it digests the artifact with SHA-256, and it does so
 * with the same primitive the CLI entry uses. Declaring exactly that call (and
 * nothing else) is what keeps the browser-dependency firewall otherwise intact.
 *
 * File access is not declared here on purpose: the inspector reaches it through
 * a single typed port (`PngInspectionFiles`), and the vitest twin, which is
 * typechecked in the Node project, supplies `node:fs` directly.
 *
 * Precedent: `src/pdfmake.d.ts`, `src/plotly-dist.d.ts`, `src/react-plotly.d.ts`.
 */
declare module 'node:crypto' {
  interface Hash {
    update(data: Uint8Array | string): Hash
    digest(encoding: 'hex'): string
  }

  export function createHash(algorithm: 'sha256'): Hash
}
