/**
 * Narrow ambient declarations for the Node builtins the managed export
 * inspection surface uses (tasks 084, 085).
 *
 * `tsconfig.app.json` types the `src` tree as `vite/client` only, so the
 * browser modules cannot reach any Node builtin at all. The inspectors are the
 * documented exception: the PNG inspector digests its artifact with SHA-256, and
 * the PDF inspector additionally needs the platform path type its availability
 * probe reports and the `PATH` join that probe performs. Declaring exactly those
 * calls (and nothing else) is what keeps the browser-dependency firewall
 * otherwise intact.
 *
 * File access, process spawning and the inflate primitive are not declared here
 * on purpose: the inspectors reach them through typed ports
 * (`PngInspectionFiles`, `PdfInspectionFiles`, `PdfInspectionToolRunner`,
 * `Inflate`), and the `.mjs` entries and the vitest twins, which are typechecked
 * in the Node project, supply the real `node:fs`, `node:child_process` and
 * `node:zlib` implementations. A `node:zlib` declaration here would also shadow
 * the narrower `@types/node` one those files rely on.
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

declare module 'node:path' {
  const delimiter: string
  const sep: string
  export { delimiter, sep }
  export function join(...parts: string[]): string
  export function resolve(...parts: string[]): string
  export function isAbsolute(path: string): boolean
  export function basename(path: string, suffix?: string): string
  export function dirname(path: string): string
}
