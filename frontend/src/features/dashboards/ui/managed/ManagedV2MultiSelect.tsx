import { memo, useCallback, useEffect, useId, useLayoutEffect, useRef, useState } from 'react'
import type { FocusEvent, KeyboardEvent } from 'react'
import {
  Box,
  Button,
  Checkbox,
  CircularProgress,
  Divider,
  FormControl,
  FormHelperText,
  InputLabel,
  ListItemText,
  MenuItem,
  Select,
  Stack,
  TextField,
} from '@mui/material'
import type { SelectChangeEvent } from '@mui/material/Select'
import type { OptionValue } from '../../../../shared/types/managedDashboard.types'
import { MANAGED_INVALID_SELECTION_MESSAGE } from './ManagedDashboardFilters'

/**
 * Longest rendered closed-field summary before it ellipsizes. The full labels
 * stay reachable as the control's accessible text and its title.
 */
const MANAGED_MULTISELECT_SUMMARY_MAX_LENGTH = 90

/**
 * The accepted labels a control retains for its selected values.
 *
 * The closed summary must not fall back to a raw id, and a server search or page
 * turn can drop a selected option from the current page. This keeps the last
 * accepted label an accepted answer supplied for each still-selected value.
 *
 * A label that repeats its value (a row value's own text) is still a proven label
 * and is kept, so it survives a page replacement instead of degrading to an
 * unresolved placeholder; only a value that no accepted answer ever named is
 * absent. The accepted label or row proof for the current authority always wins
 * over the retained one, so a later authority cannot be shadowed by an earlier
 * label. Entries for values no longer selected are pruned, and the object is
 * replaced only when it changes.
 */
function retainedSelectionLabels(
  previous: Readonly<Record<string, string>>,
  selectedLabels: Readonly<Record<string, string>>,
  proof: (value: string) => string | undefined,
  values: readonly string[],
): Record<string, string> {
  const next: Record<string, string> = {}
  for (const value of values) {
    const known = selectedLabels[value] ?? proof(value) ?? previous[value]
    if (known !== undefined) {
      next[value] = known
    }
  }
  const unchanged = Object.keys(next).length === Object.keys(previous).length &&
    Object.entries(next).every(([value, label]) => previous[value] === label)
  return unchanged ? previous : next
}

/**
 * The label a selected value can be shown by, in resolution order:
 *
 * 1. the current page's option label,
 * 2. the accepted label retained for a still-selected value — a page-supplied
 *    label, or a row value's own text proven by `validity.valid`, kept across a
 *    page replacement under the current authority (see
 *    {@link retainedSelectionLabels}),
 * 3. the value itself, when a row option control's accepted values are eligible
 *    by source contract and no accepted page ever labeled it (its own text is then
 *    a real label, exactly as the export resolves it).
 *
 * A real label always outranks the value's own text, so a distinct friendly label
 * is never replaced by the raw value. `undefined` states that no accepted answer
 * ever named the value — an opaque parameter id is never promoted here.
 */
function knownSelectionLabel(
  value: string,
  labelByValue: ReadonlyMap<string, string>,
  rowOptionValue: boolean,
  retained: Readonly<Record<string, string>>,
): string | undefined {
  return labelByValue.get(value) ??
    retained[value] ??
    (rowOptionValue ? value : undefined)
}

/**
 * The display label of one selected value: {@link knownSelectionLabel}, or the
 * honest placeholder (never a raw opaque id) when no accepted answer named it.
 */
function resolvedSelectionLabel(
  value: string,
  labelByValue: ReadonlyMap<string, string>,
  rowOptionValue: boolean,
  retained: Readonly<Record<string, string>>,
): string {
  return knownSelectionLabel(value, labelByValue, rowOptionValue, retained) ?? UNRESOLVED_SELECTION_LABEL
}

