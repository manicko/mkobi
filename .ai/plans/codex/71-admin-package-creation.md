# Packaged dashboard creation in the admin form

Owner: Codex. Reviewed `aa0d4e5a` on 2026-11-27. Milestone: `A01`.

## Outcome and findings

Users must create a configured dashboard from **Admin → Dashboard Management → Create Dashboard**, without Swagger or a separate setup screen. Preserve generic dashboard creation. A large catalog must remain searchable without downloading or rendering every package.

Research completed by `/root/research_package_creation`; Codex confirmed the existing create/apply boundaries. No application code changed in this planning pass.

- `DashboardManagement.tsx` and `adminApi.createDashboard` currently post only name, description and optional generic layout to `/dashboards/`.
- `dashboard_packages/registry.py` permits only `theiss` and loads the complete definition. Listing must use lightweight manifests from the same trusted registration source, not that full loader for every result.
- `DashboardPackageService.apply` already creates the dashboard, configuration, charts, filters, processing configuration, layout and owner access atomically. Its request accepts name but not description.
- `idx_dashboards_name` is globally unique. Package apply needs a precise duplicate-name conflict response after rollback. Generic creation already returns a conflict.
- Generic names are ASCII-validated; package names currently support Unicode with length limits. Package mode must not inherit the generic-only restriction.

## Architectural decisions

1. **One registry.** Use explicit reviewed key-to-resource-anchor registrations for both listing and full loading. Retain the separate trusted processor/version registry. Never derive executable/import/filesystem paths from request keys; no directory scanning or runtime plugin uploads.
2. **Manifest catalog.** Add admin-authorized `GET /api/v1/dashboards/packages`. Query: `q` optional, at most 200 characters; `offset >= 0`, default 0; `1 <= limit <= 100`, default 20. Search trimmed/casefolded text as a substring of title or key; empty query matches all. Sort by `(title.casefold(), key)` before slicing. Response: `{items: [{key, title, version}], total_count, offset, limit}`. `total_count` describes the matching relation before paging. Offset beyond the end returns an empty page. Use a process-lifetime immutable cached metadata snapshot of registered manifests; full definitions remain lazy and are validated when loaded. No charts, filters, processing files or retained data are loaded for catalog browsing. Invalid trusted manifests fail visibly; do not silently omit registrations.
3. **Instance metadata.** Extend existing apply with optional creation-only `description`, maximum 200 characters, persisted in its existing transaction. Preserve `{}` and current name behavior. Explicit description on a request with `dashboard_id` is refused with named validation, including explicit null; synchronization is not a metadata-edit API. Do not change existing name synchronization behavior. Translate only a verified `idx_dashboards_name` unique violation into existing `DUPLICATE_RESOURCE` / HTTP 409 / RFC 9457 after rollback; other failures retain their actual classification. No extra create/update request and no migration.
4. **Same form, two modes.** Put **Blank dashboard / From package** above the existing fields; default to Blank dashboard. Package mode requires a registered selection, keeps editable name/description, hides the generic Layout field and states that the package supplies its charts, filters and layout. Suggest the selected title only while the instance name is pristine; never replace user input. Retain common field values across mode changes, but project only fields relevant to the active mode. Package names follow existing apply length rules; generic validation is unchanged. A manifest title that cannot fit the instance-name rules needs user editing, not silent truncation.
5. **Bounded selection.** Use the existing MUI Autocomplete, 300 ms debounced server search and page replacement: 20 rows per page with accessible Previous/Next controls outside listbox options. Disable client filtering and free-text creation. Show title and key/version; identify by key. Keep the selected descriptor independently from the current result page. Cancel superseded reads and key cache entries by authenticated session revision, query, offset and limit; reset offset on a new search. Never show previous-query rows as current. Render loading, empty and read-error/retry states explicitly. No fetch-all, unbounded infinite list or virtualization dependency.
6. **One shared command.** Export typed catalog and package-create functions and pure mode-specific validation/request projection outside React. Package creation sends one apply POST with name and optional description, no `dashboard_id`, no layout/config and no data-invalidation acknowledgment. Do not preview automatically: initial creation has no existing data to invalidate. Use the shared Axios/error/session machinery, disable auth-refresh replay and mutation retries, and fence double clicks synchronously. Disable form edits/dismissal while submission is in flight. A transport failure after dispatch may be ambiguous: freeze inline resubmission and tell the user to check the refreshed dashboard list before beginning a new explicit attempt. No new durable idempotency framework is warranted here.
7. **Usable completion.** After confirmed package creation, refresh admin and regular dashboard list caches and open the exact returned `/dashboard/{dashboard_id}` using the router. Do not require a second metadata/detail fetch before navigation. Generic creation keeps its current completion behavior. Stale-session results must not navigate or change current-session caches. Creation does not import files or change runtime capacity settings.

## Trade-off and change check

A deployment-local trusted registry is enough for current packages. Adding another provider or thousands of reviewed packages changes registrations/resources, not the form. Catalog reads load cached manifest metadata and return at most the requested page; apply alone loads the selected complete definition. Process restart refreshes the immutable catalog. Offset pages are sufficient for that immutable relation. A future remote/mutable marketplace would justify a different catalog backend or cursor semantics; it does not justify one now.

Package descriptions, categories, favorites, version selection, remote installation, custom package upload and edits to existing managed dashboards are outside this feature. The existing layout choice remains a generic-dashboard option.

