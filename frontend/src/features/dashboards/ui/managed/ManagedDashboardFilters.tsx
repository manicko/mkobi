import { memo, useEffect, useId, useLayoutEffect, useMemo, useRef, useState } from 'react'
import type { FocusEvent, KeyboardEvent, MouseEvent, ReactNode } from 'react'
import {
  Alert,
  Box,
  Button,
  Checkbox,
  Chip,
  CircularProgress,
  FormControl,
  FormHelperText,
  IconButton,
  InputAdornment,
  InputLabel,
  ListItemText,
  MenuItem,
  Paper,
  Popover,
  Select,
  Slider,
  Stack,
  TextField,
  ToggleButton,
  ToggleButtonGroup,
  Typography,
} from '@mui/material'
import CalendarMonthIcon from '@mui/icons-material/CalendarMonth'
import { LocalizationProvider } from '@mui/x-date-pickers/LocalizationProvider'
import { AdapterDateFns } from '@mui/x-date-pickers/AdapterDateFns'
import { DatePicker } from '@mui/x-date-pickers/DatePicker'
import { DateCalendar } from '@mui/x-date-pickers/DateCalendar'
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
  isCivilDateInterval,
  parseCivilDate,
  resolveRequestSlot,
  type ManagedControlSelections,
  type ManagedControlValue,
  type ManagedObservedRange,
} from '../../model/managedDashboardState'
import { ManagedV2MultiSelect } from './ManagedV2MultiSelect'
import { isRowOptionControl } from '../../model/managedDashboardExportSnapshot'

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

export interface ManagedOptionActions {
  onSelectAll?: (controlId: string) => void
  onLoadMore?: (controlId: string) => void
  onRetryOptions?: (controlId: string) => void
  busyControlId?: string | null
  optionErrors?: Record<string, string>
  hasMoreOptions?: Record<string, boolean>
  optionActionsDisabled?: boolean
  entityScopeV2?: boolean
  optionSearch?: Readonly<Record<string, string>>
  onSearchOptions?: (controlId: string, search: string) => void
}

/**
 * The single Apply action the whole filter panel shares.
 *
 * `dirty` states that the draft differs from the applied selection; `disabled`
 * also covers a pending validity check or a missing required choice, and
 * `pending` names a check or read still in flight without blocking edits.
 */
export interface ManagedApplyAction {
  dirty: boolean
  disabled: boolean
  pending: boolean
  /** The surfaced outcome of a refused Apply; absent for an accepted one. */
  notice?: string | null
  onApply: () => void
  onDiscard: () => void
}

interface ManagedDashboardFiltersProps extends ManagedOptionActions {
  filters: PackageFilterDefinition[]
  topFilterIds: string[]
  selections: ManagedControlSelections
  onChange: (controlId: string, value: ManagedControlValue) => void
  optionPages: Record<string, OptionPage>
  invalidByControl: Record<string, string[]>
  measureCatalog: MeasureOption[]
  observedRange: ManagedObservedRange
  headerExtra?: ReactNode
  /** The shared Apply affordance; absent renders no Apply row. */
  apply?: ManagedApplyAction
  /**
   * Accepted proof resolved for selected values, keyed by control id then value.
   * It covers options that left the current page under the current authority.
   */
  selectedLabels?: Record<string, Record<string, string>>
  /** The accepted relation's eligible values per control (`validity.valid`). */
  acceptedValidValues?: Record<string, readonly string[]>
}

/** Shown on the Apply row while the draft's validity is still being checked. */
export const MANAGED_APPLY_PENDING_LABEL = 'Checking filters…'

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
  return optionPages[filter.id]?.values ?? NO_OPTIONS
}

/** Constants the panel hands a control when a value is absent, so identity is stable. */
const NO_OPTIONS: OptionValue[] = []
const NO_VALUES: string[] = []
const NO_INVALID_VALUES: string[] = []

/**
 * The callbacks one control owns.
 *
 * A control's handler is stable while the panel's own `onChange` and the
 * control's id are: the panel re-renders for the draft, but a control whose
 * value did not change must keep every prop identity so it can bail out
 * (task 369 criterion 2).
 */
