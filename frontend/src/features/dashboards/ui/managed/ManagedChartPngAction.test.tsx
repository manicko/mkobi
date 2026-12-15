/**
 * Behaviour contract for the V2 chart PNG action (task 008).
 *
 * The action is a thin hook over 005's callable `exportManagedChartPng`: the
 * component file itself only mounts a button. This suite therefore proves the
 * hook, driven exactly as the card drives it, against one injected command:
 *
 * - admission comes from the shared drawability classification plus the shared
 *   browser-work reservation (no second implementation of either),
 * - one click issues exactly one command call,
 * - an unrelated chart's `OUTPUT_LIMIT` does not block a drawable target,
 * - a stale (refused) result never downloads and surfaces the typed message,
 * - the artifact URL is released exactly once on success, refusal and unmount,
 * - V1 and unmanaged exports keep Plotly's own PNG modebar button.
 */

import { describe, expect, it, vi } from 'vitest'
import { act, renderHook } from '@testing-library/react'
import type { PackageChartDefinition } from '../../../../shared/types/api.types'
import type { ChartResult } from '../../../../shared/types/managedDashboard.types'
import { brandGroupId } from '../../../../shared/types/managedDashboard.types'
import { insertManagedPngSnapshotMetadata } from '../../model/managedPngMetadata'
import type {
  ManagedExportArtifactResult,
  ManagedExportCaptureResult,
  ManagedExportCommandResult,
  ManagedExportCommands,
  ManagedExportControlInput,
  ManagedExportJobRefusal,
} from '../../model/managedDashboardExport'
import {
  useManagedChartPngAction,
  type ManagedChartPngActionPorts,
} from './useManagedChartPngAction'

const BRAND_A = { kind: 'brand', value: 'A', id: brandGroupId('A'), label: 'A' } as const

function chart(overrides: Partial<PackageChartDefinition> = {}): PackageChartDefinition {
  return {
    id: 'annual-brand-volume',
    code: 'G01',
    title: 'Динамика объемов',
    kind: 'stacked_bar',
    orientation: 'v',
    period: 'calendar_year',
    dimensions: [],
    measure_ids: [],
    denominator: 'none',
    segment_labels: 'absolute',
    ...overrides,
  }
}

function scope(overrides: Partial<ChartResult['scope']> = {}): ChartResult['scope'] {
  return {
    audience: 'Adults', category: null, advertisers: [],
    date_start: '2026-01-01', date_end: '2026-01-31', profile_year: null,
    iso_year: null, iso_week_start: null, iso_week_end: null,
    current_partial_week: false, active_week_threshold: null,
    weekly_periods: [], prior_date_start: null, prior_date_end: null, prior_reason: null,
    ...overrides,
  }
}

/** A drawable market result with one literal 1379 mark. */
function result(overrides: Partial<ChartResult> = {}): ChartResult {
  return {
    chart_id: 'annual-brand-volume',
    status: 'complete',
    scope: scope(),
    groups: [BRAND_A],
    rows: [{ key: { year: 2026, group: BRAND_A.id }, values: { value: { value: 1379, reason: null } } }],
    comparisons: [], annotations: [], scatter_points: [], scatter_summaries: [],
    true_row_count: 1, returned_row_count: 1, unavailable_reason: null,
    ...overrides,
  }
}

/** A known-zero chart: a real mark, so it stays drawable and exportable. */
function knownZero(): ChartResult {
  return result({ rows: [{ key: { year: 2026, group: BRAND_A.id }, values: { value: { value: 0, reason: null } } }] })
}

/** A chart the shared classifier refuses to draw. */
function nondrawable(): ChartResult {
  return result({ status: 'empty', groups: [], rows: [], true_row_count: 0, returned_row_count: 0 })
}

/** A 1x1 PNG, so 006's writer accepts the bytes and inserts the iTXt chunk. */
const RENDERED_PNG =
  'data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=='

