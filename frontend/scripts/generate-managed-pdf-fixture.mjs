#!/usr/bin/env node
/**
 * Fixture generator for the dashboard PDF inspection (task 085).
 *
 * Usage:
 *   npm --prefix frontend run fixture:pdf -- \
 *     [--out <file.pdf>] [--expect <file.expect.json>]
 *
 * This entry is the **fixture side** of the inspection and nothing else. It
 * drives the production planner and writer (`planManagedPdfPages` →
 * `managedPdfDocumentDefinition` → the pinned `pdfmake` build with the bundled
 * Roboto TTFs) to produce a real synthetic A3-landscape PDF and the `*.expect.json`
 * that describes what the dashboard intended. The inspector under
 * `src/features/dashboards/inspection/pdf/` never imports any of it.
 *
 * Why a generator and not a committed binary: the artifact must be produced by
 * the very code under review, from the very fonts the browser ships, so the
 * inspection proves the *writer's output*, not a stale file. The generator is
 * deterministic except for pdfmake's own `CreationDate`, which the inspector
 * never reads.
 *
 * The generator runs under Node's type stripping, so every typed module is
 * imported lazily through a `file://` URL and the bundled font/TTF resolution
 * uses `createRequire` against the frontend `package.json`.
 */

import { mkdirSync, readFileSync, writeFileSync } from 'node:fs'
import { createRequire, registerHooks } from 'node:module'
import { dirname, join, resolve } from 'node:path'
import { fileURLToPath, pathToFileURL } from 'node:url'
import { parseArgs } from 'node:util'

const FRONTEND = fileURLToPath(new URL('..', import.meta.url))
const requireFromFrontend = createRequire(join(FRONTEND, 'package.json'))

/**
 * Register the bundler-equivalent module resolution the production sources need.
 *
 * The production sources are written for the Vite bundler, which resolves two
 * things Node's own loader does not:
 *
 * - extensionless relative specifiers (`../ui/charts/managedChartConversion`);
 * - `import.meta.env`, which Vite replaces with a build-time object.
 *
 * This hook is the minimum that makes those sources loadable under
 * `node --experimental-strip-types`: a relative specifier that does not resolve
 * is retried with `.ts`, then `.tsx`, then `/index.ts`; `.json` specifiers get
 * the `type: json` attribute Node requires; and every `.ts`/`.tsx` module gets a
 * development `import.meta.env` prefix. It is a *resolution* concern only —
 * Node still strips the types itself — and it is registered by this fixture
 * generator alone. The inspector's modules use explicit `.ts` specifiers and
 * reach no browser module, so `inspect:pdf` needs no hook at all.
 */
const ENV_PREFIX = 'Object.defineProperty(import.meta, "env", { value: Object.freeze({ PROD: false, DEV: true, MODE: "development", VITE_API_URL: "" }), configurable: true });\n'

registerHooks({
  resolve(specifier, context, nextResolve) {
    if (specifier.endsWith('.json')) {
      const resolved = nextResolve(specifier, context)
      return { ...resolved, importAttributes: { type: 'json' }, format: 'json' }
    }
    try {
      return nextResolve(specifier, context)
    } catch (error) {
      if (!specifier.startsWith('.') || context.parentURL === undefined) throw error
      for (const suffix of ['.ts', '.tsx', '/index.ts']) {
        try {
          return nextResolve(`${specifier}${suffix}`, context)
        } catch {
          // Try the next candidate.
        }
      }
      throw error
    }
  },
  load(url, context, nextLoad) {
    const loaded = nextLoad(url, context)
    if (!url.endsWith('.ts') && !url.endsWith('.tsx')) return loaded
    if (loaded.source === undefined || loaded.source === null) return loaded
    const source = typeof loaded.source === 'string' ? loaded.source : new TextDecoder().decode(loaded.source)
    // The format stays `module-typescript`: Node's own type stripping still runs
    // on the prefixed text, so the shim is one statement ahead of the module.
    return { ...loaded, source: `${ENV_PREFIX}${source}` }
  },
})

const MODEL = join(FRONTEND, 'src', 'features', 'dashboards', 'model')
const WRITER = join(FRONTEND, 'src', 'features', 'dashboards', 'ui', 'managed')
const INSPECTION = join(FRONTEND, 'src', 'features', 'dashboards', 'inspection', 'pdf')
const AUTH = join(FRONTEND, 'src', 'shared', 'auth')
// Relative CLI paths are resolved from the repository root, the workspace the
// `.ai/` evidence lives in, not from the frontend package directory.
const ROOT = resolve(FRONTEND, '..')

const USAGE = 'usage: fixture:pdf [--capture <capture.json>] [--out <file.pdf>] [--expect <file.expect.json>]\n'