interface ManagedControlBindings {
  readonly onChange: (value: ManagedControlValue) => void
  readonly onClear: () => void
  readonly onSearch: (text: string) => void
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
  onLoadMore,
  onRetryOptions,
  busyControlId,
  optionErrors,
  hasMoreOptions,
  optionActionsDisabled,
  entityScopeV2,
  optionSearch,
  onSearchOptions,
  selectedLabels,
  acceptedValidValues,
  apply,
  headerExtra,
}: ManagedDashboardFiltersProps) {
  const controls = useMemo(() => topControls(filters, topFilterIds), [filters, topFilterIds])
  const bindings = useMemo(() => {
    const byControl = new Map<string, ManagedControlBindings>()
    for (const control of controls) {
      byControl.set(control.id, {
        onChange: (value) => onChange(control.id, value),
        onClear: () => onChange(control.id, []),
        onSearch: (text) => onSearchOptions?.(control.id, text),
      })
    }
    return byControl
  }, [controls, onChange, onSearchOptions])
  if (controls.length === 0) {
    return null
  }
  return (
    <Paper variant="outlined" elevation={0} sx={{ p: 2 }}>
      {!entityScopeV2 && (
        <Stack direction="row" sx={{ justifyContent: 'space-between', alignItems: 'center', mb: 1 }}>
          <Typography variant="h6">Filters</Typography>
          {headerExtra}
        </Stack>
      )}
      {entityScopeV2 && headerExtra && <Box sx={{ mb: 1, width: '100%' }}>{headerExtra}</Box>}
      <Stack
        direction={{ xs: 'column', md: 'row' }}
        spacing={entityScopeV2 ? 0 : 2}
        sx={entityScopeV2 ? {
          display: 'grid',
          gap: 2,
          alignItems: 'start',
          gridTemplateColumns: {
            xs: 'minmax(0, 1fr)', sm: 'repeat(2, minmax(0, 1fr))',
            md: 'repeat(3, minmax(0, 1fr))',
            xl: 'minmax(0, 1fr) minmax(0, 1.23fr) minmax(0, 1.65fr) minmax(0, 1fr) minmax(0, 1fr) minmax(0, 1.23fr)',
          },
        } : { flexWrap: 'wrap' }}
      >
        {controls.map((filter) => {
          const binding = bindings.get(filter.id)
          if (!binding) return null
          return (
            <Box
              key={filter.id}
              sx={entityScopeV2 ? { minWidth: 0 } : filter.kind === PackageControlKind.DATE_INTERVAL
                ? {
                  minWidth: { xs: 0, md: 440 },
                  width: { xs: '100%', md: 'auto' },
                  flex: { xs: '1 1 auto', md: '1 1 440px' },
                }
                : {
                  minWidth: { xs: 0, md: 200 },
                  width: { xs: '100%', md: 'auto' },
                  flex: { xs: '1 1 auto', md: '1 1 200px' },
                }}
            >
              <ManagedFilterControl
                filter={filter}
                value={selections[filter.id]}
                onChange={binding.onChange}
                onClear={binding.onClear}
                onSearchControl={binding.onSearch}
                options={optionsFor(filter, optionPages)}
                measureCatalog={measureCatalog}
                invalidValues={invalidByControl[filter.id] ?? NO_INVALID_VALUES}
                observedRange={observedRange}
                onSelectAll={onSelectAll}
                onLoadMore={onLoadMore}
                onRetryOptions={onRetryOptions}
                selectedLabels={selectedLabels?.[filter.id]}
                acceptedValidValues={acceptedValidValues?.[filter.id] ?? optionPages[filter.id]?.validity?.valid}
                hasMore={hasMoreOptions?.[filter.id]}
                busy={busyControlId === filter.id}
                actionError={optionErrors?.[filter.id]}
                actionsDisabled={optionActionsDisabled || !!busyControlId}
                entityScopeV2={entityScopeV2}
                searchValue={optionSearch?.[filter.id]}
              />
            </Box>
          )
        })}
      </Stack>
      {apply && (
        <Stack direction="row" spacing={1} sx={{ mt: 1.5, alignItems: 'center' }}>
          <Button variant="contained" size="small" data-testid="managed-apply" onClick={apply.onApply} disabled={apply.disabled}>
            Apply
          </Button>
          <Button size="small" onClick={apply.onDiscard} disabled={!apply.dirty}>
            Discard
          </Button>
          {apply.pending && (
            <Typography variant="caption" color="text.secondary" data-testid="managed-apply-pending">
              {MANAGED_APPLY_PENDING_LABEL}
            </Typography>
          )}
          {!apply.pending && apply.notice && (
            <Typography variant="caption" color="error" data-testid="managed-apply-notice">
              {apply.notice}
            </Typography>
          )}
          {!apply.pending && !apply.notice && apply.dirty && (
            <Typography variant="caption" color="text.secondary">Unapplied changes</Typography>
          )}
        </Stack>
      )}
    </Paper>
  )
}