Library references verified by the researcher: [MUI asynchronous Autocomplete](https://mui.com/material-ui/react-autocomplete/), [TanStack query cancellation](https://tanstack.com/query/latest/docs/framework/react/guides/query-cancellation), [TanStack pagination](https://tanstack.com/query/latest/docs/framework/react/guides/paginated-queries).

## Implementation and acceptance

| Task | Scope | Dependencies | Owner | Status |
| --- | --- | --- | --- | --- |
| [170](../../tasks/done/170-discover-dashboard-packages_DONE.yaml) | Trusted registry and bounded manifest catalog | None | DeepSeek | Accepted |
| [171](../../tasks/done/171-complete-package-creation-metadata_DONE.yaml) | Description and atomic name-conflict handling | None | DeepSeek | Accepted |
| [172](../../tasks/done/172-add-package-creation-clients-and-form-model_DONE.yaml) | Callable clients and pure creation rules | 170, 171 | DeepSeek | Accepted |
| [173](../../tasks/done/173-add-paged-dashboard-package-picker_DONE.yaml) | Searchable bounded package picker | 172 | DeepSeek | Accepted |
| [174](../../tasks/done/174-integrate-package-dashboard-creation_DONE.yaml) | Existing form integration and user/API docs | 171, 172, 173 accepted | DeepSeek | Accepted at 4cfcd3cc |
| `G-ADMIN-CREATE` | Independent API and live form acceptance | 170–174 accepted | Codex | Accepted at 4cfcd3cc |

All tasks 170–174 and the composite gate are accepted. The earlier 174 regression and its correction remain in the dated review history below; no active admin-creation implementation remains.

Codex must execute `G-ADMIN-CREATE` immediately after delivery: inspect the production diff; verify a second fixture package and a large synthetic catalog through callable/API tests; verify atomic creation, conflict and rollback; then consume a disposable live admin target. In the browser, verify keyboard selection, stale-search handling, page replacement, selection retention, 390 px and desktop layouts, both creation modes, one apply request, navigation to the returned managed dashboard and Upload data availability. Confirm the package's charts/filter/layout binding and zero publication without uploading the 35-file inventory. This gate requires no capacity rerun, full-data import or production deployment. Preserve unrelated user containers and data; clean only the owned disposable target.

Run focused backend/client/picker/form checks per task, existing package resource/lifecycle regressions for backend changes, and frontend lint/typecheck/build/full suite once after final integration. Record exact commands/revisions and limitations. Keep DONE YAML status and validation state truthful: `status: done` means delivered; `validate_gate: pending` remains until Codex accepts it. Do not leave a delivered task labeled pending merely because it moved folders.

A01 is 1/1 accepted (100%). The independent import performance and repeated-admission work remains in the roadmap.

## Codex review completed 2026-11-28

At `0c8aabdd` plus the explicitly bounded 175 worktree repair, independent frontend checks passed **92 files / 1771 tests**, lint and TypeScript/Vite build; backend catalog/provisioning/lifecycle/resource selection passed **84 tests**. The owned `mkobi-082-admin-176` target served a current bundle and current backend source on loopback 18860 with separate DB/broker/staging.

The general 082 seeder refused its obsolete one-CSV V1/V2 retained-contract assumption. This did not block admin acceptance: the already healthy owned target was consumed as a fresh unseeded admin setup. Live UI checks signed in, opened both modes, selected Theiss by keyboard with title/key/version visible, edited name/description, observed disabled in-flight fields, created the package and reached the exact returned managed dashboard `c7bb7c0b-6d73-4b83-8c62-cef051be9957`. Upload data was enabled without audience/data and opened the real empty dialog.

**174 reopened:** blank creation also navigated to `/dashboard/e2fd7ab3-110d-4707-b77b-953f5e58b3c7`. The agreed contract preserves Admin completion for blank mode. The shared `onCreated(id)` routes both modes into an unconditional navigate. Correct that boundary and add a mode-specific regression; no requirement decision is missing. Narrow-width, multi-page/stale-search and composite recovery acceptance remain to finish after the correction; green component cases are not presented as those live results.

The stopped owned project was retired with its exact compose file/project using `down -v --remove-orphans`. Subsequent project-label container, volume and network listings are empty. No user dev/test/unmanaged persistent data resources or real uploads were changed. Reviewed outcomes and dependency history remain here; accepted 170–173 are removed from the active roadmap graph.

## Batch 62 acceptance at 4cfcd3cc

174's mode-aware correction is independently accepted on 2026-11-28. Full current frontend checks passed **92 files / 1789 tests**, lint and TypeScript/Vite build. In a fresh owned target, real Blank creation closed/refreshed the form and stayed at `/admin`; real Package creation used keyboard selection, retained an edited name/selected descriptor through a no-match catalog search, froze fields in flight, issued exactly one apply and navigated to its returned UUID. The 390x844 form measured x=0..390 with no horizontal overflow; desktop continuation was checked at 1920x1080. Upload data opened without an audience or preloaded data.

Catalog bounds, multiple fixture definitions, paging/large-result behavior, stale-search and failure/session races remain supported by the maintained independent API/client/picker/form tests. Live catalog contained one registered package; enabled/disabled page controls were inspected, not represented as a live multi-page catalog. No multi-million-row data import is required for A01. The unrelated sequential-admission defect found during B06 testing is now task 181; it does not invalidate package creation.

The owned target/browser were closed and scoped Compose containers/volumes/network removed. No user stack was changed. Composite A01 is accepted; its completed nodes are removed from the active roadmap graph.
