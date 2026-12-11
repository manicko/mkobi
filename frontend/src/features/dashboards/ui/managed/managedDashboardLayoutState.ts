/**
 * Non-component surface of the managed dashboard layout.
 *
 * The layout consumes the activated package snapshot's frozen
 * {@link PackageLayoutDefinition}: it renders the declared sections in declared
 * order, joins each section's ``chart_ids`` to the declared
 * {@link PackageChartDefinition} set, and places each section's ``filter_ids``
 * beside the charts that section owns. Section controls are rendered exactly
 * once, and a section filter already promoted to ``top_filter_ids`` is skipped
 * so a shared control (for example the profile year) never appears twice.
 *
 * Everything a layout unit test needs to assert is therefore a pure function
 * here; the component module imports these and stays component-only (the
 * ``react-refresh/only-export-components`` invariant).
 */

import type {
  PackageChartDefinition,
  PackageFilterDefinition,
  PackageLayoutSection,
} from '../../../../shared/types/api.types'
import type { MeasureOption, OptionPage } from '../../../../shared/types/managedDashboard.types'
import type { ManagedV2QueryRequest } from '../../api/managedDashboardApi'
import { ManagedRequestSlot, resolveRequestSlot } from '../../model/managedDashboardState'
import type { ManagedControlSelections } from '../../model/managedDashboardState'
import { acceptedOptionLabel } from '../../model/managedDashboardExportSnapshot'
import theissV2Presentation from './theissV2Presentation.json'
import type { ManagedV2FigureInput } from '../charts/managedChartPalette'

/** The figure caption copy a package's presentation resource supplies. */
export type ManagedFigureCaptions = NonNullable<ManagedV2FigureInput['captions']>

/** Shown when a layout section references a chart the snapshot does not declare. */
export const UNKNOWN_CHART_REFERENCE_MESSAGE =
  'This section references a chart that is not part of this dashboard package.'

/** Shown when a layout section references a filter the snapshot does not declare. */
export const UNKNOWN_FILTER_REFERENCE_MESSAGE =
  'This section references a control that is not part of this dashboard package.'

/** Shown when a section control is declared with an unsupported shape. */
export const UNSUPPORTED_SECTION_CONTROL_MESSAGE =
  'This section control is declared with an unsupported shape and is not rendered.'

/** The captions one package resource resolved to, so the value is read once per package. */
const figureCaptionsByPackage = new Map<string, ManagedFigureCaptions | undefined>()

/**
 * The G11 caption copy for a dashboard package (task 161).
 *
 * The resource owns the strings; an unknown package or a resource without the
 * captions block returns undefined and the figure applies its own fallback.
 *
 * The answer is memoised per package, so every call for the same package
 * returns the SAME object (task 369). The captions are part of the figure input
 * a chart card receives, and a fresh literal here used to invalidate the host's
 * figure memo on every render, which re-plotted every chart on an unrelated
 * parent state change.
 */
export function resolveFigureCaptions(packageKey: string): ManagedFigureCaptions | undefined {
  if (figureCaptionsByPackage.has(packageKey)) return figureCaptionsByPackage.get(packageKey)
  const copy = packageKey === 'theiss' ? theissV2Presentation.captions : undefined
  const captions = copy
    ? { x: copy.scatterWeeks, unit: copy.scatterUnit, separator: copy.scatterUnitSeparator }
    : undefined
  figureCaptionsByPackage.set(packageKey, captions)
  return captions
}

/** The inputs both the presentation and the applied-result summary resolve from. */
export interface ManagedV2SelectionSummaryInput {
  packageKey: string
  filters: PackageFilterDefinition[]
  optionPages: Record<string, OptionPage>
  request: Pick<ManagedV2QueryRequest, 'entity_scope' | 'measure' | 'audience'>
  measureCatalog: MeasureOption[]
  selectedMeasureLabel?: string | null
}

/**
 * The analytical summary of one accepted selection.
 *
 * It is deliberately a pure function over the exact request the visible charts
 * were accepted for, so the caption can name the retained applied selection
 * while a replacement read is pending and can name the new applied selection
 * once its response is accepted.
 */