/**
 * The rows the open panel renders.
 *
 * The backend excludes a control's own selected values from its page
 * (`exclude_own_selection_from_options`), so a just-checked value would vanish
 * from the open panel and could only be removed through clear-all. Re-merging the
 * draft selection into the rendered list keeps every selected value visible,
 * checked and individually deselectable, using the label retained for it. The
 * value, the request field and the option page contract are unchanged: this is a
 * display-only union of the page and the draft selection.
 *
 * The union must not reorder the list the reader is working in: a value the page
 * omits re-enters at the relative position it had in `previousOrder` (the order
 * the panel last rendered), so checking a middle row never moves it to the end.
 * A value the previous order never named is appended, exactly as before.
 */
function selectionPanelOptions(
  options: readonly OptionValue[],
  values: readonly string[],
  labelByValue: ReadonlyMap<string, string>,
  rowOptionValue: (value: string) => boolean,
  retained: Readonly<Record<string, string>>,
  previousOrder: readonly string[],
): OptionValue[] {
  const rendered = [...options]
  const present = new Set(options.map((option) => option.value))
  const previousIndex = new Map(previousOrder.map((value, index) => [value, index] as const))
  for (const value of values) {
    if (present.has(value)) continue
    present.add(value)
    const option = { value, label: resolvedSelectionLabel(value, labelByValue, rowOptionValue(value), retained) }
    const index = previousIndex.get(value)
    if (index === undefined) {
      rendered.push(option)
      continue
    }
    // After the last rendered value that preceded it, else before the first one
    // that followed it, else at the end.
    let after = -1
    for (let position = 0; position < rendered.length; position += 1) {
      const candidate = previousIndex.get(rendered[position].value)
      if (candidate !== undefined && candidate < index) after = position
    }
    if (after >= 0) {
      rendered.splice(after + 1, 0, option)
      continue
    }
    const before = rendered.findIndex((candidate) => {
      const candidateIndex = previousIndex.get(candidate.value)
      return candidateIndex !== undefined && candidateIndex > index
    })
    if (before >= 0) rendered.splice(before, 0, option)
    else rendered.push(option)
  }
  return rendered
}

/** The empty-selection hint when the resource declares no localized label. */
const DEFAULT_EMPTY_HINT = 'All'

/** The visible text for a selection whose friendly label cannot be resolved. */
const UNRESOLVED_SELECTION_LABEL = 'Unresolved selection'

/** Keys the search field must let through so MUI's option navigation keeps working. */
const NAVIGATION_KEYS = new Set([
  'ArrowUp', 'ArrowDown', 'ArrowLeft', 'ArrowRight',
  'Home', 'End', 'PageUp', 'PageDown', 'Enter', 'Tab',
])

/**
 * The visible content of one checkbox row.
 *
 * Memoised so toggling one value re-renders that row's chrome alone: the open
 * panel can hold a hundred candidates, and a draft edit re-renders the control
 * that owns them (task 369 criterion 2).
 */
const ManagedMultiSelectRowContent = memo(function ManagedMultiSelectRowContent({
  label, checked,
}: { label: string; checked: boolean }) {
  return (
    <>
      <Checkbox checked={checked} />
      <ListItemText primary={label} />
    </>
  )
})

/**
 * One row of the open panel.
 *
 * MUI's `Select` clones each child with a fresh click handler per render, so a
 * plain `MenuItem` re-renders every time the control does — sixty MUI rows is
 * the difference between a draft edit that paints immediately and one that does
 * not (task 369 criterion 2). The row therefore owns its activation: the handler
 * toggles the CURRENT selection through a stable callback (never a value captured
 * at clone time), and the comparator ignores only the clones' per-render
 * handlers, which are equivalent for every render of the same row.
 */
const ManagedMultiSelectRow = memo(function ManagedMultiSelectRow({
  value, label, checked, onToggle, ...menuItemProps
}: {
  value: string
  label: string
  checked: boolean
  onToggle: (value: string) => void
} & Record<string, unknown>) {
  // MUI's Select clone rewrites `value` to `undefined` and carries the option id
  // as `data-value`; the row reads the id from there, falling back to the prop.
  const dataValue = menuItemProps['data-value']
  const rowValue = typeof dataValue === 'string' ? dataValue : value
  return (
    <MenuItem
      {...menuItemProps}
      role="option"
      aria-selected={checked}
      selected={checked}
      onClick={() => onToggle(rowValue)}
    >
      <ManagedMultiSelectRowContent label={label} checked={checked} />
    </MenuItem>
  )
}, (previous, next) => previous.label === next.label && previous.checked === next.checked &&
  previous.onToggle === next.onToggle && previous.role === next.role &&
  previous['data-value'] === next['data-value'] && previous.value === next.value)