/** The rendered image every chart block carries; a real 16x16 RGB PNG. */
const PNG_DATA_URL =
  'data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAABAAAAAQCAIAAACQkWg2AAABjklEQVR42g3LkQJAIQxA0XAYDodhOByG4XAYhuH99PeOn9Ya0ugNbVhjNGbDG9FYjd3IRjVO4zZeozVBhC6oYMIQpuBCCEvYQgolHOEKT/7QkU7vaMc6ozM73onO6uxOdqpzOrfz+h8UUbqiiilDmYoroSxlK6mUcpSrPP2DIUY31DBjGNNwI4xlbCONMo5xjWd/GMigD3RggzGYAx/EYA32IAc1OIM7eOMPE5n0iU5sMiZz4pOYrMme5KQmZ3Inb/7BEac76pgznOm4E85ytpNOOce5zvM/BBL0QAMLRjADDyJYwQ4yqOAEN3jxh4Us+kIXthiLufBFLNZiL3JRi7O4i7f+sJFN3+jGNmMzN76JzdrsTW5qczZ38/YfEkl6ooklI5mJJ5GsZCeZVHKSm7z8QyFFL7SwYhSz8CKKVewiiypOcYtXfzjIoR/0YIdxmAc/xGEd9iEPdTiHe3jnDxe59Ite7DIu8+KXuKzLvuSlLudyL+/+4SGP/tCHPcZjPvwRj/XYj3zU4zzu4z0+C0f4ARbfv+oAAAAASUVORK5CYII='

const VIEWPORT = { width: 1600, height: 650 }
const ROW_TITLES = ['Динамика объёмов', 'Рынок и динамика', 'Структура аудитории', 'Каналы размещения']
const SECTION_HEADINGS = ['01 · Динамика объёмов размещения', '02 · Структура аудитории']

/** A deterministic two-row dashboard: four ready charts over eight positions. */
function fixtureSnapshot() {
  const charts = ROW_TITLES.map((title, index) => ({
    id: `chart-H2-1.${index}`, code: `G0${index + 1}`, title, kind: 'stacked_bar', orientation: 'v',
    period: 'calendar_year', dimensions: [], measure_ids: [], denominator: 'none', segment_labels: 'absolute',
  }))
  const packageDefinition = {
    manifest: {
      key: 'theiss', schema_version: 1, version: '2.0.0', title: 'Theiss',
      processor: 'theiss_v2', processor_version: 2, required_capabilities: ['entity_scope_v2'],
      files: { processing: 'processing', metrics: 'metrics', charts: 'charts', filters: 'filters', layout: 'layout' },
    },
    processing: {
      delimiter: ';', encoding: 'utf-8', decimal_separator: '.', date_format: '%Y-%m-%d',
      fields: [], derived_fields: [], base_grain: [], eligibility_field: 'eligible',
      eligibility_value: 'yes', channel_suffix: '', unknown_prime_values: [], unknown_prime_label: 'Unknown',
      ratings_are_supplied_sums: true, multiply_ratings_by_quantity: false, preserve_zero_duration: true,
    },
    metrics: {
      default: 'RtgPerSum', duration_scale_seconds: 30, duration_families: [],
      measures: [{ id: 'RtgPerSum', label: 'Рейтинг', field: 'rating', family: 'ordinary', standardized: false, reduction: 'sum' }],
    },
    charts,
    filters: [],
    layout: {
      top_filter_ids: [],
      sections: [
        { id: 'row-1', chart_ids: [charts[0].id, charts[1].id], filter_ids: [], heading: SECTION_HEADINGS[0] },
        { id: 'row-2', chart_ids: [charts[2].id, charts[3].id], filter_ids: [], heading: SECTION_HEADINGS[1] },
      ],
      stack_on_narrow_screens: true,
    },
  }
  const binding = {
    package_key: 'theiss', schema_version: 1, version: '2.0.0', processor_key: 'theiss_v2',
    processor_version: 2, fingerprint: 'fp-fixture', data_contract_fingerprint: 'contract-fixture',
    definition_revision: 2, runtime_ids: {}, snapshot: packageDefinition,
  }
  const positions = packageDefinition.layout.sections.flatMap((section) =>
    section.chart_ids.map((chartId) => {
      const source = packageDefinition.charts.find((entry) => entry.id === chartId)
      return {
        chartId: source.id, sectionId: section.id, label: source.title, code: source.code,
        kind: 'chart', state: { kind: 'ready' },
      }
    }),
  )
  const results = Object.fromEntries(positions.map((position) => [position.chartId, {
    chart_id: position.chartId,
    status: 'complete',
    scope: {
      audience: 'Взрослые 18+', category: null, advertisers: [], date_start: '2026-01-01', date_end: '2026-01-31',
      profile_year: 2026, iso_year: null, iso_week_start: null, iso_week_end: null, current_partial_week: false,
      active_week_threshold: null, weekly_periods: [], prior_date_start: null, prior_date_end: null, prior_reason: null,
    },
    groups: [{ kind: 'brand', id: 'brand:A', value: 'A', label: 'Бренд А' }],
    rows: [{ key: { year: 2026, group: 'brand:A' }, values: { value: { value: 1, reason: null } } }],
    comparisons: [], annotations: [], scatter_points: [], scatter_summaries: [],
    true_row_count: 1, returned_row_count: 1, unavailable_reason: null,
  }]))
  const serialized = JSON.stringify({ fixture: true, charts: charts.length })
  return {
    binding,
    snapshot: {
      metadata: {
        version: 1, dimension_mode: 'brand', category_ids: [], date_from: '2026-01-01', date_to: '2026-01-31',
        audience_id: 'Взрослые 18+', rating_type: 'RtgPerSum', entity_ids: [], structure_year: 2026, palette_id: 'D',
        labels: {
          palette: 'Палитра D', dimension_mode: 'brand', categories: 'Категории', audience: 'Аудитория',
          measure: 'Рейтинг', rating_type: 'Рейтинг', profile_year: 'Год',
          sections: packageDefinition.layout.sections.map((section) => ({ id: section.id, heading: section.heading })),
          charts: positions.map((position) => ({ chart_id: position.chartId, code: position.code, title: position.label })),
        },
        generation: {
          fingerprint: 'fp-fixture', definition_revision: 2, published_revision: 1, reset_epoch: 0,
          schema_version: 1, version: '2.0.0', data_contract_fingerprint: 'contract-fixture',
        },
      },
      serialized,
      figureInput: { paletteId: 'D', dimensionMode: 'brand' },
      queryIdentity: { actor_id: 'fixture', session_revision: 0, dashboard_id: 'fixture', generation: 'g', market: 'm', structure: 's' },
      positions,
      results,
    },
  }
}