export interface ManagedFilterControlProps {
  filter: PackageFilterDefinition
  value: ManagedControlValue | undefined
  onChange: (value: ManagedControlValue) => void
  /** Clear this control's selection (the "all" affordance). */
  onClear: () => void
  /** The control's search text changed; keyed to this control by the caller. */
  onSearchControl: (text: string) => void
  options: OptionValue[]
  measureCatalog: MeasureOption[]
  invalidValues: string[]
  observedRange: ManagedObservedRange
  onSelectAll?: (controlId: string) => void
  onLoadMore?: (controlId: string) => void
  onRetryOptions?: (controlId: string) => void
  hasMore?: boolean
  actionsDisabled?: boolean
  busy?: boolean
  actionError?: string | null
  entityScopeV2?: boolean
  searchValue?: string
  /** Friendly labels for this control's selected values that left the page. */
  selectedLabels?: Readonly<Record<string, string>>
  /**
   * The accepted relation's eligible values (`validity.valid`) for this control.
   * A row option control reads an eligible selected value as its own label, which
   * is the export's rule; an opaque parameter id is never promoted.
   */
  acceptedValidValues?: readonly string[]
}

/**
 * One managed control, dispatched on the declared control kind.
 *
 * A control whose binding/field/parameter resolves to no request slot, or whose
 * kind this renderer does not implement, renders the explicit unsupported state
 * rather than a dead control.
 *
 * The control is memoised (task 369 criterion 2): the panel re-renders when the
 * draft changes, and only the edited control — or one whose own inputs changed —
 * may re-render. Its callbacks arrive pre-bound to this control so their
 * identity is the panel's, not a new closure per render.
 */
