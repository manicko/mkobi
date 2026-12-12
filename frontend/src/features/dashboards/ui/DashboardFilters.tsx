import { useCallback, useEffect, useId, useState } from 'react'
import {
  FormControl,
  InputLabel,
  Select,
  MenuItem,
  TextField,
  Typography,
  Button,
  Stack,
  Chip,
  Paper,
  Box,
  Alert,
} from '@mui/material'
import { useFilterValues } from '../api/dashboardApi'
import { sameFilterState } from './filterStaging'
import type {
  DashboardEffectiveFilterConflict,
  DashboardEffectiveFilterConflictReason,
  DashboardEffectiveFilterOption,
  FilterDetail,
  FilterState,
  FilterValue,
} from '../../../shared/types/api.types'

/**
 * Message shown when a declared filter type has no evaluable control.
 *
 * A dashboard that already stores a `range` filter renders no control; silence
 * is the same "does nothing" defect as a dead control, so the panel says so
 * instead. This wording has a single home.
 */
const UNEVALUABLE_FILTER_MESSAGE =
  'has a declared type that is not supported by the filters panel and sends no value'

/**
 * The one sentence an `unavailable` control is rendered with.
 *
 * A declared field the stored rows do not carry is disabled rather than allowed
 * to fail a chart: its selection contributes no key, so the chart keeps serving
 * rows while the control explains why it cannot be used until the data is
 * rebuilt.
 */
const FILTER_UNAVAILABLE_MESSAGE =
  'This filter is unavailable pending a rebuild of the stored data, so it sends no value.'

/**
 * Normalizes one selection once to the closed wire union.
 *
 * The payload branch for a list is `list[str]`, so an array is mapped to its
 * string form here and nowhere else. Scalars - including a numeric zero and an
 * empty string - pass through unchanged.
 */
function normalizeFilterValue(value: FilterValue): FilterValue {
  return Array.isArray(value) ? value.map((entry) => String(entry)) : value
}

/**
 * The one sentence each published conflict is shown with.
 *
 * The map is keyed by the generated conflict vocabulary, so a new reason cannot
 * arrive without a sentence. A conflict whose field has no published definition
 * is shown as a panel notice (`filter_type_not_evaluable`,
 * `conflicting_declarations`, `conflicting_bindings` — the server publishes no
 * control for those); a conflict whose field *does* have a definition is shown
 * as an advisory under that control (`duplicate_bindings`). The split is derived
 * from the served projection, never from a second client-side reason list.
 */
const CONFLICT_SENTENCES: Record<
  DashboardEffectiveFilterConflictReason,
  (conflict: DashboardEffectiveFilterConflict) => string
> = {
  filter_type_not_evaluable: (conflict) => {
    const declaredType = conflict.sources.find((source) => source.type !== null)?.type
    const typedSuffix =
      declaredType === undefined ? '' : ` Declared type is "${declaredType}".`
    return `Filter "${conflict.field}" ${UNEVALUABLE_FILTER_MESSAGE}.${typedSuffix}`
  },
  conflicting_declarations: (conflict) =>
    `Filter "${conflict.field}" is declared more than once with different types, so no control is rendered and no value is sent.`,
  conflicting_bindings: (conflict) =>
    `Filter "${conflict.field}" is bound more than once with conflicting definitions, so no control is rendered and no value is sent.`,
  duplicate_bindings: (conflict) =>
    `Filter "${conflict.field}" is bound more than once with the same definition; the extra binding is redundant.`,
}

interface DashboardFiltersProps {
  filters: FilterDetail[]
  /**
   * The projection's conflicts, in the server's order. The panel renders each
   * one either as a notice (a field with no control) or as the advisory under the
   * control published for that field.
   */
  conflicts: DashboardEffectiveFilterConflict[]
  /** The applied selection: the draft is staged against it and discarded to it. */
  values: FilterState
  /** Commit the draft. The only path from a local edit to the charts. */
  onChange: (filters: FilterState) => void
  dashboardId: string
}