async function load(module, name) {
  return import(pathToFileURL(join(module, `${name}.ts`)).href)
}

/**
 * Drive the REAL export command over a captured `ManagedExportControlInput`.
 *
 * The command is the same production path the dashboard calls: capture,
 * bounded-population planning, sequential figure renders (stubbed here, exactly
 * as the headless suites do), and the encoder request. That request carries the
 * bounded snapshot (captions with the population note) and the per-chart
 * geometry, so the page planner and writer below place exactly what a browser
 * export would. The static capture keeps the session revision it was recorded
 * under, so it is admitted under a fresh test session.
 */
async function captureFixture(capturePath, outPath, expectPath) {
  const { beginAuthenticatedSession, getAuthenticatedSessionAuthority } = await load(AUTH, 'tokenStore')
  const { createManagedExportCommands } = await load(MODEL, 'managedDashboardExport')
  const { captureManagedExportSnapshot } = await load(MODEL, 'managedDashboardExportSnapshot')
  const { planManagedPdfPages, MANAGED_PDF_DOCUMENT_TITLE, managedPdfSnapshotContext } = await load(MODEL, 'managedDashboardPdfPlan')
  const { managedPdfDocumentDefinition } = await load(WRITER, 'managedDashboardPdf')
  const { pdfExpectationFromPlan, pdfExpectationJson } = await load(INSPECTION, 'pdfExpectation')

  const capture = JSON.parse(readFileSync(capturePath, 'utf8'))
  beginAuthenticatedSession()
  capture.actorId = capture.actorId || 'actor-1'
  capture.sessionRevision = getAuthenticatedSessionAuthority().revision

  let encoded = null
  const acceptancePdf = new Uint8Array([0x25, 0x50, 0x44, 0x46, 0x2d, 1, 2, 3, 4])
  const ports = {
    capture: (input, target) => captureManagedExportSnapshot(input, target),
    render: () => Promise.resolve(PNG_DATA_URL),
    encode: (request) => {
      encoded = request
      return Promise.resolve(new Blob([acceptancePdf], { type: 'application/pdf' }))
    },
    authority: () => getAuthenticatedSessionAuthority(),
    now: () => Date.now(),
    setTimeout: () => 1,
    clearTimeout: () => undefined,
    createArtifactUrl: (blob) => `blob:fixture/${blob.size}`,
    revokeArtifactUrl: () => undefined,
  }

  const result = await createManagedExportCommands(ports).exportManagedDashboardPdf({
    capture,
    viewport: VIEWPORT,
    sizing: 'content',
    signal: new AbortController().signal,
  })
  if (!result.ok) {
    process.stderr.write(`capture export refused: ${result.reason} — ${result.message}\n`)
    return 1
  }
  if (encoded === null) {
    process.stderr.write('capture export produced no encode request\n')
    return 1
  }

  const plan = planManagedPdfPages({
    snapshot: encoded.snapshot,
    binding: capture.binding,
    charts: encoded.charts ?? {},
    title: MANAGED_PDF_DOCUMENT_TITLE,
    context: managedPdfSnapshotContext(encoded.snapshot),
  })
  if (!plan.ok) {
    process.stderr.write(`fixture refused by the planner: ${plan.reason}\n`)
    return 1
  }

  const definition = managedPdfDocumentDefinition({ plan, snapshot: encoded.snapshot, images: encoded.images })
  if (definition.ok === false) {
    process.stderr.write(`fixture refused by the writer: ${definition.reason}\n`)
    return 1
  }

  const build = requireFromFrontend('pdfmake/build/pdfmake')
  const fontsModule = requireFromFrontend('pdfmake/build/vfs_fonts')
  build.addVirtualFileSystem(fontsModule.default ?? fontsModule)
  const buffer = await build.createPdf(definition).getBuffer()

  const expectation = pdfExpectationJson(pdfExpectationFromPlan(plan, encoded.snapshot.serialized))
  mkdirSync(dirname(outPath), { recursive: true })
  mkdirSync(dirname(expectPath), { recursive: true })
  writeFileSync(outPath, buffer)
  writeFileSync(expectPath, `${JSON.stringify(expectation, null, 2)}\n`)

  process.stdout.write(`capture=${capturePath} fixture=${outPath} bytes=${buffer.length} pages=${plan.pageCount}\n`)
  process.stdout.write(`expect=${expectPath} labels=${expectation.expected_labels.length}\n`)
  return 0
}

