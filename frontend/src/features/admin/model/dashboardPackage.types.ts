/**
 * Narrow, OpenAPI-aligned contracts for dashboard package discovery and
 * new-instance creation.
 *
 * These mirror only the fields this feature reads. The package apply endpoint
 * returns a full binding DTO (`DashboardPackageApplyResult`), but the creation
 * flow needs the identity of the new dashboard and nothing else; additive
 * response fields stay on the wire and are ignored on purpose.
 */

/** One discoverable package descriptor: `DashboardPackageDescriptor`. */
export interface DashboardPackageDescriptor {
  readonly key: string
  readonly title: string
  readonly version: string
}

/** One catalog page: `DashboardPackageCatalogPage`. */
export interface DashboardPackageCatalogPage {
  readonly items: readonly DashboardPackageDescriptor[]
  readonly total_count: number
  readonly offset: number
  readonly limit: number
}

/** The bounded catalog read; omitted bounds are applied by the server. */
export interface DashboardPackageCatalogQuery {
  readonly q?: string
  readonly offset?: number
  readonly limit?: number
}

/** The create-only apply payload; the server refuses it for an existing target. */
export interface DashboardPackageCreateRequest {
  readonly name: string
  readonly description?: string
}

/**
 * The projection of the apply result this flow consumes.
 *
 * `DashboardPackageApplyResult` additionally carries `changed`, `binding`,
 * `data_state` and `preview`; those are deliberately not modelled here so no
 * caller starts depending on a binding shape this feature does not need.
 */
export interface DashboardPackageCreateResult {
  readonly dashboardId: string
}

/**
 * The session authority a mutating package request was dispatched under.
 *
 * Creation is not safely replayable, so the caller fences it with the revision
 * captured before dispatch and treats the outcome as usable only while that
 * revision is still current.
 */
export interface CapturedSessionAuthority {
  readonly revision: number
}