export function v2SelectionSummary({
  packageKey, filters, optionPages, request, measureCatalog, selectedMeasureLabel,
}: ManagedV2SelectionSummaryInput): string {
  const { dimension_mode: mode, category_ids: categories, entity_ids: entities } = request.entity_scope
  const copy = packageKey === 'theiss' ? theissV2Presentation : null
  const modeCopy = copy?.modes[mode]
  const controlId = (slot: ManagedRequestSlot) => filters.find((filter) => resolveRequestSlot(filter, true) === slot)?.id
  const modeId = controlId(ManagedRequestSlot.DIMENSION_MODE)
  const labelFor = (id: string | undefined, value: string) =>
    (id ? optionPages[id]?.values.find((option) => option.value === value)?.label : undefined) ?? value

  const categoryId = controlId(ManagedRequestSlot.CATEGORY)
  const categoryLabel = categories.length > 0
    ? categories.map((value) => labelFor(categoryId, value)).join(', ')
    : copy?.allCategories ?? 'All categories'
  const audienceLabel = request.audience
    ? labelFor(controlId(ManagedRequestSlot.AUDIENCE), request.audience)
    : copy?.chooseAudience ?? 'Choose an audience'
  const measureLabel = selectedMeasureLabel
    ?? measureCatalog.find((measure) => measure.id === request.measure)?.label ?? request.measure

  return [modeCopy ? (entities.length > 0 ? modeCopy.plural : modeCopy.all) : labelFor(modeId, mode),
    categoryLabel, measureLabel, audienceLabel].filter(Boolean).join(' · ')
}

/** The resolved presentation of one accepted selection. */
export interface ManagedV2DashboardPresentation {
  filters: PackageFilterDefinition[]
  optionPages: Record<string, OptionPage>
  summary: string
}

/**
 * The last resolved presentation, with the exact inputs it was resolved from.
 *
 * One entry is enough: a host renders one presentation at a time, and comparing
 * the six inputs by reference costs six identity checks. Reusing the result
 * keeps every object this function returns referentially stable while its
 * inputs are, so a caller can hand a part of it onward as an identity (task 369)
 * instead of manufacturing a fresh object per render.
 */
let cachedV2Presentation: {
  readonly inputs: readonly unknown[]
  readonly value: ManagedV2DashboardPresentation
} | null = null

/** Whether a memoised presentation was resolved from exactly these inputs. */
function samePresentationInputs(cached: readonly unknown[], inputs: readonly unknown[]): boolean {
  return cached.length === inputs.length && cached.every((input, index) => input === inputs[index])
}

/** Resolve display copy using the committed request and its accepted option pages. */
export function resolveV2DashboardPresentation({
  packageKey, filters, optionPages, request, measureCatalog, selectedMeasureLabel,
}: ManagedV2SelectionSummaryInput): ManagedV2DashboardPresentation {
  const inputs = [packageKey, filters, optionPages, request, measureCatalog, selectedMeasureLabel]
  if (cachedV2Presentation && samePresentationInputs(cachedV2Presentation.inputs, inputs)) {
    return cachedV2Presentation.value
  }
  const value = resolveV2DashboardPresentationValue({
    packageKey, filters, optionPages, request, measureCatalog, selectedMeasureLabel,
  })
  cachedV2Presentation = { inputs, value }
  return value
}

