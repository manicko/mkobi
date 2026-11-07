---
id: "010"
title: "Encode dashboard pdf"
type: implementation
executor: DeepSeek V4.1 Flash
status: blocked
priority: high
depends_on: ["005","007","009"]
blocked_by: ["005","007","009"]
source_reference: ../plans/26-theiss-dashboard-design-v2-execution.md
source_section: "DV2-4C"
---

# 010 · Encode dashboard pdf

## Outcome

Encode the planned PDF in the browser with selectable captions and exact snapshot metadata.

## Targets

Add `frontend/src/features/dashboards/ui/managed/managedDashboardPdf.ts`, a narrow ambient type declaration and focused adapter tests. Update only `frontend/package.json` and its lock for `pdfmake@0.3.13`.

## Change

Lazy import `pdfmake/build/pdfmake` and bundled `vfs_fonts` on PDF invocation only. Pass text as text, bundled Roboto only and in-memory Plotly PNGs. Use normal and medium Roboto glyph coverage from the bundled TTF cmap; a small frontend-local fixture/generator may parse Unicode cmap 4/12 and test missing glyph refusal. Reject unsupported text rather than emitting missing glyphs. Write versioned snapshot JSON to `info.MKOBIExportSnapshotV1`. Encode from the pure page plan with explicit breaks and preserve order. No CDN, URL fonts, server PDF path or extra runtime package.

## Acceptance checks

Test document definition with a fake encoder, dependency delta, missing glyph handling, literal Cyrillic metadata and pages, lazy import, and Node 20 Docker build. Codex checks the actual PDF with independent tools at `G-EXPORT`. [Pinned package manifest](https://raw.githubusercontent.com/bpampuch/pdfmake/0.3.13/package.json) and [browser entry](https://pdfmake.github.io/docs/0.3/getting-started/client-side/).

Record exact changed paths, commands, and outcomes for Codex review. Follow the [queue contracts and gate register](../plans/26-theiss-dashboard-design-v2-execution.md#numbered-implementation-queue).