/** The search field inside the open panel, memoised on its own text. */
const ManagedMultiSelectSearch = memo(function ManagedMultiSelectSearch({
  label, value, onChange, onKeyDown,
}: {
  label: string
  value: string
  onChange: (text: string) => void
  onKeyDown: (event: KeyboardEvent<HTMLInputElement>) => void
}) {
  return (
    <Stack sx={{ px: 2, py: 1 }}>
      <TextField
        size="small"
        fullWidth
        label={`${label} search`}
        value={value}
        onChange={(event) => onChange(event.target.value)}
        slotProps={{ htmlInput: { onKeyDown } }}
      />
    </Stack>
  )
})

export interface ManagedV2MultiSelectProps {
  controlId: string
  label: string
  emptyHint?: string | null
  values: string[]
  options: OptionValue[]
  invalidValues: string[]
  onChange: (value: string[]) => void
  /** Accepted proof for this control's selected values under the current authority. */
  selectedLabels?: Readonly<Record<string, string>>
  /**
   * Whether this control is a row option control whose values the API names by
   * themselves, so an eligible selected value is its own label. The caller passes
   * the export's own predicate, so screen and export cannot diverge.
   */
  rowOptionControl?: boolean
  /**
   * The accepted relation's eligible values (`validity.valid`). Row option
   * promotion needs this evidence; a parameter control never promotes.
   */
  acceptedValidValues?: readonly string[]
  /** Server-backed option search; rendered inside the open surface only. */
  search?: { value: string; onChange: (text: string) => void }
  hasMore?: boolean
  busy?: boolean
  actionsDisabled?: boolean
  actionError?: string | null
  onLoadMore?: (controlId: string) => void
  onRetry?: (controlId: string) => void
  onClear: () => void
}

/**
 * The compact closed label: friendly labels for the selected values, bounded at
 * `limit`.
 *
 * Each label is resolved by {@link resolvedSelectionLabel}, so a value that left
 * the current page keeps its accepted label and only a value no accepted answer
 * ever named shows the honest placeholder — never the raw typed id, which stays
 * internal. A row option control whose selected values the accepted relation
 * evidences reads each as its own text, exactly as the export does.
 */
function managedMultiselectSummary(
  options: readonly OptionValue[],
  values: readonly string[],
  emptyHint: string,
  retained: Readonly<Record<string, string>> = {},
  rowOptionValues: (value: string) => boolean = () => false,
  limit: number = MANAGED_MULTISELECT_SUMMARY_MAX_LENGTH,
): string {
  if (values.length === 0) {
    return emptyHint
  }
  const labelByValue = new Map(options.map((option) => [option.value, option.label] as const))
  const labels = values.map((value) =>
    resolvedSelectionLabel(value, labelByValue, rowOptionValues(value), retained))
  const joined = labels.join(', ')
  if (joined.length <= limit) {
    return joined
  }
  const bounded = labels
    .reduce<string[]>((kept, label) => {
      const candidate = [...kept, label].join(', ')
      return kept.length === 0 || candidate.length <= limit - 1
        ? [...kept, label]
        : kept
    }, [])
    .join(', ')
  return `${bounded}…`
}

/**
 * One compact V2 category/entity slot: a checkbox list that stays open while the
 * reader checks values.
 *
 * The closed field is a single small outlined control with a floated label and
 * one value line (the empty hint or the bounded selected-label summary). Search,
 * paging, retry and clear live inside the open selection surface, so the closed
 * state holds no separate search field and no action row. Selecting a value never
 * closes the surface or clears the search text.
 *
 * The backend omits a control's own selected values from its page, so the open
 * surface renders {@link selectionPanelOptions}: the page unioned with the draft
 * selection's retained labels, each re-merged value at the row position it had
 * before. A selected value therefore stays listed, checked and individually
 * deselectable instead of disappearing from its own panel or jumping to the end.
 *
 * The ancillary rows carry `role="presentation"` so the menu's close-on-focus-out
 * validation never treats them as selectable options.
 */