export function DashboardFilters({
  filters,
  conflicts,
  values,
  onChange,
  dashboardId,
}: DashboardFiltersProps) {
  const [localFilters, setLocalFilters] = useState<FilterState>(() => values || {})

  // Sync local state when external values prop changes
  // This is required for the filter reset behavior when dashboard data reloads
  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect
    setLocalFilters(values || {})
  }, [values])

  // `field` is the canonical selection key: it is the local state key and the
  // aggregate request key, so a selection round-trips under the same string the
  // stored dimension and the read predicate use.
  //
  // A local edit changes the draft only. It never reaches the host, so it cannot
  // dispatch a chart read or rebuild the chart subtree; Apply is the one commit
  // (DIA-1/DIA-3, task 376). Continuous controls therefore stay local while the
  // reader types or drags, with no timer and no deferred commit.
  const handleFilterChange = useCallback((field: string, value: FilterValue) => {
    setLocalFilters((previous) => ({
      ...previous,
      [field]: normalizeFilterValue(value),
    }))
  }, [])

  const handleApplyFilters = useCallback(() => {
    onChange(localFilters)
  }, [localFilters, onChange])

  // Discard drops the draft: the controls return to the applied selection and
  // nothing is requested or stored.
  const handleDiscardFilters = useCallback(() => {
    setLocalFilters(values || {})
  }, [values])

  // Reset clears the draft only; the cleared selection reaches the charts when
  // the reader applies it. It is not a second commit path.
  const handleResetFilters = useCallback(() => {
    setLocalFilters({})
  }, [])

  const dirty = !sameFilterState(localFilters, values || {})

  const controlFields = new Set(filters.map((filter) => filter.field))
  const advisoryByField = new Map<string, string>()
  const notices: DashboardEffectiveFilterConflict[] = []
  for (const conflict of conflicts) {
    if (controlFields.has(conflict.field)) {
      advisoryByField.set(conflict.field, CONFLICT_SENTENCES[conflict.reason](conflict))
    } else {
      notices.push(conflict)
    }
  }

  if (filters.length === 0 && notices.length === 0) {
    return null
  }

  return (
    <Paper elevation={0} variant="outlined" sx={{ p: 2 }}>
      <Typography variant="h6" gutterBottom>
        Filters
      </Typography>
      <Stack spacing={2}>
        {notices.map((conflict) => (
          <Alert key={`${conflict.field}:${conflict.reason}`} severity="warning">
            {CONFLICT_SENTENCES[conflict.reason](conflict)}
          </Alert>
        ))}
        {filters.map((filter) => (
          <FilterField
            key={filter.field}
            filter={filter}
            value={localFilters[filter.field]}
            onChange={(value) => handleFilterChange(filter.field, value)}
            dashboardId={dashboardId}
            advisory={advisoryByField.get(filter.field) ?? null}
          />
        ))}
        <Stack direction="row" spacing={1} sx={{ alignItems: 'center' }}>
          <Button variant="contained" onClick={handleApplyFilters} size="small">
            Apply
          </Button>
          <Button onClick={handleDiscardFilters} size="small" disabled={!dirty}>
            Discard
          </Button>
          <Button variant="outlined" onClick={handleResetFilters} size="small">
            Reset
          </Button>
          {dirty && (
            <Typography variant="caption" color="text.secondary" data-testid="unapplied-filters">
              Unapplied changes
            </Typography>
          )}
        </Stack>
      </Stack>
    </Paper>
  )
}

interface FilterFieldProps {
  filter: FilterDetail
  value: FilterValue | undefined
  onChange: (value: FilterValue) => void
  dashboardId: string
  /** The advisory sentence this control's field carries, or null when it is clean. */
  advisory: string | null
}

