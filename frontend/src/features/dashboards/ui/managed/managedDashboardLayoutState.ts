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

/** Shown when a layout section references a chart the snapshot does not declare. */
export const UNKNOWN_CHART_REFERENCE_MESSAGE =
  'This section references a chart that is not part of this dashboard package.'

/** Shown when a layout section references a filter the snapshot does not declare. */
export const UNKNOWN_FILTER_REFERENCE_MESSAGE =
  'This section references a control that is not part of this dashboard package.'

/** Shown when a section control is declared with an unsupported shape. */
export const UNSUPPORTED_SECTION_CONTROL_MESSAGE =
  'This section control is declared with an unsupported shape and is not rendered.'

/** A section with its resolved charts and section-owned filters, in declared order. */
export interface ResolvedLayoutSection {
  section: PackageLayoutSection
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