/** The uncached resolution: the presentation of one accepted selection. */
function resolveV2DashboardPresentationValue({
  packageKey, filters, optionPages, request, measureCatalog, selectedMeasureLabel,
}: ManagedV2SelectionSummaryInput): ManagedV2DashboardPresentation {
  const { dimension_mode: mode } = request.entity_scope
  const copy = packageKey === 'theiss' ? theissV2Presentation : null
  const modeCopy = copy?.modes[mode]
  const controlId = (slot: ManagedRequestSlot) => filters.find((filter) => resolveRequestSlot(filter, true) === slot)?.id
  const modeId = controlId(ManagedRequestSlot.DIMENSION_MODE)
  const modePage = modeId ? optionPages[modeId] : undefined
  const entityId = controlId(ManagedRequestSlot.ENTITY_IDS)
  const categoryId = controlId(ManagedRequestSlot.CATEGORY)

  return {
    filters: copy && modeCopy
      ? filters.map((filter) => {
        if (filter.id === entityId) return { ...filter, label: modeCopy.singular, unselected_label: modeCopy.all }
        if (filter.id === categoryId) return { ...filter, unselected_label: copy.allCategories }
        return filter
      })
      : filters,
    optionPages: copy && modeId && modePage ? {
      ...optionPages,
      [modeId]: {
        ...modePage,
        values: modePage.values.map((option) => option.value === 'brand' || option.value === 'advertiser'
          ? { ...option, label: copy.modes[option.value].singular }
          : option),
      },
    } : optionPages,
    summary: v2SelectionSummary({ packageKey, filters, optionPages, request, measureCatalog, selectedMeasureLabel }),
  }
}

/** A section with its resolved charts and section-owned filters, in declared order. */
export interface ResolvedLayoutSection {  section: PackageLayoutSection
  /** Declared charts resolved by id; unresolved ids are reported separately. */
  charts: PackageChartDefinition[]
  /** Section filter ids that are neither top-level nor undefined. */
  filters: PackageFilterDefinition[]
  /** Section chart ids with no matching declared chart definition. */
  unknownChartIds: string[]
  /** Section filter ids with no matching declared filter definition. */
  unknownFilterIds: string[]
}

/** Index the declared charts by their stable id. */
export function chartsById(
  charts: readonly PackageChartDefinition[],
): Map<string, PackageChartDefinition> {
  return new Map(charts.map((chart) => [chart.id, chart] as const))
}

/** Index the declared filters by their stable id. */
export function filtersById(
  filters: readonly PackageFilterDefinition[],
): Map<string, PackageFilterDefinition> {
  return new Map(filters.map((filter) => [filter.id, filter] as const))
}

/**
 * Resolve one section's declared chart ids against the snapshot chart set.
 *
 * The returned order is the declared ``chart_ids`` order, never the snapshot
 * order, so the layout renders exactly what the resource declared. An id with no
 * matching definition is returned in ``unknownChartIds`` so the layout can show
 * an explicit error instead of silently dropping the card.
 */
export function resolveSectionCharts(
  charts: readonly PackageChartDefinition[],
  section: PackageLayoutSection,
): { charts: PackageChartDefinition[]; unknownChartIds: string[] } {
  const byId = chartsById(charts)
  const resolved: PackageChartDefinition[] = []
  const unknownChartIds: string[] = []
  for (const id of section.chart_ids) {
    const chart = byId.get(id)
    if (chart) {
      resolved.push(chart)
    } else {
      unknownChartIds.push(id)
    }
  }
  return { charts: resolved, unknownChartIds }
}

/**
 * Resolve one section's declared filter ids against the snapshot filter set,
 * dropping every id already promoted to ``top_filter_ids``.
 *
 * A filter id declared both at the top level and on a section is rendered once,
 * at the top, so no duplicated per-section control can appear.
 */
export function resolveSectionFilters(
  filters: readonly PackageFilterDefinition[],
  section: PackageLayoutSection,
  topFilterIds: readonly string[],
): { filters: PackageFilterDefinition[]; unknownFilterIds: string[] } {
  const byId = filtersById(filters)
  const top = new Set(topFilterIds)
  const resolved: PackageFilterDefinition[] = []
  const unknownFilterIds: string[] = []
  for (const id of section.filter_ids) {
    if (top.has(id)) {
      continue
    }
    const filter = byId.get(id)
    if (filter) {
      resolved.push(filter)
    } else {
      unknownFilterIds.push(id)
    }
  }
  return { filters: resolved, unknownFilterIds }
}

