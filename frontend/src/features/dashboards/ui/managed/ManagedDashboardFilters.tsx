import { useEffect, useState } from 'react'
import type { ReactNode } from 'react'
import {
  Alert,
  Box,
  Checkbox,
  Chip,
  CircularProgress,
  FormControl,
  FormHelperText,
  InputLabel,
  ListItemText,
  MenuItem,
  Paper,
  Select,
  Slider,
  Stack,
  TextField,
  ToggleButton,
  ToggleButtonGroup,
  Typography,
} from '@mui/material'
import { LocalizationProvider } from '@mui/x-date-pickers/LocalizationProvider'
import { AdapterDateFns } from '@mui/x-date-pickers/AdapterDateFns'
import { DatePicker } from '@mui/x-date-pickers/DatePicker'
import type { SelectChangeEvent } from '@mui/material/Select'
import { PackageControlKind } from '../../../../shared/types/enums'
import type {
  MeasureOption,
  OptionPage,
  OptionValue,
  QueryDateInterval,
} from '../../../../shared/types/managedDashboard.types'
import type { PackageFilterDefinition } from '../../../../shared/types/api.types'
import {
  ManagedRequestSlot,
  civilDaySpan,
  formatCivilDate,
  parseCivilDate,
  resolveRequestSlot,
  type ManagedControlSelections,
  type ManagedControlValue,
  type ManagedObservedRange,
} from '../../model/managedDashboardState'

/** Shown for a declared control this renderer cannot evaluate. */
export const UNSUPPORTED_MANAGED_CONTROL_MESSAGE =
  'This control is declared with an unsupported shape and is not rendered.'

/** Shown while a full-page Select-all enumeration is in flight. */
export const MANAGED_OPTION_BUSY_MESSAGE = 'Loading all options…'

/** Shown when a full-page enumeration could not complete coherently. */
export const MANAGED_SELECT_ALL_FAILED_MESSAGE =
  'Could not load every option under one data version. Try again.'

/** Shown when a restored value is no longer valid for the current data. */
export const MANAGED_INVALID_SELECTION_MESSAGE =
  'Some saved selections are no longer available. Choose a replacement to continue.'

/** The empty-selection hint for a multiselect that means "all". */
export const MANAGED_ALL_SELECTION_LABEL = 'All'

interface ManagedDashboardFiltersProps {
  filters: PackageFilterDefinition[]
  topFilterIds: string[]
  selections: ManagedControlSelections
  onChange: (controlId: string, value: ManagedControlValue) => void
  optionPages: Record<string, OptionPage>
  invalidByControl: Record<string, string[]>
  measureCatalog: MeasureOption[]
  observedRange: ManagedObservedRange
  onSelectAll?: (controlId: string) => void
  busyControlId?: string | null
  selectAllError?: string | null
  headerExtra?: ReactNode
}

/** The declared filters named by the layout's top_filter_ids, in declared order. */
// eslint-disable-next-line react-refresh/only-export-components -- shared pure helper exported with its controls
export function topControls(
  filters: PackageFilterDefinition[],
  topFilterIds: string[],
): PackageFilterDefinition[] {
  const byId = new Map(filters.map((filter) => [filter.id, filter] as const))
  const ordered: PackageFilterDefinition[] = []
  for (const id of topFilterIds) {
    const filter = byId.get(id)
    if (filter) {
      ordered.push(filter)
    }
  }
  return ordered
}

/** The option values for a control, keeping every eligible label verbatim. */
function optionsFor(
  filter: PackageFilterDefinition,
  optionPages: Record<string, OptionPage>,
): OptionValue[] {
  return optionPages[filter.id]?.values ?? []
}

/** Render the top-control region of a managed dashboard. */
export function ManagedDashboardFilters({
  filters,
  topFilterIds,
  selections,
  onChange,
  optionPages,
  invalidByControl,
  measureCatalog,
  observedRange,
  onSelectAll,
  busyControlId,
  selectAllError,
  headerExtra,
}: ManagedDashboardFiltersProps) {
  const controls = topControls(filters, topFilterIds)
  if (controls.length === 0) {
    return null
  }

  return (
    <Paper variant="outlined" elevation={0} sx={{ p: 2 }}>
      <Stack
        direction="row"
        sx={{ justifyContent: 'space-between', alignItems: 'center', mb: 1 }}
      >
        <Typography variant="h6">Filters</Typography>
        {headerExtra}
      </Stack>
      <Stack
        direction={{ xs: 'column', md: 'row' }}
        spacing={2}
        sx={{ flexWrap: 'wrap' }}
      >
        {controls.map((filter) => (
          <Box key={filter.id} sx={{ minWidth: 200, flex: '1 1 200px' }}>
            <ManagedFilterControl
              filter={filter}
              value={selections[filter.id]}
              onChange={(value) => onChange(filter.id, value)}
              options={optionsFor(filter, optionPages)}
              measureCatalog={measureCatalog}
              invalidValues={invalidByControl[filter.id] ?? []}
              observedRange={observedRange}
              onSelectAll={onSelectAll}
              busy={busyControlId === filter.id}
              selectAllError={busyControlId === filter.id ? selectAllError : null}
            />
          </Box>
        ))}
      </Stack>
    </Paper>
  )
}