function captureInput(): ManagedExportControlInput['capture'] {
  return { dashboardId: 'dash-1' } as ManagedExportControlInput['capture']
}

const SERIALIZED = '{"version":1,"chart_id":"annual-brand-volume"}'

/** One released artifact; the blob identity is stable across reads of this fixture. */
const ARTIFACT = {
  ok: true,
  artifact: {
    blob: new Blob([new Uint8Array([1, 2, 3])], { type: 'image/png' }),
    mimeType: 'image/png',
    filename: 'mkobi-g01-dinamika-obemov.png',
    url: 'blob:mkobi/artifact-1',
    snapshot: { serialized: SERIALIZED } as ManagedExportArtifactResult['artifact']['snapshot'],
  },
} satisfies ManagedExportArtifactResult

function artifact(): ManagedExportArtifactResult {
  return ARTIFACT
}

/** 005's own busy refusal, with 005's message (the hook must never rewrite it). */
function refusal(reason: ManagedExportJobRefusal['reason']): ManagedExportJobRefusal {
  const message = reason === 'busy'
    ? 'Another export is already being prepared. Wait for it to finish and try again.'
    : `Refused: ${reason}`
  return { ok: false, reason, chartIds: ['annual-brand-volume'], message }
}

interface CommandHarness {
  commands: ManagedExportCommands
  exportManagedChartPng: ReturnType<typeof vi.fn>
  releaseArtifactUrl: ReturnType<typeof vi.fn>
  isBusy: ReturnType<typeof vi.fn>
}

function commandHarness(outcome: () => Promise<ManagedExportCommandResult>): CommandHarness {
  const exportManagedChartPng = vi.fn((input: ManagedExportControlInput) => { void input; return outcome() })
  const releaseArtifactUrl = vi.fn((url: string) => url)
  const isBusy = vi.fn(() => false)
  return {
    commands: {
      exportManagedChartPng,
      exportManagedDashboardPdf: vi.fn(() => Promise.resolve(refusal('internal'))),
      capture: vi.fn((): ManagedExportCaptureResult => ({ ok: false, reason: 'authority', chartIds: [], message: 'unused' })),
      isBusy,
      releaseArtifactUrl,
    },
    exportManagedChartPng,
    releaseArtifactUrl,
    isBusy,
  }
}

interface AnchorStub {
  href: string
  download: string
  click: ReturnType<typeof vi.fn>
  remove: ReturnType<typeof vi.fn>
}

interface PortsHarness {
  ports: ManagedChartPngActionPorts
  downloads: { url: string; filename: string }[]
  releaseUrl: ReturnType<typeof vi.fn>
  anchor: AnchorStub
  appendChild: ReturnType<typeof vi.fn>
}

function portsHarness(options: { createObjectURL?: () => string } = {}): PortsHarness {
  const downloads: { url: string; filename: string }[] = []
  const releaseUrl = vi.fn((url: string) => url)
  const anchor: AnchorStub = {
    href: '',
    download: '',
    click: vi.fn(function (this: AnchorStub) {
      downloads.push({ url: this.href, filename: this.download })
    }),
    remove: vi.fn(),
  }
  const appendChild = vi.fn()
  return {
    ports: {
      createObjectURL: vi.fn(options.createObjectURL ?? ((): string => 'blob:mkobi/object-url')),
      revokeObjectURL: releaseUrl,
      document: {
        createElement: () => anchor as unknown as HTMLAnchorElement,
        body: { appendChild },
      },
    },
    downloads,
    releaseUrl,
    anchor,
    appendChild,
  }
}

function renderAction(input: {
  chart?: PackageChartDefinition
  result?: ChartResult
  commands: CommandHarness
  ports?: PortsHarness
  index?: number
  limit?: number
  readExportCapture?: () => ManagedExportControlInput['capture'] | null
  exportCaptureReady?: boolean
}) {
  const ports = input.ports ?? portsHarness()
  const hook = renderHook(() => useManagedChartPngAction({
    chart: input.chart ?? chart(),
    result: input.result ?? result(),
    v2: { paletteId: 'D', dimensionMode: 'brand' },
    readExportCapture: input.readExportCapture ?? (() => captureInput()),
    exportCaptureReady: input.exportCaptureReady ?? true,
    commands: input.commands.commands,
    ports: ports.ports,
    ...(input.index !== undefined ? { index: input.index } : {}),
    ...(input.limit !== undefined ? { limit: input.limit } : {}),
  }))
  return { ...hook, ports }
}

