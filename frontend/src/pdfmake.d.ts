// Narrow local declaration for `pdfmake/build/pdfmake` and
// `pdfmake/build/vfs_fonts` (research-007-010 Q2, task 010).
//
// The published `pdfmake@0.3.13` manifest declares no `types`, and the task
// explicitly asks for a narrow ambient declaration instead of `@types/pdfmake`
// (plan 26 L125 "small local type boundary"). Only the browser surface the lazy
// PDF adapter uses is typed here: `addVirtualFileSystem(vfs)` and
// `createPdf(docDefinition).getBlob()`. The document definition itself is typed
// by `features/dashboards/ui/managed/managedDashboardPdf.ts`, not by this file.
// Precedent: `src/plotly-dist.d.ts` and `src/react-plotly.d.ts`.
declare module 'pdfmake/build/pdfmake' {
  interface PdfMakeDocumentDefinition {
    [key: string]: unknown
  }

  interface PdfMakeCreatePdfResult {
    getBlob(): Promise<Blob>
  }

  const pdfMake: {
    /** Register the bundled font files that `pdfmake/build/vfs_fonts` exposes. */
    addVirtualFileSystem(vfs: Record<string, string>): void
    createPdf(documentDefinition: PdfMakeDocumentDefinition): PdfMakeCreatePdfResult
  }

  export default pdfMake
}

declare module 'pdfmake/build/vfs_fonts' {
  /** File name → base64 TTF payload for the bundled Roboto family. */
  const vfs: Record<string, string>
  export default vfs
}