async function main(argv) {
  let values
  try {
    ;({ values } = parseArgs({
      args: argv,
      options: {
        out: { type: 'string' },
        expect: { type: 'string' },
        capture: { type: 'string' },
        help: { type: 'boolean', short: 'h' },
      },
      strict: true,
      allowPositionals: false,
    }))
  } catch (error) {
    process.stderr.write(`${error.message}\n${USAGE}`)
    return 3
  }
  if (values.help) {
    process.stdout.write(USAGE)
    return 0
  }
  const outPath = values.out === undefined
    ? join(FRONTEND, '.ai', 'tmp', 'managed-dashboard.pdf')
    : resolve(ROOT, values.out)
  const expectPath = values.expect === undefined
    ? outPath.replace(/\.pdf$/i, '') + '.expect.json'
    : resolve(ROOT, values.expect)

  if (values.capture !== undefined) {
    return captureFixture(resolve(ROOT, values.capture), outPath, expectPath)
  }

  const { planManagedPdfPages } = await load(MODEL, 'managedDashboardPdfPlan')
  const { managedPdfDocumentDefinition } = await load(WRITER, 'managedDashboardPdf')
  const { pdfExpectationFromPlan, pdfExpectationJson } = await load(INSPECTION, 'pdfExpectation')

  const { binding, snapshot } = fixtureSnapshot()
  const charts = Object.fromEntries(Object.keys(snapshot.results).map((chartId) => [chartId, { width: VIEWPORT.width, height: VIEWPORT.height, labelPt: 14 }]))
  const planned = planManagedPdfPages({ snapshot, binding, charts })
  if (!planned.ok) {
    process.stderr.write(`fixture refused by the planner: ${planned.reason}\n`)
    return 1
  }

  const images = planned.pages
    .flatMap((page) => page.blocks.flatMap((block) => (block.kind === 'chart' ? [block.position.chartId] : [])))
    .map((chartId) => ({ chartId, dataUrl: PNG_DATA_URL }))
  const definition = managedPdfDocumentDefinition({ plan: planned, snapshot, images })
  if (definition.ok === false) {
    process.stderr.write(`fixture refused by the writer: ${definition.reason}\n`)
    return 1
  }

  const build = requireFromFrontend('pdfmake/build/pdfmake')
  const fontsModule = requireFromFrontend('pdfmake/build/vfs_fonts')
  build.addVirtualFileSystem(fontsModule.default ?? fontsModule)
  const buffer = await build.createPdf(definition).getBuffer()

  const expectation = pdfExpectationJson(pdfExpectationFromPlan(planned, snapshot.serialized))
  mkdirSync(dirname(outPath), { recursive: true })
  mkdirSync(dirname(expectPath), { recursive: true })
  writeFileSync(outPath, buffer)
  writeFileSync(expectPath, `${JSON.stringify(expectation, null, 2)}\n`)

  process.stdout.write(`fixture=${outPath} bytes=${buffer.length} pages=${planned.pageCount}\n`)
  process.stdout.write(`expect=${expectPath} labels=${expectation.expected_labels.length}\n`)
  return 0
}

main(process.argv.slice(2)).then(
  (code) => {
    process.exitCode = code
  },
  (error) => {
    process.stderr.write(`${error instanceof Error ? error.message : String(error)}\n`)
    process.exitCode = 3
  },
)