export interface ManagedFilterControlProps {
  filter: PackageFilterDefinition
  value: ManagedControlValue | undefined
  onChange: (value: ManagedControlValue) => void
  options: OptionValue[]
  measureCatalog: MeasureOption[]
  invalidValues: string[]
  observedRange: ManagedObservedRange
  onSelectAll?: (controlId: string) => void
  busy?: boolean
  selectAllError?: string | null
}

/**
 * One managed control, dispatched on the declared control kind.
 *
 * A control whose binding/field/parameter resolves to no request slot, or whose
 * kind this renderer does not implement, renders the explicit unsupported state
 * rather than a dead control.
 */
export function ManagedFilterControl({
  filter,
  value,
  onChange,
  options,
  measureCatalog,
  invalidValues,
  observedRange,
  onSelectAll,
  busy,
  selectAllError,
}: ManagedFilterControlProps) {
  const slot = resolveRequestSlot(filter)
  const label = filter.label

  if (slot === null) {
    return (
      <Alert severity="warning">
        {`Filter "${label}" ${UNSUPPORTED_MANAGED_CONTROL_MESSAGE}`}
      </Alert>
    )
  }

  switch (filter.kind) {
    case PackageControlKind.SELECT:
      return (
        <SelectControl
          label={label}
          value={typeof value === 'string' ? value : null}
          onChange={onChange}
          options={measureCatalog.length > 1 && slot === ManagedRequestSlot.MEASURE
            ? measureCatalog.map((measure) => ({ value: measure.id, label: measure.label }))
            : options}
          invalidValues={invalidValues}
        />
      )

    case PackageControlKind.MULTISELECT:
      return (
        <MultiSelectControl
          filter={filter}
          label={label}
          values={Array.isArray(value) ? value : []}
          onChange={onChange}
          options={options}
          invalidValues={invalidValues}
          onSelectAll={onSelectAll}
          busy={busy}
          selectAllError={selectAllError}
        />
      )

    case PackageControlKind.DATE_INTERVAL:
      return (
        <DateIntervalControl
          label={label}
          value={isInterval(value) ? value : null}
          onChange={onChange}
          observedRange={observedRange}
          synchronized={filter.synchronized_slider === true}
        />
      )

    case PackageControlKind.SEGMENTED:
      return (
        <SegmentedControl
          label={label}
          value={typeof value === 'number' ? value : null}
          onChange={onChange}
          options={options}
        />
      )

    case PackageControlKind.NUMBER:
      return (
        <NumberControl
          label={label}
          value={typeof value === 'number' ? value : null}
          onChange={onChange}
          minimum={filter.minimum ?? null}
        />
      )

    default:
      return (
        <Alert severity="warning">
          {`Filter "${label}" ${UNSUPPORTED_MANAGED_CONTROL_MESSAGE}`}
        </Alert>
      )
  }
}

function isInterval(value: ManagedControlValue | undefined): value is QueryDateInterval {
  return (
    typeof value === 'object' &&
    value !== null &&
    !Array.isArray(value) &&
    typeof value.start === 'string' &&
    typeof value.end === 'string'
  )
}

interface SelectControlProps {
  label: string
  value: string | null
  onChange: (value: ManagedControlValue) => void
  options: OptionValue[]
  invalidValues: string[]
}

function SelectControl({ label, value, onChange, options, invalidValues }: SelectControlProps) {
  const invalid = invalidValues.length > 0
  return (
    <FormControl fullWidth size="small" error={invalid}>
      <InputLabel id={`managed-select-${label}`}>{label}</InputLabel>
      <Select
        labelId={`managed-select-${label}`}
        label={label}
        value={value ?? ''}
        displayEmpty
        onChange={(event: SelectChangeEvent<string>) => {
          const next = event.target.value
          onChange(next === '' ? null : next)
        }}
      >
        <MenuItem value="">
          <em>{MANAGED_ALL_SELECTION_LABEL}</em>
        </MenuItem>
        {options.map((option) => (
          <MenuItem key={option.value} value={option.value}>
            {option.label}
          </MenuItem>
        ))}
      </Select>
      {invalid && (
        <FormHelperText>{MANAGED_INVALID_SELECTION_MESSAGE}</FormHelperText>
      )}
    </FormControl>
  )
}