export const ManagedFilterControl = memo(function ManagedFilterControl({
  filter,
  value,
  onChange,
  onClear,
  onSearchControl,
  options,
  measureCatalog,
  invalidValues,
  observedRange,
  onSelectAll,
  onLoadMore,
  onRetryOptions,
  hasMore,
  actionsDisabled,
  busy,
  actionError,
  entityScopeV2 = false,
  searchValue,
  selectedLabels,
  acceptedValidValues,
}: ManagedFilterControlProps) {
  const slot = resolveRequestSlot(filter, entityScopeV2)
  const label = filter.label
  // The search surface is one stable value while its text is unchanged.
  const search = useMemo(
    () => ({ value: searchValue ?? '', onChange: onSearchControl }),
    [searchValue, onSearchControl],
  )

  if (slot === null) {
    return (
      <Alert severity="warning">
        {`Filter "${label}" ${UNSUPPORTED_MANAGED_CONTROL_MESSAGE}`}
      </Alert>
    )
  }

  const renderControl = () => {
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
          allowEmpty={slot !== ManagedRequestSlot.DIMENSION_MODE &&
            !(entityScopeV2 && filter.required === true)}
          selectedLabels={selectedLabels}
          rowOptionControl={isRowOptionControl(filter)}
          acceptedValidValues={acceptedValidValues}
        />
      )

    case PackageControlKind.MULTISELECT:
      if (entityScopeV2 && (slot === ManagedRequestSlot.ENTITY_IDS || slot === ManagedRequestSlot.CATEGORY)) {
        return (
          <ManagedV2MultiSelect
            controlId={filter.id}
            label={label}
            emptyHint={filter.unselected_label}
            values={Array.isArray(value) ? value : NO_VALUES}
            options={options}
            invalidValues={invalidValues}
            onChange={onChange}
            search={search}
            hasMore={hasMore}
            busy={busy}
            actionsDisabled={actionsDisabled}
            actionError={actionError}
            onLoadMore={onLoadMore}
            onRetry={onRetryOptions}
            onClear={onClear}
            selectedLabels={selectedLabels}
            rowOptionControl={isRowOptionControl(filter)}
            acceptedValidValues={acceptedValidValues}
          />
        )
      }
      return (
        <MultiSelectControl
          filter={filter}
          label={label}
          values={Array.isArray(value) ? value : NO_VALUES}
          onChange={onChange}
          options={options}
          invalidValues={invalidValues}
          search={entityScopeV2 && (slot === ManagedRequestSlot.ENTITY_IDS || slot === ManagedRequestSlot.CATEGORY)
            ? search : undefined}
        />
      )

    case PackageControlKind.DATE_INTERVAL:
      return entityScopeV2 ? (
        <CivilRangeControl label={label} value={isInterval(value) ? value : null} onChange={onChange} observedRange={observedRange} />
      ) : (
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
          wrap={entityScopeV2}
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
  const optionBacked = filter.kind === PackageControlKind.SELECT ||
    filter.kind === PackageControlKind.MULTISELECT || filter.kind === PackageControlKind.SEGMENTED
  // The compact V2 category/entity slot hosts its actions inside the open surface.
  const compactV2 = entityScopeV2 &&
    (slot === ManagedRequestSlot.ENTITY_IDS || slot === ManagedRequestSlot.CATEGORY)
  return (
    <Stack spacing={1}>
      {renderControl()}
      {optionBacked && !compactV2 && (
        <Stack direction="row" spacing={1} sx={{ flexWrap: 'wrap' }}>
          {entityScopeV2 && (slot === ManagedRequestSlot.ENTITY_IDS || slot === ManagedRequestSlot.CATEGORY) ? (
            <Button size="small" onClick={onClear}>{filter.unselected_label ?? `All ${label}`}</Button>
          ) : filter.select_all_and_clear && (
            <>
              <Button size="small" disabled={actionsDisabled} onClick={() => onSelectAll?.(filter.id)}>Select all</Button>
              <Button size="small" onClick={onClear}>Clear</Button>
            </>
          )}
          {hasMore && <Button size="small" disabled={actionsDisabled} onClick={() => onLoadMore?.(filter.id)}>Load more</Button>}
          {actionError && <Button size="small" disabled={actionsDisabled} onClick={() => onRetryOptions?.(filter.id)}>Retry</Button>}
        </Stack>
      )}
      {busy && <Stack direction="row" spacing={1}><CircularProgress size={16} /><Typography variant="caption">Loading options…</Typography></Stack>}
      {actionError && <FormHelperText error role="alert">{actionError}</FormHelperText>}
    </Stack>
  )
})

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
  allowEmpty?: boolean
  /**
   * Accepted proof for this control's selected values under the current
   * authority. It renders a value whose option is off the current page without
   * making that option selectable.
   */
  selectedLabels?: Readonly<Record<string, string>>
  /**
   * Whether this control is a row option control whose values the API names by
   * themselves, so an eligible off-page selected value is its own label. The
   * caller passes the export's own predicate, so screen and export cannot diverge.
   */
  rowOptionControl?: boolean
  /**
   * The accepted relation's eligible values (`validity.valid`). Row option
   * promotion needs this evidence; without it, or for a parameter control, a
   * value is never promoted to its own text.
   */
  acceptedValidValues?: readonly string[]
}

/**
 * Whether a row option control's own text is a proven label for `value`: the
 * value belongs to a row option control and the accepted relation evidences it as
 * eligible, exactly the export's rule (see `acceptedValueLabel`). Eligibility
 * alone never promotes an opaque parameter identifier.
 */
function isProvenRowValue(
  rowOptionControl: boolean,
  acceptedValidValues: readonly string[],
  value: string,
): boolean {
  return rowOptionControl && acceptedValidValues.includes(value)
}