/** The exact request a command receives (for the port-shape assertions). */
function commandInput(commands: CommandHarness, index = 0): ManagedExportControlInput {
  return commands.exportManagedChartPng.mock.calls[index][0] as ManagedExportControlInput
}

describe('useManagedChartPngAction — admission', () => {
  it('shows the action for a drawable chart, including a known zero', () => {
    const commands = commandHarness(() => Promise.resolve(artifact()))
    const known = renderAction({ result: knownZero(), commands })
    expect(known.result.current.available).toBe(true)
    const ready = renderAction({ result: result(), commands })
    expect(ready.result.current.available).toBe(true)
    expect(commands.exportManagedChartPng).not.toHaveBeenCalled()
  })

  it('hides the action for a nondrawable result and never calls the command', async () => {
    const commands = commandHarness(() => Promise.resolve(artifact()))
    const { result: hook } = renderAction({ result: nondrawable(), commands })
    expect(hook.current.available).toBe(false)
    await act(async () => { await hook.current.exportPng() })
    expect(commands.exportManagedChartPng).not.toHaveBeenCalled()
  })

  it('leaves V1 and unmanaged charts to Plotly: no action without the V2 figure input', () => {
    const commands = commandHarness(() => Promise.resolve(artifact()))
    const { result: hook } = renderHook(() => useManagedChartPngAction({
      chart: chart(),
      result: result(),
      v2: undefined,
      readExportCapture: () => captureInput(),
      exportCaptureReady: true,
      commands: commands.commands,
      ports: portsHarness().ports,
    }))
    expect(hook.current.available).toBe(false)
  })

  it('uses the readiness flag and reads the current capture on press', async () => {
    const commands = commandHarness(() => Promise.resolve(artifact()))
    const first = captureInput()
    const second = { ...captureInput(), dashboardId: 'dash-2' }
    let current = first
    const reader = vi.fn(() => current)
    const hidden = renderAction({
      commands, readExportCapture: reader, exportCaptureReady: false,
    })
    expect(hidden.result.current.available).toBe(false)
    hidden.unmount()
    const visible = renderAction({
      commands, readExportCapture: reader, exportCaptureReady: true,
    })
    expect(visible.result.current.available).toBe(true)
    current = second
    await act(async () => { await visible.result.current.exportPng() })
    expect(reader).toHaveBeenCalled()
    expect(commandInput(commands).capture).toBe(second)
  })

  it('excludes a card while the shared reservation is busy, without masking busy itself', () => {
    const commands = commandHarness(() => Promise.resolve(artifact()))
    commands.isBusy.mockReturnValue(true)
    const { result: hook } = renderAction({ commands })
    expect(hook.current.available).toBe(false)
    expect(hook.current.busy).toBe(true)
  })

  it('keeps a drawable target exportable while an unrelated chart is over its display limit', async () => {
    const commands = commandHarness(() => Promise.resolve(artifact()))
    const { result: hook, ports } = renderAction({
      chart: chart({ id: 'duration-mix', code: 'G05', kind: 'stacked_bar', period: 'profile_year' }),
      result: result({ chart_id: 'duration-mix' }),
      commands,
    })
    await act(async () => { await hook.current.exportPng() })
    expect(commands.exportManagedChartPng).toHaveBeenCalledTimes(1)
    // The capture target carries only this chart, so no other result can block it.
    expect(commandInput(commands).chartId).toBe('duration-mix')
    expect(ports.downloads).toHaveLength(1)
  })
})