interface MultiSelectControlProps {
  filter: PackageFilterDefinition
  label: string
  values: string[]
  onChange: (value: ManagedControlValue) => void
  options: OptionValue[]
  invalidValues: string[]
  onSelectAll?: (controlId: string) => void
  busy?: boolean
  selectAllError?: string | null
}

function MultiSelectControl({
  filter,
  label,
  values,
  onChange,
  options,
  invalidValues,
  onSelectAll,
  busy,
  selectAllError,
}: MultiSelectControlProps) {
  const emptyHint =
    filter.unselected_label ?? MANAGED_ALL_SELECTION_LABEL
  const invalid = invalidValues.length > 0
  const selectAllId = `managed-multiselect-${filter.id}`

  return (
    <FormControl fullWidth size="small" error={invalid}>
      <InputLabel id={selectAllId}>{label}</InputLabel>
      <Select<string[]>
        multiple
        labelId={selectAllId}
        label={label}
        value={values}
        onChange={(event: SelectChangeEvent<string[]>) => {
          const raw = event.target.value
          onChange(typeof raw === 'string' ? raw.split(',') : [...raw])
        }}
        renderValue={(selected) => {
          if (selected.length === 0) {
            return <em>{emptyHint}</em>
          }
          return (
            <Box sx={{ display: 'flex', flexWrap: 'wrap', gap: 0.5 }}>
              {selected.map((item) => (
                <Chip key={item} label={item} size="small" />
              ))}
            </Box>
          )
        }}
        MenuProps={{ autoFocus: false }}
      >
        {filter.select_all_and_clear && (
          <MenuItem
            value="__select_all__"
            onClick={(event) => {
              event.preventDefault()
              event.stopPropagation()
              onSelectAll?.(filter.id)
            }}
            disabled={busy}
          >
            {busy && <CircularProgress size={16} sx={{ mr: 1 }} />}
            <ListItemText primary={busy ? MANAGED_OPTION_BUSY_MESSAGE : 'Select all'} />
          </MenuItem>
        )}
        {options.map((option) => (
          <MenuItem key={option.value} value={option.value}>
            <Checkbox checked={values.includes(option.value)} />
            <ListItemText primary={option.label} />
          </MenuItem>
        ))}
        {filter.select_all_and_clear && (
          <MenuItem value="__clear_all__" onClick={() => onChange([])}>
            <ListItemText primary="Clear" />
          </MenuItem>
        )}
      </Select>
      {invalid && (
        <FormHelperText>{MANAGED_INVALID_SELECTION_MESSAGE}</FormHelperText>
      )}
      {selectAllError && <FormHelperText error>{selectAllError}</FormHelperText>}
    </FormControl>
  )
}

interface DateIntervalControlProps {
  label: string
  value: QueryDateInterval | null
  onChange: (value: ManagedControlValue) => void
  observedRange: ManagedObservedRange
  synchronized: boolean
}

