import { useEffect, useId, useLayoutEffect, useMemo, useRef, useState } from 'react'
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
 * real label an accepted answer supplied for each still-selected value. A label
 * that merely repeats its value (a row value's own text, or an opaque id) is not
 * kept: the control already shows such a value honestly, and retaining it would
 * let a weaker fallback overwrite a friendlier label. Entries for values no
 * longer selected are pruned, and the object is replaced only when it changes.
 */
function retainedSelectionLabels(
  previous: Readonly<Record<string, string>>,
  selectedLabels: Readonly<Record<string, string>>,
  values: readonly string[],
): Record<string, string> {
  const next: Record<string, string> = {}
  for (const value of values) {
    const supplied = selectedLabels[value]
    const known = supplied !== undefined && supplied !== value ? supplied : previous[value]
    if (known !== undefined) {
      next[value] = known
    }
  }
  const unchanged = Object.keys(next).length === Object.keys(previous).length &&
    Object.entries(next).every(([value, label]) => previous[value] === label)
  return unchanged ? previous : next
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

export interface ManagedV2MultiSelectProps {
  controlId: string
  label: string
  emptyHint?: string | null
  values: string[]
  options: OptionValue[]
  invalidValues: string[]
  onChange: (value: string[]) => void
  /** Friendly labels for selected values that are no longer on the current page. */
  selectedLabels?: Readonly<Record<string, string>>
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
 * A label is resolved from the current page first, then from the caller's
 * accepted selection labels (which cover options that left the page under the
 * current authority). A value with neither is shown as an honest placeholder —
 * never the raw typed id, which stays internal.
 */
function managedMultiselectSummary(
  options: readonly OptionValue[],
  values: readonly string[],
  emptyHint: string,
  selectedLabels: Readonly<Record<string, string>> = {},
  limit: number = MANAGED_MULTISELECT_SUMMARY_MAX_LENGTH,
): string {
  if (values.length === 0) {
    return emptyHint
  }
  const labelByValue = new Map(options.map((option) => [option.value, option.label] as const))
  const labels = values.map((value) =>
    labelByValue.get(value) ?? selectedLabels[value] ?? UNRESOLVED_SELECTION_LABEL)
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
 * One compact V2 category/entity slot.
 *
 * The closed field is a single small outlined control with a floated label and
 * one value line (the empty hint or the bounded selected-label summary). Search,
 * paging, retry and clear live inside the open selection surface, so the closed
 * state holds no separate search field and no action row.
 *
 * The ancillary rows carry `role="presentation"` so the menu's close-on-focus-out
 * validation never treats them as selectable options.
 */
export function ManagedV2MultiSelect({
  controlId,
  label,
  emptyHint,
  values,
  options,
  invalidValues,
  onChange,
  selectedLabels = {},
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
  const [retained, setRetained] = useState<Record<string, string>>({})
  /* eslint-disable react-hooks/set-state-in-effect -- retain accepted selection labels across searches and pages */
  useEffect(() => {
    setRetained((previous) => retainedSelectionLabels(previous, selectedLabels, values))
  }, [selectedLabels, values])
  /* eslint-enable react-hooks/set-state-in-effect */
  // A selected value the current page does not carry resolves to its retained
  // friendly label; a value still unknown stays an honest placeholder.
  const resolvedOptions = useMemo(() => {
    const known = new Set(options.map((option) => option.value))
    const extra = values
      .filter((value) => !known.has(value) && retained[value] !== undefined)
      .map((value) => ({ value, label: retained[value] }))
    return extra.length === 0 ? options : [...options, ...extra]
  }, [options, values, retained])
  const summary = managedMultiselectSummary(resolvedOptions, values, emptyLabel)
  // The full selected labels stay reachable even when the closed summary ellipsizes.
  const fullText = managedMultiselectSummary(resolvedOptions, values, emptyLabel, {}, Number.MAX_SAFE_INTEGER)
  const triggerRef = useRef<HTMLDivElement>(null)
  const listRef = useRef<HTMLUListElement>(null)
  const focusedOptionRef = useRef<Element | null>(null)

  useLayoutEffect(() => {
    // A context refresh may remove the focused candidate. Keep keyboard events
    // inside the open menu so navigation does not strand on the document body.
    const focused = focusedOptionRef.current
    if (open && focused !== null && !focused.isConnected && listRef.current) listRef.current.focus()
  }, [options, open])

  const onSearchKeyDown = (event: KeyboardEvent<HTMLInputElement>) => {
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
  }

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
            <Stack sx={{ px: 2, py: 1 }}>
              <TextField
                size="small"
                fullWidth
                label={`${label} search`}
                value={search.value}
                onChange={(event) => search.onChange(event.target.value)}
                slotProps={{ htmlInput: { onKeyDown: onSearchKeyDown } }}
              />
            </Stack>
          </li>
        )}
        {options.map((option) => (
          <MenuItem key={option.value} value={option.value} selected={values.includes(option.value)}>
            <Checkbox checked={values.includes(option.value)} />
            <ListItemText primary={option.label} />
          </MenuItem>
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
}