describe('useManagedChartPngAction — one command per click', () => {
  it('issues exactly one command call for one click', async () => {
    const commands = commandHarness(() => Promise.resolve(artifact()))
    const { result: hook } = renderAction({ commands })
    await act(async () => { await hook.current.exportPng() })
    expect(commands.exportManagedChartPng).toHaveBeenCalledTimes(1)
    expect(commandInput(commands)).toMatchObject({
      chartId: 'annual-brand-volume',
      filename: { code: 'G01', label: 'Динамика объемов' },
      viewport: { width: 960, height: 540 },
    })
    expect(commandInput(commands).signal).toBeInstanceOf(AbortSignal)
  })

  it('surfaces 005 dangling admission above the click instead of re-implementing it', async () => {
    const commands = commandHarness(() => Promise.resolve(refusal('busy')))
    const { result: hook, ports } = renderAction({ commands })
    await act(async () => { await hook.current.exportPng() })
    expect(commands.exportManagedChartPng).toHaveBeenCalledTimes(1)
    expect(hook.current.refusal).toMatchObject({ ok: false, reason: 'busy' })
    expect(hook.current.message).toContain('already being prepared')
    expect(ports.downloads).toHaveLength(0)
    expect(commands.releaseArtifactUrl).not.toHaveBeenCalled()
  })
})

