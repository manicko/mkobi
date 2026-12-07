/**
 * Shared, typed user-facing error vocabulary.
 *
 * Feature modules express the context of a failed request; this module is the
 * single place those contexts are named. That keeps a code, a surface, and a
 * sentence in one vocabulary instead of every feature inventing its own string.
 */

import { ErrorCode } from '../types/enums'
import type { PartialErrorMessages } from './errorMessages'

/** The single English sentence for an expired session. Never duplicated. */
export const SESSION_EXPIRED_MESSAGE = 'Session expired. Please login again.'

/** The persistent, inline message shown by the main dashboard view. */
export const DASHBOARD_LOAD_FAILED_MESSAGE = 'Failed to load dashboard. Please try again.'

/** The persistent, inline message shown when aggregated chart data fails. */
export const CHART_DATA_LOAD_FAILED_MESSAGE = 'Failed to load chart data.'

/**
 * The closed set of feature scopes that own error wording.
 *
 * A scope names the feature whose map an interceptor lookup consults. It is an
 * explicit value the owning API module attaches to its requests; it is never
 * inferred from a request URL or from the order modules happen to load in.
 * `undefined` means unscoped: the shared vocabulary answers instead.
 */
export type ErrorScope = 'auth' | 'dashboards' | 'users' | 'admin' | 'upload'

type ErrorMessageRegistry = Partial<Record<ErrorCode, string>>

const featureErrorMessages = new Map<ErrorScope, PartialErrorMessages>()

/**
 * Registers a feature's error-code map under its scope.
 *
 * Feature API modules call this at their module boundary, so the map is present
 * exactly when that feature is loaded. Idempotent: re-registering the same scope
 * replaces the previous map for that scope only.
 */
export function registerFeatureErrorMessages(scope: ErrorScope, messages: PartialErrorMessages): void {
  featureErrorMessages.set(scope, messages)
}

/**
 * Resolves an error code to the message the given scope owns.
 *
 * Only the map registered under `scope` is consulted, so two features that
 * declare the same code cannot overwrite each other and resolution is
 * independent of load order. Returns `undefined` for an unscoped request or a
 * code the scope does not claim, letting the caller fall back to the shared
 * vocabulary.
 */
export function getFeatureErrorMessage(code: ErrorCode, scope?: ErrorScope): string | undefined {
  if (scope === undefined) {
    return undefined
  }
  return featureErrorMessages.get(scope)?.[code]
}

/**
 * The registry type is exported for tests that want to assert the resolution
 * shape without reaching into module state.
 */
export type { ErrorMessageRegistry }
