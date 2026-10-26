# Theiss incremental ingestion and data reset

Date: 2026-10-26. Method: read-only static production inspection and design analysis. No production code, database state or real uploads were changed. HIGH confidence for cited current behavior. Proposed changes below are development requirements, not implemented capabilities.

## Final scope and decisions

The initial 35 files are disjoint shards of one export, differing by dates, channels and audiences. Later multi-file uploads contain new periods and preserve historical data. The Owner explicitly chose a simple period-only warning: if incoming dates overlap already loaded dates, show **Load / Cancel**. Load permits ingestion; Cancel changes nothing. There are no additional channel/audience/hash conflict checks, partition-completeness checks or elaborate replacement flow.

The implementation follows existing APPEND UPSERT after merging all selected files into one batch: insert new aggregate keys, replace the metrics for exact matching aggregate keys, and retain existing keys absent from the incoming batch. Confirmation does not mean additive duplicate loading, whole-date replacement, or removal of groups omitted from a correction. The period warning does not validate duplicate-free exports or source completeness.

A separate clear-all-data action retains the dashboard and its definitions/access, allowing a fresh import afterward. Keep normal permissions, input validation, one atomic batch publication, the existing dashboard lock and a reset epoch that prevents stale queued jobs from repopulating cleared data. These technical guarantees do not create extra user-facing conflict checks.

All 11 final panels and four raw-named rating choices remain confirmed. Exactly one shared year controls G05-G10. The brand multiselect is a display partition: selected brands remain separate, all unselected brands form OTHERS; unselected source rows remain eligible. Display-channel is the prefix before the first ` (` in raw `tvCompanyName`.

G11 uses current ISO year YTD through the current ISO week versus the prior ISO year through the same week. Its AWW numerator includes every selected-rating value in the effective period. Its denominator counts weeks whose grouped weekly rating is strictly greater than a user-entered finite nonnegative threshold. Proposed threshold default is 0. Pool OTHERS weekly sums before applying the threshold. Example 5,20,8 with threshold10 yields 33/1=33; zero qualifying weeks is unavailable. Summary boxes are required, focal-brand highlighting is excluded. The Owner confirmed arithmetic means over displayed groups including OTHERS once, with undefined AWW excluded from mean AWW; known zero active-week counts remain in their separate mean. No blocking business questions remain.

## Verified current reset and storage capabilities

| Evidence | Current behavior | Development consequence |
|---|---|---|
| `src/mkobi/api/routes/data.py` | GET aggregated data; no data-only clear endpoint. | Add an authorized data-reset endpoint/service. |
| `src/mkobi/api/routes/dashboards_crud.py:428` | DELETE removes the dashboard entity, with dashboard-admin authorization. | Cannot implement clear-data while retaining the dashboard. |
| `frontend/src/features/dashboards/ui/DashboardView.tsx:244` | Header exposes Upload Data, no clear-data action. | Add a separate clear-data control and appropriate confirmation. |
| `frontend/src/features/admin/ui/DashboardManagement.tsx:109,141` | Existing delete dialog deletes the dashboard entity. | Keep entity deletion distinct from data reset. |
| `src/mkobi/data/storage/manager.py:470,699` | Internal clear deletes aggregate rows only; transaction ownership is external. | Reuse inside a service that also clears options/revision state. |
| `src/mkobi/db/repositories/aggregated_data_repo.py:448` | Deletes dashboard aggregate rows without committing. | Useful persistence primitive, not a complete endpoint. |
| `src/mkobi/db/repositories/dashboard_filter_values_repo.py:201` | Separate filter-value deletion exists. | Clear options in the same reset transaction. |
| `src/mkobi/db/advisory_lock.py:90` | Dashboard lock is transaction-scoped, bounded, and does not commit. | Explicitly share it between publication and reset. |
| `src/mkobi/data/storage/manager.py:595-603` | APPEND replaces `metrics` on exact aggregate-key conflict. | Reuse this meaning after whole-batch merging; do not convert it into arithmetic addition. |

## Hidden raw channel as aggregate identity

Retain common dimensions `date`, `audience`, `source_channel`, `category`, `advertiser`, `brand` in every graph's daily base; profile graphs also retain their own segment dimension. `source_channel` is the validated exact raw `tvCompanyName` value. Retain all four rating sums, placements and required duration sufficient statistics.

This is internal data identity, **not a conflict check**, an extra user filter or a replacement-partition policy. It prevents independent raw channels from sharing an aggregate key before APPEND UPSERT. For example, existing X=10 and Y=20 stay separate internally; a new exact X group of 15 replaces X while Y remains, and the displayed total becomes 35. No channel conflict check is performed.

The channel chart applies the approved display prefix mapping separately. Other charts regroup source-channel away before returning chart-ready rows. Display grouping never changes stored raw identity. Retaining raw channel increases aggregate cardinality; measure it before changing indexes or adding a separate storage subsystem.

