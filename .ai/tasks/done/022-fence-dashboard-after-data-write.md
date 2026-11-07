---
id: "022"
title: "Fence dashboard after data write"
type: implementation
executor: DeepSeek V4.1 Flash
status: blocked
priority: high
depends_on: ["019"]
blocked_by: ["019"]
source_reference: ../plans/23-theiss-dashboard-implementation-execution.md
source_section: "B06-C"
---

# 022 · Fence dashboard after data write

## Outcome

Make publication and reset refresh one awaited, authority-owned dashboard transition.

## Targets

Extend `dashboardApi.ts`, `managedDashboardApi.ts`, `managedDashboardViewState.ts` and `ManagedV2DashboardView`. Add targeted real QueryClient race tests.

## Change

Expose `refreshAfterBatch`, `acceptClearResult` and `reconcileCurrentData` through the existing header seam. Synchronously suspend scoped queries/options, abort page work, and cancel/await the exact detail recovery reservation plus managed dashboard keys. Remove only that dashboard's stale scoped results. For verified clear patch only `config.package_data_state` to the returned EMPTY, then force one owned 10-second single-send metadata GET with staleTime 0/retry false. Admitted newer publication may win. Release only current-authority metadata. On failure retain accepted clear and offer read-only retry. Coalesce one locally observed terminal generation; restored history never claims a current publication.

## Acceptance checks

Test fresh cache still forcing GET, late chart/option/detail after reset, concurrent newer publication, same actor new revision, one refresh for zero eligible, history, and failed read after accepted clear.

Record exact changed paths, commands, and outcomes for Codex review. Follow the [queue contracts and gate register](../plans/26-theiss-dashboard-design-v2-execution.md#numbered-implementation-queue).