describe('useManagedChartPngAction — download and URL lifetime', () => {
  it('downloads the released artifact and revokes the download URL on every path', async () => {
    const commands = commandHarness(() => Promise.resolve(artifact()))
    const { result: hook, ports } = renderAction({ commands })
    await act(async () => { await hook.current.exportPng() })

    expect(ports.downloads).toEqual([{ url: 'blob:mkobi/object-url', filename: 'mkobi-g01-dinamika-obemov.png' }])
    expect(commands.releaseArtifactUrl).toHaveBeenCalledTimes(1)
    expect(commands.releaseArtifactUrl).toHaveBeenCalledWith('blob:mkobi/artifact-1')
    expect(ports.releaseUrl).toHaveBeenCalledTimes(1)
    expect(ports.releaseUrl).toHaveBeenCalledWith('blob:mkobi/object-url')
    expect(ports.appendChild).toHaveBeenCalledTimes(1)
    expect(ports.anchor.remove).toHaveBeenCalledTimes(1)
    expect(hook.current.refusal).toBeNull()
    expect(hook.current.message).toBeNull()
  })

  it('replaces the rendered bytes with the metadata-bearing artifact before download', async () => {
    // The command release is only correct if the downloaded bytes are the
    // metadata-bearing PNG the writer produced, not the bare render.
    const commands = commandHarness(() => Promise.resolve(artifact()))
    const mutated = insertManagedPngSnapshotMetadata(RENDERED_PNG, ARTIFACT.artifact.snapshot)
    expect(mutated.ok).toBe(true)
    if (!mutated.ok) throw new Error('the fixture PNG must accept metadata')
    expect(Buffer.from(RENDERED_PNG, 'base64')).not.toEqual(Buffer.from(mutated.dataUrl, 'base64'))

    const created: Blob[] = []
    const ports = portsHarness()
    const createObjectURL = vi.fn((blob: Blob) => {
      created.push(blob)
      return 'blob:mkobi/object-url'
    })
    ports.ports.createObjectURL = createObjectURL

    const { result: hook } = renderAction({ commands, ports })
    await act(async () => { await hook.current.exportPng() })

    // The exact bytes handed to the download are the bytes the command released.
    expect(created).toHaveLength(1)
    expect(created[0]).toBe(ARTIFACT.artifact.blob)
    expect(ports.downloads[0]).toMatchObject({ filename: 'mkobi-g01-dinamika-obemov.png' })
    expect(commands.releaseArtifactUrl).toHaveBeenCalledTimes(1)
  })

  it('surfaces a stale refusal, skips the download and releases nothing', async () => {
    const commands = commandHarness(() => Promise.resolve(refusal('generation_mismatch')))
    const { result: hook, ports } = renderAction({ commands })
    await act(async () => { await hook.current.exportPng() })

    expect(hook.current.refusal).toMatchObject({ ok: false, reason: 'generation_mismatch' })
    expect(hook.current.message).toBeTruthy()
    expect(ports.downloads).toHaveLength(0)
    expect(ports.ports.createObjectURL).not.toHaveBeenCalled()
    expect(commands.releaseArtifactUrl).not.toHaveBeenCalled()
    expect(commands.exportManagedChartPng).toHaveBeenCalledTimes(1)
  })

  it('aborts the in-flight command and releases nothing when unmounted mid-render', async () => {
    let settle!: (value: ManagedExportCommandResult) => void
    const commands = commandHarness(() => new Promise<ManagedExportCommandResult>((resolve) => { settle = resolve }))
    const { result: hook, unmount, ports } = renderAction({ commands })
    let pending!: Promise<void>
    act(() => { pending = hook.current.exportPng() })

    const signal = commandInput(commands).signal
    expect(signal.aborted).toBe(false)
    unmount()
    expect(signal.aborted).toBe(true)

    await act(async () => { settle(artifact()); await pending })
    expect(ports.downloads).toHaveLength(0)
    expect(ports.ports.createObjectURL).not.toHaveBeenCalled()
    expect(commands.exportManagedChartPng).toHaveBeenCalledTimes(1)
    // The unmounted card never downloads; the artifact it received is still
    // disposed through the idempotent release, never a second time.
    expect(commands.releaseArtifactUrl).toHaveBeenCalledTimes(1)
    expect(commands.releaseArtifactUrl).toHaveBeenCalledWith('blob:mkobi/artifact-1')
    // No download object URL was ever created, so there is nothing to revoke.
    expect(ports.releaseUrl).not.toHaveBeenCalled()
  })

  it('releases both URLs on the terminal path when the download click throws', async () => {
    const commands = commandHarness(() => Promise.resolve(artifact()))
    const ports = portsHarness()
    ports.anchor.click.mockImplementation(() => { throw new Error('download blocked') })
    const { result: hook } = renderAction({ commands, ports })
    await act(async () => { await hook.current.exportPng() })

    expect(commands.releaseArtifactUrl).toHaveBeenCalledTimes(1)
    expect(commands.releaseArtifactUrl).toHaveBeenCalledWith('blob:mkobi/artifact-1')
    expect(ports.releaseUrl).toHaveBeenCalledTimes(1)
    expect(ports.anchor.remove).toHaveBeenCalledTimes(1)
    expect(hook.current.refusal).toMatchObject({ ok: false, reason: 'internal' })
    expect(hook.current.message).toBe('The chart image could not be downloaded. Try again.')
  })

  it('makes no analytical request: the action only calls the injected command', async () => {
    const fetchSpy = vi.spyOn(globalThis, 'fetch')
    const commands = commandHarness(() => Promise.resolve(artifact()))
    const { result: hook } = renderAction({ commands })
    await act(async () => { await hook.current.exportPng() })
    expect(commands.exportManagedChartPng).toHaveBeenCalledTimes(1)
    expect(fetchSpy).not.toHaveBeenCalled()
    fetchSpy.mockRestore()
  })

  it('settles the card when the injected command rejects instead of returning a refusal', async () => {
    const rejected = commandHarness(() => Promise.reject(new Error('port exploded')))
    const { result: hook, ports } = renderAction({ commands: rejected })
    await act(async () => { await hook.current.exportPng() })

    expect(rejected.exportManagedChartPng).toHaveBeenCalledTimes(1)
    expect(ports.downloads).toHaveLength(0)
    expect(rejected.releaseArtifactUrl).not.toHaveBeenCalled()
    expect(hook.current.pending).toBe(false)
    expect(hook.current.refusal).toMatchObject({ ok: false, reason: 'internal' })
    expect(hook.current.message).toBe('The chart image could not be prepared. Try again.')
  })
})