function DateIntervalControl({
  label,
  value,
  onChange,
  observedRange,
  synchronized,
}: DateIntervalControlProps) {
  // Drafts mirror the civil-date selection while a partial/reversed edit is in
  // progress, so no invalid request is issued from an intermediate state.
  const [draftStart, setDraftStart] = useState<string>(value?.start ?? '')
  const [draftEnd, setDraftEnd] = useState<string>(value?.end ?? '')

  /* eslint-disable react-hooks/set-state-in-effect -- mirror the committed interval into local drafts */
  useEffect(() => {
    setDraftStart(value?.start ?? '')
    setDraftEnd(value?.end ?? '')
  }, [value?.start, value?.end])
  /* eslint-enable react-hooks/set-state-in-effect */

  const boundsAvailable = !!observedRange.start && !!observedRange.end
  const span = civilDaySpan(observedRange.start, observedRange.end) ?? 0
  const reversed = draftStart !== '' && draftEnd !== '' && draftStart > draftEnd
  const partial = (draftStart === '') !== (draftEnd === '')

  // Commit only a complete, ordered interval; a partial or reversed draft issues
  // no request (normalization also refuses it, this is the visible guard).
  const commitDraft = (start: string, end: string) => {
    if (start !== '' && end !== '' && start <= end) {
      onChange({ start, end })
    }
  }

  const sliderValue: [number, number] = [
    Math.max(0, civilDaySpan(observedRange.start, draftStart || observedRange.start) ?? 0),
    Math.min(span, civilDaySpan(observedRange.start, draftEnd || observedRange.end) ?? span),
  ]

  const startDate = parseCivilDate(observedRange.start ?? '')
  const endDate = parseCivilDate(observedRange.end ?? '')

  if (!boundsAvailable) {
    return (
      <Alert severity="info">
        {`${label}: no observed date range is available yet.`}
      </Alert>
    )
  }

  return (
    <LocalizationProvider dateAdapter={AdapterDateFns}>
      <Stack spacing={1}>
        <Typography variant="caption" color="text.secondary">
          {label}
        </Typography>
        <Stack direction="row" spacing={1}>
          <DatePicker
            label={`${label} start`}
            value={parseCivilDate(draftStart)}
            minDate={startDate ?? undefined}
            maxDate={endDate ?? undefined}
            onChange={(date) => {
              const next = formatCivilDate(date) ?? ''
              setDraftStart(next)
              commitDraft(next, draftEnd)
            }}
            slotProps={{ textField: { size: 'small', fullWidth: true } }}
          />
          <DatePicker
            label={`${label} end`}
            value={parseCivilDate(draftEnd)}
            minDate={startDate ?? undefined}
            maxDate={endDate ?? undefined}
            onChange={(date) => {
              const next = formatCivilDate(date) ?? ''
              setDraftEnd(next)
              commitDraft(draftStart, next)
            }}
            slotProps={{ textField: { size: 'small', fullWidth: true } }}
          />
        </Stack>
        {synchronized && (
          <Slider
            value={sliderValue}
            min={0}
            max={span}
            step={1}
            marks={[{ value: 0 }, { value: span }]}
            valueLabelDisplay="auto"
            disableSwap
            onChange={(_event, next) => {
              const [from, to] = next as [number, number]
              const nextStart = shiftCivilDate(observedRange.start!, from)
              const nextEnd = shiftCivilDate(observedRange.start!, to)
              setDraftStart(nextStart)
              setDraftEnd(nextEnd)
              commitDraft(nextStart, nextEnd)
            }}
          />
        )}
        {(reversed || partial) && (
          <FormHelperText error>
            {reversed
              ? 'The start date must not be after the end date.'
              : 'Choose both dates to apply the range.'}
          </FormHelperText>
        )}
      </Stack>
    </LocalizationProvider>
  )
}

/** Shift a civil date by whole days without a UTC round-trip. */
function shiftCivilDate(base: string, days: number): string {
  const parsed = parseCivilDate(base)
  if (!parsed) {
    return base
  }
  parsed.setDate(parsed.getDate() + days)
  return formatCivilDate(parsed) ?? base
}

interface SegmentedControlProps {
  label: string
  value: number | null
  onChange: (value: ManagedControlValue) => void
  options: OptionValue[]
}

function SegmentedControl({ label, value, onChange, options }: SegmentedControlProps) {
  const numeric = options
    .map((option) => ({ ...option, year: Number(option.value) }))
    .filter((option) => Number.isFinite(option.year))

  return (
    <Stack spacing={0.5}>
      <Typography variant="caption" color="text.secondary">
        {label}
      </Typography>
      <ToggleButtonGroup
        exclusive
        size="small"
        value={value}
        onChange={(_event, next: number | null) => {
          onChange(next)
        }}
      >
        {numeric.map((option) => (
          <ToggleButton key={option.value} value={option.year}>
            {option.label}
          </ToggleButton>
        ))}
      </ToggleButtonGroup>
    </Stack>
  )
}

interface NumberControlProps {
  label: string
  value: number | null
  onChange: (value: ManagedControlValue) => void
  minimum: number | null
}

function NumberControl({ label, value, onChange, minimum }: NumberControlProps) {
  const [draft, setDraft] = useState<string>(value === null ? '' : String(value))

  /* eslint-disable react-hooks/set-state-in-effect -- mirror the committed number into the local draft */
  useEffect(() => {
    setDraft(value === null ? '' : String(value))
  }, [value])
  /* eslint-enable react-hooks/set-state-in-effect */

  const parse = (raw: string): number | null => {
    if (raw.trim() === '') {
      return null
    }
    const parsed = Number(raw)
    if (!Number.isFinite(parsed) || parsed < 0) {
      return null
    }
    return parsed
  }

  const invalidDraft = draft.trim() !== '' && parse(draft) === null

  return (
    <TextField
      fullWidth
      size="small"
      type="number"
      label={label}
      value={draft}
      error={invalidDraft}
      helperText={
        invalidDraft ? 'Enter a finite number of zero or greater.' : undefined
      }
      slotProps={{ htmlInput: { min: minimum ?? 0, step: 'any' } }}
      onChange={(event) => {
        const raw = event.target.value
        setDraft(raw)
        // An empty or invalid draft commits "unset", never a silent 0.
        onChange(parse(raw))
      }}
    />
  )
}