/**
 * The read-only display row a single-select adds for an accepted off-page value.
 *
 * MUI renders the raw value when it is in no `MenuItem`, and the accepted pages
 * can drop a valid selection after a server search or page turn. The label is
 * resolved from the current page's option first, then the accepted proof (a real
 * label always outranks the value's own text), then — for a row option control
 * whose eligible value is its own label, exactly as the export resolves it — the
 * value itself. A value no accepted answer named returns `undefined` and is never
 * promoted to its own text. The row exists only to name the value, so it keeps
 * its theme colour and stays out of pointer interaction.
 */
function offPageOptionLabel(
  value: string,
  options: readonly OptionValue[],
  rowOptionControl: boolean,
  acceptedValidValues: readonly string[],
  selectedLabels: Readonly<Record<string, string>>,
): string | undefined {
  return options.find((option) => option.value === value)?.label ??
    selectedLabels[value] ??
    (isProvenRowValue(rowOptionControl, acceptedValidValues, value) ? value : undefined)
}

const SelectControl = memo(function SelectControl({
  label, value, onChange, options, invalidValues, allowEmpty = true,
  selectedLabels = {}, rowOptionControl = false, acceptedValidValues = [],
}: SelectControlProps) {
  const labelId = useId()
  const invalid = invalidValues.length > 0
  const onPage = value !== null && options.some((option) => option.value === value)
  // A required single select has no empty item, and the API excludes a control's
  // own selected values from its page (`exclude_own_selection_from_options`), so
  // the current value is routinely absent from `options`. It is still displayable
  // when `offPageOptionLabel` can prove a label: a page label, a retained
  // presentation label, or — for a row option control only — the value the
  // accepted relation evidences. An opaque parameter id resolves to nothing, so
  // this never invents a label for one.
  const offPageLabel = value !== null && !onPage
    ? offPageOptionLabel(value, options, rowOptionControl, acceptedValidValues, selectedLabels)
    : undefined
  const displayable = value !== null && (allowEmpty || onPage || offPageLabel !== undefined)
  return (
    <FormControl fullWidth size="small" error={invalid}>
      <InputLabel id={labelId} shrink>{label}</InputLabel>
      <Select
        labelId={labelId}
        label={label}
        value={displayable ? value : ''}
        displayEmpty
        onChange={(event: SelectChangeEvent<string>) => {
          const next = event.target.value
          onChange(next === '' ? null : next)
        }}
      >
        {allowEmpty && <MenuItem value=""><em>{MANAGED_ALL_SELECTION_LABEL}</em></MenuItem>}
        {options.map((option) => (
          <MenuItem key={option.value} value={option.value}>
            {option.label}
          </MenuItem>
        ))}
        {value !== null && offPageLabel !== undefined && (
          <MenuItem
            value={value}
            disabled
            aria-readonly="true"
            sx={{ pointerEvents: 'none', opacity: 1 }}
          >
            {offPageLabel}
          </MenuItem>
        )}
      </Select>
      {invalid && (
        <FormHelperText>{MANAGED_INVALID_SELECTION_MESSAGE}</FormHelperText>
      )}
    </FormControl>
  )
})

interface MultiSelectControlProps {
  filter: PackageFilterDefinition
  label: string
  values: string[]
  onChange: (value: ManagedControlValue) => void
  options: OptionValue[]
  invalidValues: string[]
  search?: { value: string; onChange: (text: string) => void }
}