/**
 * Resolve every declared section into charts and section-owned filters.
 *
 * Sections are returned in the declared order; a section that resolves to no
 * charts and no filters is retained so the caller can decide to skip it, but it
 * always carries its own stable identity.
 */
export function resolveLayoutSections(
  layout: { sections: readonly PackageLayoutSection[] },
  charts: readonly PackageChartDefinition[],
  filters: readonly PackageFilterDefinition[],
  topFilterIds: readonly string[],
): ResolvedLayoutSection[] {
  return layout.sections.map((section) => {
    const resolvedCharts = resolveSectionCharts(charts, section)
    const resolvedFilters = resolveSectionFilters(filters, section, topFilterIds)
    return {
      section,
      charts: resolvedCharts.charts,
      filters: resolvedFilters.filters,
      unknownChartIds: resolvedCharts.unknownChartIds,
      unknownFilterIds: resolvedFilters.unknownFilterIds,
    }
  })
}

/**
 * Pair two chart cards per row on desktop, keeping a one-chart section wide.
 *
 * Returns the MUI ``sx`` ``gridTemplateColumns`` value for the desktop (``md``)
 * breakpoint; the narrow (``xs``) value stacks to one column when the resource
 * declares ``stack_on_narrow_screens``.
 */
export function sectionGridColumns(
  chartCount: number,
  stackOnNarrow: boolean,
): { xs: string; md: string } {
  const desktop = chartCount >= 2 ? 'repeat(2, minmax(0, 1fr))' : 'minmax(0, 1fr)'
  return {
    xs: stackOnNarrow ? 'minmax(0, 1fr)' : desktop,
    md: desktop,
  }
}

/**
 * Accepted page labels for a control's selected values, keyed by value.
 *
 * A server search or page turn replaces a control's page, so a selected value can
 * leave it. This reports the labels the accepted pages actually supply for those
 * values — a real, human label such as `Bank networks` — so the control can keep
 * showing it instead of degrading to a placeholder or a raw id.
 *
 * It deliberately reports only page-supplied labels. The export's
 * {@link acceptedValueLabel} additionally lets a row option control's eligible
 * value stand for its own text; the controls apply that same promotion
 * themselves, *after* consulting this map, so a real label always wins over a
 * value's own text. Promotion never applies to an opaque parameter identifier.
 * Presentation-only: ids, validity and requests are unchanged.
 */
export function acceptedSelectionLabels(
  filters: readonly PackageFilterDefinition[],
  controlId: string,
  pages: readonly OptionPage[],
  values: readonly string[],
): Record<string, string> {
  if (values.length === 0) {
    return {}
  }
  const filter = filters.find((candidate) => candidate.id === controlId)
  const labels: Record<string, string> = {}
  for (const value of values) {
    const label = acceptedOptionLabel(pages, filter, value)
    if (label !== null) {
      labels[value] = label
    }
  }
  return labels
}

/**
 * The accepted page labels a selection transition carries forward.
 *
 * A selection change replaces the query key in the same commit, so the pages
 * that named the newly selected value disappear before the replacement read can
 * supply a new label. Capturing the page-supplied labels here — from the pages
 * accepted by the current render — lets the view retain them across that gap.
 *
 * Value normalization mirrors the view's own selection reading: an array, a
 * string or a number contributes values; `null` and a structured interval are
 * skipped. A control the pages never label is omitted. A label is presentation
 * evidence only: it never proves selection validity, carries no ids and changes
 * no request.
 */
export function captureSelectedLabels(
  pages: readonly OptionPage[],
  filters: readonly PackageFilterDefinition[],
  selections: ManagedControlSelections,
): Record<string, Record<string, string>> {
  const captured: Record<string, Record<string, string>> = {}
  for (const [controlId, value] of Object.entries(selections)) {
    const values = Array.isArray(value) ? value
      : typeof value === 'string' || typeof value === 'number' ? [String(value)] : []
    if (values.length === 0) continue
    const labels = acceptedSelectionLabels(filters, controlId, pages, values)
    if (Object.keys(labels).length > 0) captured[controlId] = labels
  }
  return captured
}