export const ManagedV2MultiSelect = memo(function ManagedV2MultiSelect({
  controlId,
  label,
  emptyHint,
  values,
  options,
  invalidValues,
  onChange,
  selectedLabels = {},
  rowOptionControl = false,
  acceptedValidValues = [],
  search,
  hasMore,
  busy,
  actionsDisabled,
  actionError,
  onLoadMore,
  onRetry,
  onClear,
}: ManagedV2MultiSelectProps) {
  const idPrefix = useId()
  // MUI reports a close request from the menu root and from the backdrop; the
  // open state is owned here so the surface never depends on portal focus alone.
  const [open, setOpen] = useState(false)
  const selectId = `managed-multiselect-${controlId}`
  const listboxId = `managed-multiselect-listbox-${controlId}`
  const emptyLabel = emptyHint ?? DEFAULT_EMPTY_HINT
  const invalid = invalidValues.length > 0
  // The value's own text is a real label only for a row option control the
  // accepted relation evidences; an opaque parameter id is never promoted.
  const provenRowValue = (value: string) => rowOptionControl && acceptedValidValues.includes(value)
  // The page proof a selected value carries under the current authority: a real
  // label, or a row value's own proven text. Seeding from it keeps no state from
  // a previous render and makes retention independent of render timing.
  const acceptedProof = (value: string) => selectedLabels[value] ?? (provenRowValue(value) ? value : undefined)
  const [retained, setRetained] = useState<Record<string, string>>(
    () => retainedSelectionLabels({}, selectedLabels, acceptedProof, values),
  )
  useEffect(() => {
    setRetained((previous) => retainedSelectionLabels(previous, selectedLabels, acceptedProof, values))
  }, [selectedLabels, values]) // eslint-disable-line react-hooks/exhaustive-deps -- accepted proof derives from these
  const summary = managedMultiselectSummary(
    options, values, emptyLabel, retained, provenRowValue,
  )
  // The full selected labels stay reachable even when the closed summary ellipsizes.
  const fullText = managedMultiselectSummary(
    options, values, emptyLabel, retained, provenRowValue, Number.MAX_SAFE_INTEGER,
  )
  // The page omits the control's own selected values, so the open panel re-merges
  // them: a selected value stays listed, checked and individually deselectable.
  // The previous render's row order places a re-merged value back where it was;
  // a genuinely new search starts a fresh order instead of inheriting positions
  // from the previous term's results.
  const searchValue = search?.value ?? ''
  const [renderedOrder, setRenderedOrder] = useState<{ search: string; order: readonly string[] }>(
    () => ({ search: searchValue, order: [] }),
  )
  const renderedOptions = selectionPanelOptions(
    options,
    values,
    new Map(options.map((option) => [option.value, option.label] as const)),
    provenRowValue,
    retained,
    renderedOrder.search === searchValue ? renderedOrder.order : [],
  )
  useEffect(() => {
    const order = renderedOptions.map((option) => option.value)
    setRenderedOrder((previous) => previous.search === searchValue &&
      previous.order.length === order.length && previous.order.every((value, index) => value === order[index])
      ? previous : { search: searchValue, order })
  }, [searchValue, renderedOptions])
  const triggerRef = useRef<HTMLDivElement>(null)
  const listRef = useRef<HTMLUListElement>(null)
  const focusedOptionRef = useRef<Element | null>(null)
  // A row's activation toggles the CURRENT selection: the handler is stable and
  // reads the latest values, so a bailed-out row can never act on a stale
  // selection (MUI's own per-row click handler would capture one).
  const valuesRef = useRef(values)
  valuesRef.current = values
  const toggleValue = useCallback((value: string) => {
    const current = valuesRef.current
    onChange(current.includes(value)
      ? current.filter((item) => item !== value)
      : [...current, value])
  }, [onChange])

  useLayoutEffect(() => {
    // A context refresh may remove the focused candidate. Keep keyboard events
    // inside the open menu so navigation does not strand on the document body.
    const focused = focusedOptionRef.current
    if (open && focused !== null && !focused.isConnected && listRef.current) listRef.current.focus()
  }, [options, open])

  const onSearchKeyDown = useCallback((event: KeyboardEvent<HTMLInputElement>) => {
    // Escape closes the surface and returns focus to the closed field.
    if (event.key === 'Escape') {
      event.stopPropagation()
      setOpen(false)
      triggerRef.current?.focus()
      return
    }
    // A navigation key reaches the menu so MUI moves focus between options; an
    // ordinary typing key stays in the field and is never treated as a typeahead
    // on the menu. Both are handled here, so the menu never sees a stray key.
    if (NAVIGATION_KEYS.has(event.key)) return
    event.stopPropagation()
  }, [])

  return (
    <FormControl fullWidth size="small" error={invalid}>
      <InputLabel id={selectId} shrink>{label}</InputLabel>
      <Select<string[]>
        multiple
        displayEmpty
        labelId={selectId}
        id={selectId}
        label={label}
        value={values}
        inputRef={triggerRef}
        onChange={(event: SelectChangeEvent<string[]>) => {
          const raw = event.target.value
          onChange(typeof raw === 'string' ? raw.split(',') : [...raw])
        }}
        renderValue={() => (values.length === 0
          ? <Box component="span" sx={{ fontStyle: 'italic' }}>{emptyLabel}</Box>
          : <Box
            component="span"
            title={fullText}
            sx={{ display: 'block', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}
          >
            {summary}
          </Box>)}
        open={open}
        onOpen={() => setOpen(true)}
        onClose={() => setOpen(false)}
        MenuProps={{ id: listboxId, slotProps: { list: {
          ref: listRef,
          onFocusCapture: (event: FocusEvent<HTMLUListElement>) => { focusedOptionRef.current = event.target },
          onBlurCapture: (event: FocusEvent<HTMLUListElement>) => {
            if (event.relatedTarget && !event.currentTarget.contains(event.relatedTarget)) {
              focusedOptionRef.current = null
            }
          },
        } } }}
      >
        {search && (
          <li key={`${idPrefix}-search`} role="presentation">
            <ManagedMultiSelectSearch
              label={label}
              value={search.value}
              onChange={search.onChange}
              onKeyDown={onSearchKeyDown}
            />
          </li>
        )}
        {renderedOptions.map((option) => (
          <ManagedMultiSelectRow
            key={option.value}
            value={option.value}
            label={option.label}
            checked={values.includes(option.value)}
            onToggle={toggleValue}
          />
        ))}
        {(hasMore || actionError) && (
          <li key={`${idPrefix}-paging`} role="presentation">
            <Stack spacing={1} sx={{ px: 2, py: 1 }}>
              {actionError && <FormHelperText error role="alert">{actionError}</FormHelperText>}
              <Stack direction="row" spacing={1}>
                {hasMore && (
                  <Button size="small" disabled={actionsDisabled} onClick={() => onLoadMore?.(controlId)}>
                    Load more
                  </Button>
                )}
                {actionError && (
                  <Button size="small" disabled={actionsDisabled} onClick={() => onRetry?.(controlId)}>
                    Retry
                  </Button>
                )}
              </Stack>
            </Stack>
          </li>
        )}
        <Divider role="presentation" />
        <li key={`${idPrefix}-clear`} role="presentation">
          <Stack direction="row" spacing={1} sx={{ px: 2, py: 1, alignItems: 'center' }}>
            <Button size="small" onClick={onClear}>{emptyLabel}</Button>
            {busy && (
              <>
                <CircularProgress size={16} />
                <span>Loading options…</span>
              </>
            )}
          </Stack>
        </li>
      </Select>
      {invalid && <FormHelperText>{MANAGED_INVALID_SELECTION_MESSAGE}</FormHelperText>}
    </FormControl>
  )
})