UPSERT retains keys absent from the new batch. If an old brand/category/profile group no longer appears in incoming data, its old aggregate remains. This is the explicit limit of the simplified behavior, not a promise that a corrected source slice is fully replaced. An eligible-empty incoming group produces no replacement key. Use clear-all-data followed by complete reimport when the Owner wants a fresh complete rebuild.

## Period-only warning and batch flow

1. Upload all selected members into one dashboard-scoped batch. Validate permissions, file format, schema, limits and required values. Freeze the activated processing definition for this batch.
2. Parse valid dates and merge eligible additive groups across every selected file before any publication. Keep source-channel as an internal grouping dimension; do not publish each file separately.
3. Compare incoming period dates with loaded dates and show the period warning only when they overlap. Use distinct dates derived from existing imported aggregates. If accepted-date tracking is required for valid zero-eligible files, use only minimal date coverage state; do not introduce a date/audience/channel tuple ledger.
4. On warning, Load records the choice for this batch and permits normal UPSERT; Cancel leaves published history and options unchanged. The response communicates period overlap, not a duplicate-detection or completeness verdict. No preview token, source hash comparison or channel/audience collision workflow is required.
5. Serialize final publication under the existing dashboard lock. Normal access/definition consistency and reset-epoch validation still apply. If a concurrent load introduces a newly overlapping period before an unconfirmed batch publishes, apply the same period-only Load/Cancel rule; do not silently bypass it or add further conflict categories.
6. In one transaction, upsert the merged batch aggregates, rebuild filter options from the complete resulting history, advance revision and record successful completion. On error, roll back all batch writes; earlier published history/options survive.
7. Report truthful per-file and batch status. Cleanup staged files/intermediates on completion, failure, cancellation and expiry. Preserve existing bounded queue/recovery conventions.

Do not delete whole dates, source partitions or absent aggregate keys as part of ordinary ingestion. No persistent raw-event archive, partition inventory or multiple replacement policies are required for this scope. Date presence does not prove source coverage for every channel/audience, and no such guarantee is claimed.

## Data-only reset contract

Provide a new dashboard-scoped data clear service/API and separate UI action. Keep UUID, resource binding, graphs, filter/layout definitions and ACLs. Authorization and the confirmation UI must consistently describe clearing data rather than deleting the dashboard. The exact role gate should follow the final specification; do not infer permission from a visible button alone.

Under one transaction and the same dashboard lock, delete aggregates and derived filter-option values, clear any minimal date coverage state, advance dataset revision and reset epoch, and leave the dashboard configured but empty. Preserve bounded operation logs. Repeated reset of an empty dashboard may succeed idempotently.

A batch accepted before the reset cannot publish afterward against the old epoch. This stale-job fence prevents data resurrection without adding channel/hash conflict rules or requiring a token system. A publication already holding the lock either completes before reset and is subsequently cleared, or observes the new epoch before it can publish. Honor bounded lock waits and expose an actionable busy/retry result.

Invalidate chart/options/coverage caches and now-invalid saved filter selections after reset. Cleanup queued/staged inputs safely; filesystem deletion alone does not provide the stale-job fence. A new batch created after reset can rebuild the dashboard normally.

## Focused acceptance checks

1. Merge two selected shards with the same aggregate group before UPSERT: incoming 100+150 becomes250 within one batch.
2. A later new-date batch preserves prior history. All files must finish before batch completion is reported.
3. Existing matching key100 is replaced by incoming merged150, not added to become250. New keys insert; absent old keys remain.
4. Existing channel X=10,Y=20; matching raw X becomes15; displayed total is35. No channel/audience conflict question is added.
5. Period overlap shows only Load/Cancel. Cancel changes nothing; Load permits the defined UPSERT. Warning makes no duplicate-free guarantee.
6. Failure on a later member or publication preserves prior history and options atomically.
7. Clear-data retains dashboard/definitions/ACLs, removes data/options/date state, invalidates old jobs and permits a new full import.
8. Concurrent clear/publication has a deterministic lock/epoch order; no stale batch repopulates the reset dashboard.
9. Existing APPEND behavior for unrelated dashboards remains unchanged. Theiss applies it once per merged batch.
10. Queries regroup hidden raw channel before output bounds; OTHERS folds only for display. One shared year applies to G05-G10. G11 follows confirmed ISO-YTD, full numerator and strict threshold denominator; summary boxes exist and focal highlight does not.

## Remaining scope and review notes

G11 summary formulas, period-only loading and simplified UPSERT semantics are resolved. See the final specification for the complete confirmed summary example and undefined-AWW handling. Do not reintroduce slice-replacement, tuple ledgers, file-hash conflict rules, preview tokens, or source-completeness requirements.

Managed resource metadata still needs explicit schemas, API/service write guards and transaction-participating provisioning operations. These findings concern correctness of the developer-managed package lifecycle, not additional upload conflict checks. No tests were run for this documentation-only research.
