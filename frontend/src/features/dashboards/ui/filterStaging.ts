import type { FilterState } from '../../../shared/types/api.types'

/**
 * Whether two filter selections name exactly the same keys and values.
 *
 * The shared filter-staging rule reads it (task 376): a filter panel is dirty
 * only when its local draft differs from the applied selection, and the host
 * ignores a commit that changes nothing. It lives beside both consumers rather
 * than in one of them, because a host that imports it from the panel module would
 * break the moment a test replaces that module with a stub.
 *
 * The comparison is key-order independent; set-valued entries compare by their
 * serialized order, which is the order the panel emits for one selection.
 */
export function sameFilterState(left: FilterState, right: FilterState): boolean {
  const leftKeys = Object.keys(left).sort()
  const rightKeys = Object.keys(right).sort()
  if (leftKeys.length !== rightKeys.length) return false
  return leftKeys.every(
    (key, index) =>
      key === rightKeys[index] &&
      JSON.stringify(left[key]) === JSON.stringify(right[key]),
  )
}