const MultiSelectControl = memo(function MultiSelectControl({
  filter,
  label,
  values,
  onChange,
  options,
  invalidValues,
  search,
}: MultiSelectControlProps) {
  const emptyHint = filter.unselected_label ?? MANAGED_ALL_SELECTION_LABEL
  const invalid = invalidValues.length > 0
  const selectAllId = `managed-multiselect-${filter.id}`
  const listRef = useRef<HTMLUListElement>(null)
  const menuOpenRef = useRef(false)
  const focusedOptionRef = useRef<HTMLElement | null>(null)

  useLayoutEffect(() => {
    const list = listRef.current
    // A context refresh may remove the focused candidate before validity adds
    // it back as a selected option. Keep keyboard events inside the open menu.
    const focused = focusedOptionRef.current
    if (menuOpenRef.current && list && focused && !focused.isConnected &&
      list.ownerDocument.activeElement === list.ownerDocument.body) {
      list.focus()
    }
  }, [options])

  return (
    <>
    {search && <TextField size="small" label={`${label} search`} value={search.value}
      onChange={(event) => search.onChange(event.target.value)} />}
    <FormControl fullWidth size="small" error={invalid}>
      <InputLabel id={selectAllId}>{label}</InputLabel>
      <Select<string[]>
        multiple
        labelId={selectAllId}
        label={label}
        value={values}
        onOpen={() => { menuOpenRef.current = true }}
        onClose={() => { menuOpenRef.current = false; focusedOptionRef.current = null }}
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
        MenuProps={{ slotProps: { list: {
          ref: listRef,
          onFocusCapture: (event: FocusEvent<HTMLUListElement>) => { focusedOptionRef.current = event.target },
          onBlurCapture: (event: FocusEvent<HTMLUListElement>) => {
            if (event.relatedTarget && !event.currentTarget.contains(event.relatedTarget)) {
              focusedOptionRef.current = null
            }
          },
        } } }}
      >
        {options.map((option) => (
          <MenuItem key={option.value} value={option.value}>
            <Checkbox checked={values.includes(option.value)} />
            <ListItemText primary={option.label} />
          </MenuItem>
        ))}
      </Select>
      {invalid && (
        <FormHelperText>{MANAGED_INVALID_SELECTION_MESSAGE}</FormHelperText>
      )}
    </FormControl>
    </>
  )
})

interface DateIntervalControlProps {
  label: string
  value: QueryDateInterval | null
  onChange: (value: ManagedControlValue) => void
  observedRange: ManagedObservedRange
  synchronized: boolean
}

/** Rendered in the closed period field when neither a selection nor an observed range is known. */
export const MANAGED_PERIOD_UNSET_LABEL = 'Select period'

/** A civil-date day (`yyyy-MM-dd` semantics) as the design's `dd.MM.yyyy`, with no timezone conversion. */
function formatRangeDay(day: string): string {
  const match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(day)
  return match ? `${match[3]}.${match[2]}.${match[1]}` : day
}

/**
 * The closed period field's text. A committed selection wins; otherwise the
 * effective query's known observed range is shown as a derived hint (it is what
 * the server already bounds the read to), and with neither the field stays an
 * honest unset label instead of fabricating dates.
 */
function periodFieldText(value: QueryDateInterval | null, observedRange: ManagedObservedRange): string {
  const interval = value ?? (observedRange.start && observedRange.end
    ? { start: observedRange.start, end: observedRange.end }
    : null)
  return interval ? `${formatRangeDay(interval.start)} – ${formatRangeDay(interval.end)}` : MANAGED_PERIOD_UNSET_LABEL
}

/**
 * The V2 period control: a 40 px outlined, persistently labelled range field
 * with a calendar affordance. Opening, cancelling or clearing the surface never
 * commits; only a completed start-then-end calendar selection calls `onChange`.
 */