function FilterField({
  filter,
  value,
  onChange,
  dashboardId,
  advisory,
}: FilterFieldProps) {
  // The option list is queried under the canonical field, the same key the
  // server publishes the option vocabulary under. Only a data-backed control
  // queries it: a static-option control renders the projection's list and
  // issues no request whose answer would be discarded.
  const { data: filterValuesData } = useFilterValues(
    dashboardId,
    filter.field,
    filter.source === 'data',
  )
  const dynamicValues =
    filter.source === 'data' ? (filterValuesData?.values ?? []) : []
  const options: DashboardEffectiveFilterOption[] =
    filter.source === 'data'
      ? dynamicValues.map((entry) => ({ label: entry, value: entry }))
      : filter.options

  // The value is the selection key; the label is display text. A multiselect
  // renders its chips from the served label, falling back to the value for a
  // selection the projection no longer offers.
  const labelFor = (value: string): string =>
    options.find((opt) => String(opt.value) === value)?.label ?? value

  // The label and the select share one id, so the control's display name is also
  // its accessible name.
  const labelId = useId()

  // MUI's MenuItem narrows `value` to string | number, while a served option
  // value is the declared JSON scalar and must reach the request unchanged. The
  // panel therefore widens the framework's typing and never converts the value:
  // a boolean selection stays a boolean in the payload.
  const menuValue = (option: DashboardEffectiveFilterOption): string | number =>
    option.value as string | number

  // A declared default is the control's initial selection: `null` means "no
  // default declared" and `[]` an explicit clear, so both select nothing. A
  // restored or chosen value always wins over the default. An unavailable
  // control shows no default, because it contributes no key to the request.
  const declaredDefault = filter.default ?? []
  const unavailable = filter.availability === 'unavailable'
  const applied = unavailable
    ? value
    : value ?? (filter.type === 'multiselect' ? undefined : declaredDefault[0])
  // A scalar control renders its selection as text. The fallback is a
  // null/undefined test, not a truthiness test: a numeric zero and an empty
  // string are legitimate selections and must survive unchanged.
  const scalarText = applied === undefined || applied === null ? '' : String(applied)

  function renderControl() {
    switch (filter.type) {
      case 'select':
        return (
          <FormControl fullWidth size="small">
            <InputLabel id={labelId}>{filter.name}</InputLabel>
            <Select
              labelId={labelId}
              value={scalarText}
              label={filter.name}
              disabled={unavailable}
              onChange={(e) => onChange(e.target.value)}
            >
              {options.map((opt) => (
                <MenuItem key={String(opt.value)} value={menuValue(opt)}>
                  {opt.label}
                </MenuItem>
              ))}
            </Select>
          </FormControl>
        )

      case 'multiselect': {
        // Multiselect selections travel as `list[str]`, so a declared default
        // arrives as its text form. An unavailable control shows only a real
        // selection, never a default it will not send.
        const selectedValues = unavailable
          ? Array.isArray(value)
            ? value
            : []
          : Array.isArray(applied)
            ? applied
            : declaredDefault.map((entry) => String(entry))
        return (
          <FormControl fullWidth size="small">
            <InputLabel id={labelId}>{filter.name}</InputLabel>
            <Select
              labelId={labelId}
              multiple
              value={selectedValues}
              label={filter.name}
              disabled={unavailable}
              onChange={(e) => onChange(e.target.value)}
              renderValue={(selected) => (
                <Box sx={{ display: 'flex', flexWrap: 'wrap', gap: 0.5 }}>
                  {selected.map((val) => (
                    <Chip key={val} label={labelFor(val)} size="small" />
                  ))}
                </Box>
              )}
            >
              {options.map((opt) => (
                <MenuItem key={String(opt.value)} value={menuValue(opt)}>
                  {opt.label}
                </MenuItem>
              ))}
            </Select>
          </FormControl>
        )
      }

      case 'date':
        return (
          <TextField
            fullWidth
            size="small"
            label={filter.name}
            type="date"
            value={scalarText}
            disabled={unavailable}
            onChange={(e) => onChange(e.target.value)}
            slotProps={{ inputLabel: { shrink: true } }}
          />
        )
    }
  }

  return (
    <Stack spacing={1}>
      {renderControl()}
      {unavailable && <Alert severity="warning">{FILTER_UNAVAILABLE_MESSAGE}</Alert>}
      {advisory !== null && <Alert severity="info">{advisory}</Alert>}
    </Stack>
  )
}