const CivilRangeControl = memo(function CivilRangeControl({ label, value, onChange, observedRange }: Omit<DateIntervalControlProps, 'synchronized'>) {
  const [draft, setDraft] = useState<{ start: string | null; anchor: HTMLInputElement } | null>(null)
  const close = () => setDraft(null)
  const open = (anchor: HTMLInputElement) => setDraft({ start: null, anchor })
  const start = draft?.start ?? null
  const endpoints = [observedRange.start, observedRange.end, value?.start, value?.end, start]
    .flatMap((day) => day ? [day] : []).sort()
  const minimum = parseCivilDate(endpoints[0] ?? '')
  const maximum = parseCivilDate(endpoints.at(-1) ?? '')
  const boundedYears = minimum !== null && maximum !== null && maximum.getFullYear() - minimum.getFullYear() < 150
  const text = periodFieldText(value, observedRange)
  return (
    <>
      <TextField
        fullWidth
        size="small"
        label={label}
        value={text}
        placeholder={MANAGED_PERIOD_UNSET_LABEL}
        slotProps={{
          inputLabel: { shrink: true },
          htmlInput: {
            readOnly: true,
            'aria-haspopup': 'dialog',
            'aria-expanded': draft !== null,
            onClick: (event: MouseEvent<HTMLInputElement>) => open(event.currentTarget),
            onKeyDown: (event: KeyboardEvent<HTMLInputElement>) => {
              if (event.key === 'Enter' || event.key === ' ' || event.key === 'ArrowDown') {
                event.preventDefault()
                open(event.currentTarget)
              }
            },
          },
          input: {
            endAdornment: (
              <InputAdornment position="end">
                <IconButton size="small" aria-label={`Open ${label.toLowerCase()} calendar`}
                  onClick={(event) => open(event.currentTarget.closest('.MuiInputBase-root')!.querySelector('input')!)}>
                  <CalendarMonthIcon fontSize="small" />
                </IconButton>
              </InputAdornment>
            ),
          },
        }}
        sx={{ '& .MuiOutlinedInput-root': { height: 40 }, '& input': { cursor: 'pointer' } }}
      />
      <Popover open={draft !== null} anchorEl={draft?.anchor ?? null} onClose={close}
        slotProps={{ paper: { role: 'dialog', 'aria-label': label } }}>
        {draft && <Stack spacing={1} sx={{ p: 1 }}>
          <Typography sx={{ px: 2 }} aria-live="polite">{start ? 'Choose end date' : 'Choose start date'}</Typography>
          <LocalizationProvider dateAdapter={AdapterDateFns}>
            <DateCalendar key={start === null ? 'start' : 'end'} autoFocus value={null}
              views={boundedYears ? ['year', 'day'] : ['day']} openTo="day"
              minDate={parseCivilDate(start ?? '') ?? (boundedYears ? minimum : parseCivilDate('0001-01-01')) ?? undefined}
              maxDate={(boundedYears ? maximum : parseCivilDate('9999-12-31')) ?? undefined}
              referenceDate={parseCivilDate(start ?? value?.start ?? '') ?? (boundedYears ? maximum : undefined)}
              onChange={(date, selectionState, selectedView) => {
                if (selectionState !== 'finish' || selectedView !== 'day') return
                const day = formatCivilDate(date)
                if (!day) return
                if (!start) setDraft({ ...draft, start: day })
                else if (isCivilDateInterval({ start, end: day })) {
                  onChange({ start, end: day })
                  close()
                }
              }} />
          </LocalizationProvider>
          <Stack direction="row" spacing={1} sx={{ justifyContent: 'flex-end' }}>
            <Button onClick={close}>Cancel</Button>
            {value && <Button onClick={() => { onChange(null); close() }}>Clear range</Button>}
          </Stack>
        </Stack>}
      </Popover>
    </>
  )
})

const DateIntervalControl = memo(function DateIntervalControl({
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
        <Stack direction={{ xs: 'column', sm: 'row' }} spacing={1}>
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
            getAriaLabel={(index) => `${label} ${index === 0 ? 'start' : 'end'}`}
            getAriaValueText={(days) => shiftCivilDate(observedRange.start!, days)}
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
})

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
  wrap?: boolean
}

const SegmentedControl = memo(function SegmentedControl({ label, value, onChange, options, wrap }: SegmentedControlProps) {
  const numeric = options
    .map((option) => ({ ...option, year: Number(option.value) }))
    .filter((option) => Number.isFinite(option.year))

  return (
    <Stack spacing={0.5}>
      <Typography variant="caption" color="text.secondary">
        {label}
      </Typography>
      <ToggleButtonGroup
        aria-label={label}
        exclusive
        size="small"
        value={value}
        sx={wrap ? {
          flexWrap: 'wrap', maxWidth: '100%', gap: 0.5,
          '& .MuiToggleButtonGroup-grouped.MuiToggleButton-root': { margin: 0, border: '1px solid', borderColor: 'divider', borderRadius: 1 },
        } : undefined}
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
})

interface NumberControlProps {
  label: string
  value: number | null
  onChange: (value: ManagedControlValue) => void
  minimum: number | null
}

const NumberControl = memo(function NumberControl({ label, value, onChange, minimum }: NumberControlProps) {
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
})
