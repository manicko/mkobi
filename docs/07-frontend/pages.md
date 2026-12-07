---
id: ui-pages
domain: frontend
tags:
  - ui-pages
  - login
  - registration
  - dashboards
  - upload
  - admin-panel
  - profile
related:
  - frontend-architecture
  - auth-flow
  - upload-ui
  - frontend-security
  - auth-api
---

# UI Pages

## Overview

The application consists of **7 UI pages** (plus a 404 fallback). Authenticated pages are wrapped in `AppLayout` which provides the `Header` top navigation bar. The `/login` and `/register` routes are **outside** `AppLayout` so that the Header is not rendered on authentication pages.

---

## 1. Login Page (`/login`)

**Component:** `features/auth/ui/LoginForm.tsx`
**Access:** Public
**Default landing page** for unauthenticated users (active redirect from other pages, except `/register`).

### UI Elements

| Element | Type | Description |
| --- | --- | --- |
| Email field | `TextField` | Email input with format validation (Zod: `z.email()`) |
| Password field | `TextField` | Password input (`type="password"`) |
| Login button | `Button` | Submits the form; disabled while loading |
| Register link | `Link` | Navigates to `/register` |
| Error alert | `Alert` | Shown on authentication failure |

### API Endpoints

| Action | Method | Endpoint | Request Body |
| --- | --- | --- | --- |
| Login | `POST` | `/api/v1/auth/login` | `{ email, password }` |

**Success response:** `{ access_token, token_type: "bearer", user: { id, email, role, display_name, created_at } }` — token stored in memory (prod) or sessionStorage (dev), user state set immediately, then redirect to `/dashboards`.

**Error responses:** `401` (invalid credentials), `429` (rate limit exceeded).

### Flow

1. User enters email and password.
2. Form is validated via Zod (`loginSchema`).
3. On submit, `POST /api/v1/auth/login` is called.
4. On success: token is stored, user profile (including `display_name`) is set in auth state, redirect to `/dashboards`.
5. On failure: error alert is displayed.

---

## 2. Registration Page (`/register`)

**Component:** `features/auth/ui/RegisterForm.tsx`
**Access:** Public
**Entry point:** Link from the Login page.

### UI Elements

| Element | Type | Description |
| --- | --- | --- |
| Email field | `TextField` | Email input with Zod validation (format + domain blocklist) |
| Submit button | `Button` | Submits the registration request |
| Login link | `Link` | Navigates back to `/login` |
| Success alert | `Alert` | Shown after successful request submission |

### API Endpoints

| Action | Method | Endpoint | Request Body |
| --- | --- | --- | --- |
| Register Request | `POST` | `/api/v1/auth/register-request` | `{ email }` |

**Success response:** `201` `{ message, id }` — request saved in `registration_requests` table with status `pending`.

**Error responses:** `422` (email already registered or domain blocklisted), `429` (rate limit exceeded).

### Flow

1. User enters their email address.
2. Form is validated via Zod (`registerSchema`) — checks format and blocked domains.
3. On submit, `POST /api/v1/auth/register-request` is called.
4. On success: success message is shown with a link back to login.
5. The request awaits admin approval.

---

## 3. Dashboard List Page (`/dashboards`)

**Component:** `features/dashboards/ui/DashboardList.tsx`
**Access:** Authenticated users
**Default redirect** from `/` after successful login.

### UI Elements

| Element | Type | Description |
| --- | --- | --- |
| DataGrid table | `DataGrid` | ID (short UUID) + Name + Created columns, sortable |
| Pagination | `DataGrid` | Default 25 rows/page, options: 10, 25, 50 |
| Empty state | `Alert` | Shown when user has no dashboard access |
| Loading spinner | `CircularProgress` | Shown during data fetch |
| Quick filter | `GridToolbar` | Built-in search/filter via DataGrid toolbar |

### API Endpoints

| Action | Method | Endpoint | Response |
| --- | --- | --- | --- |
| List dashboards | `GET` | `/api/v1/dashboards/my` | `DashboardSummary[]` |

### Flow

1. After login, user is redirected to this page.
2. `GET /api/v1/dashboards/my` fetches dashboards the user has access to.
3. Data is displayed in a sortable DataGrid table with short UUID and name columns.
4. Clicking a row navigates to `/dashboard/:id`.
5. If the session expires, the user is redirected to `/login`.

---

## 4. Dashboard View Page (`/dashboard/:id`)

**Component:** `features/dashboards/ui/DashboardView.tsx`
**Access:** Authenticated users

### UI Elements

| Element | Type | Description |
| --- | --- | --- |
| Dashboard title | `Typography` | Dashboard name header |
| Filters panel | `DashboardFilters` | Dynamic filters (Select / Multiselect / Date) based on dashboard config. A declared type with no evaluable control renders a **non-blocking warning inside the panel** and sends no value |
| Charts grid | Chart components | Plotly.js charts (Bar, Line, Pie, Table) arranged in a grid |
| Upload button | `Button` | Visible only for `admin` and `editor` roles; opens `UploadModal` dialog |
| Upload modal | `UploadModal` | Dialog with mode toggle, file dropzone, upload queue, processing status polling |

### API Endpoints

| Action | Method | Endpoint | Query Params |
| --- | --- | --- | --- |
| Get dashboard | `GET` | `/api/v1/dashboards/:id` | — |
| Get aggregated data | `GET` | `/api/v1/data/aggregated` | `dashboard_id`, `filters` (optional) — the client **omits** `graph_id` and issues one dashboard-wide request |
| Get filter values | `GET` | `/api/v1/dashboards/:id/filter-values` | `filter_name` |
| Upload file | `POST` | `/api/v1/upload/:dashboard_id` | Query: `mode=overwrite\|append`; Body: `multipart/form-data` |
| Check status | `GET` | `/api/v1/upload/status/:task_id` | Polled after upload |

### Flow

1. Page loads with dashboard ID from URL params.
2. Filters panel renders based on dashboard configuration.
3. Charts are fetched and rendered using Plotly.js React.
4. In the unmanaged view, changing filters triggers new data requests (filtered
   on the backend). A `multiselect` sends a **`list[str]`**, which the server
   matches as a membership union. Managed package dashboards stage edits behind
   Apply — see [Managed filters](#managed-filters-draft-apply-and-restore).
5. Clicking "Upload Data" opens the `UploadModal` dialog (no page navigation).
6. After successful upload and processing, dashboard data refreshes automatically: the aggregated data **and** the cached filter-option lists are invalidated together, so the options never describe the previous file.

### Render states

The unmanaged view does not have one "no data" state. It has **four**, defined in
`chartStates.ts` and classified over the served response, plus a fifth for a failed
refetch. The distinction that matters: **a present `0` is never the absent state.**

| # | State | Predicate | What the user sees |
| - | ----- | --------- | ------------------ |
| 1 | `NO_CHARTS` | the served graph list is empty (or there is no response) | An info alert: *"This dashboard has no charts to display."* |
| 2 | `NO_ROWS` | the graph served no rows | The chart frame with *"No data available for this chart"*. The graph itself still appears — it is **not** omitted from the response |
| 3 | `MEASURE_ABSENT` | rows exist, but the **resolved measure column is absent from every one of them** | The chart drawn as a **gap** — explicit `null` points — with the empty-state text **suppressed**, plus a per-chart caption naming the column, and one dashboard-scope warning. A `0` is a value, so this state is not reached by zero-valued rows |
| 4 | `RENDERED` | rows exist and at least one carries a value in the measure column | The chart |
| 5 | Stale retained data | a **background refetch of an already-succeeded query failed** | The **last good data stays visible**, with an out-of-date warning naming the time of the last successful update, instead of being replaced by an error page |

**The measure resolution is one rule, shared with the trace builder.** A configured
`config.metrics[0]` wins if it is among the response's served `metrics`; an absent or
empty served list is no authority and the configured name stands; otherwise the measure
falls back to the first served metric. Because the predicate and the trace call the same
resolver, a chart can never claim one column and draw another. The axis resolves the same
way against the served `dimensions`; an unresolvable **colour** column produces **no
grouping** rather than a guessed dimension.

**How many dashboards were quietly drawing flat zeros before this was fixed is
UNKNOWN.** Counting them needs a query over stored graph configs and aggregate rows that
nobody is authorised to run, so the magnitude is deliberately not estimated here —
including as zero. The state is defined by the served response, not by the historical
data: any graph whose resolved measure is absent from every served row renders as a gap
now, whether or not it was ever wrong before.

State 5's condition is deliberately narrow: it requires an `error`, a non-empty served
graph list, and a prior successful update. A first-load failure is state 1's cousin — a
plain error alert — not a stale-data view.

### Bounded response presentation

The aggregate response is bounded server-side (per-graph and per-dashboard row
caps; see [Dashboards API](../02-dashboards/dashboards-api.md)). The client
presents this without inventing its own signal: when a graph's
`rows_truncated` field is `true`, the chart renders a status line reading
**"Showing N of M"**, where both numbers come from the server —
`N` is the server's `returned_rows` (the number of rows the server actually
placed in `data`) and `M` is the server's `total_rows`. The client never derives
either number from its own array length (`DP-13-C`): a client that later
transforms `data` would otherwise show a count that stops describing what the
server sent. A graph that is not truncated renders **no** status line.

The dashboard-wide fetch is unchanged: the view issues one request for the
whole dashboard (`graph_id` absent) and each chart reads its own graph's
server-supplied counts out of that single bounded response. There is no
per-graph fan-out (`DP-13-A`).

The column names the states resolve against are the response's served `metrics`
and `dimensions` — the **post-alias** keys actually present on the rows, read off
the stored aggregate. They are not `config.metrics` / `config.x`, which are the
operator's **pre-alias** input, and the client applies no `_{metric_agg}` suffix
rule to them. See
[Processing API → Served measure and dimension names](../03-processing/processing-api.md#served-measure-and-dimension-names).

### Managed (packaged) dashboards

A dashboard bound to a packaged definition does not use the elements and flow
above. Its host is `features/dashboards/ui/managed/ManagedDashboardView.tsx`, which
renders the packaged controls, the chart cards and two data actions:

| Action | Component | Effect |
| --- | --- | --- |
| Export a chart as PNG | `ManagedChartCard` card action (`useManagedChartPngAction`) | Calls `exportManagedChartPng`; no request |
| Export the dashboard as PDF | V2 header action (`ManagedDashboardPdfAction` over `useManagedDashboardPdfAction`) | Calls `exportManagedDashboardPdf`; client-side encoding. A chart too dense to print legibly is exported at the largest population that fits, and its caption states the retained population. See [Export → A dense dashboard is bounded](architecture.md#export-png-and-pdf) |
| Upload data | `ManagedDashboardActions` → `ManagedBatchUploadModal` | The managed ingestion batch (not the legacy `/upload` route) |
| Clear data | `ManagedDashboardActions` → `ClearDashboardDataDialog` | One confirmed `DELETE …/data` |

After either data write, the host fences the dashboards cache so the charts and
filter options never describe the previous data. See
[Frontend Architecture → Managed V2 surface](architecture.md#managed-v2-surface)
for the modules and their contracts.

A selected managed filter keeps the accepted display label of its value while
the replacement option read is loading or has failed; that label is presentation
evidence only — it proves no selection validity, sends no id and changes no
request — and it is pruned when the selection, authority, dashboard or data
generation changes. A value no accepted answer has labelled stays unresolved and
never falls back to a raw id.

#### Managed filters: draft, Apply and restore

The V2 filter panel holds **two** selections. The **draft** is what the controls
render and edit; the **applied** selection is the only input to chart requests,
the saved record, the caption and the export capture. Editing a control changes
the draft only, so a sequence of edits dispatches no chart request at all.

One **Apply** action commits the whole draft, so the top panel and a chart
section's own filters (the profile year) are applied together; **Discard**
returns the draft to the applied selection. Apply is disabled while the draft's
validity check is still pending or a required audience is missing, and a refusal
is surfaced next to the control instead of being silently ignored. Applying an
unchanged draft sends no request and writes no storage record. An accepted Apply
re-reads only the scopes whose request actually changed:

| Applied change | Scopes re-read |
| --- | --- |
| profile year only | structure |
| measure, date interval, audience, category or entity selection | market and structure |
| unchanged draft | none |

Chart requests carry no option block. Option pages come from a separate
options-only read keyed by the **draft** option context, so the panel's search,
`Load more`, retry and validity do not depend on a chart response. The request
itself may still wait behind an active read: one managed read per actor and
dashboard is admitted at a time (see
[Frontend Architecture → HTTP Client](architecture.md#http-client)).

**Restore is options-first.** A saved selection becomes the draft, never a chart
request. The options-only read establishes authoritative validity for the saved
audience — and, under the existing non-audience rules, for the other committed
values; only an accepted answer promotes the draft into the applied selection and
starts the charts. A saved audience the published data no longer offers, or no
saved audience at all, clears the field and waits for an explicit choice and
Apply, even when exactly one audience is available. The panel never substitutes a
default such as `All 18+`.

For a V2 package the chart queries stay disabled until an accepted selection has
put an audience into the applied selection. The pre-chart surface distinguishes
four states:

| State | What the reader sees |
| --- | --- |
| No published data | *"No data has been published for this dashboard yet."* |
| Options request failed | *"Could not load the filter options. Try again."* with one Retry |
| Missing audience | *"Choose an audience to display this dashboard."* |
| Validity check pending | *"Checking the saved selection against the published data…"* |

A saved audience that was rejected adds its own warning — the saved value is no
longer available and an audience has to be chosen and applied.

**Retention and retry.** Once a selection has been accepted, its charts stay on
screen, captioned with that *applied* selection, until a replacement pair is
accepted. While a replacement loads, an updating indicator names the selection
being produced. A failed Apply keeps the retained charts and the draft edits, and
shows the chart error with a **Retry** that re-runs exactly the scopes that
failed — a year-only failure retries the structure scope only. Superseded
responses, a lost session authority, a reset and a replacement publication are
still refused by the existing fences, so a retained chart never outlives the
generation it was accepted for. The summary and the exports follow the visible
accepted pair, not the draft.

**Option panel.** The category and entity multiselects open as one checkbox list
that stays open while values are checked; selecting a value neither closes the
surface nor clears the typed search text. Because the API omits a control's own
selected values from its option page, the open list re-merges the draft selection:
a selected value stays listed, checked and individually deselectable, with the
last accepted label retained across searches and pages. An empty selection still
means "all" as before.

#### Managed coverage affordance

`ManagedChartCard` shows a per-chart coverage affordance derived solely from the
accepted `ChartResult.metric_coverage`
(`features/dashboards/model/managedMetricCoverage.ts`,
`classifyMeasureCoverage` / `describeMeasureCoverage`). It distinguishes four
states:

| State | Source | Rendered tone |
| --- | --- | --- |
| `complete` | every present measure observed at least `applicable_facts`, with no `no_data` reason | neutral — *Complete coverage* |
| `partial` | a present object that is neither complete nor unavailable | warning — *Partial: N of M facts observed* |
| `unavailable` | `unavailable_reason: "no_data"`, or every measure unavailable | missing — *No observations* (never a zero) |
| observed zero | a displayed `0.0` whose measure is `available` | observed-zero — *M: 0 observed of N facts* (a real zero, distinct from unavailable) |

The denominator is `applicable_facts` (the facts the chart's own dimension
renders), never the whole scope, and never below the observation. Facts the
dimension cannot place are reported separately from `missing_dimension_facts`
(*"N facts lack the chart dimension"*). A response without `metric_coverage`
(a legacy store) shows **neither** affordance and renders exactly as before; a
covered store with an empty window shows the no-data state rather than falling
back to legacy rendering. The export snapshot freezes the same classification
into its `charts` entries, so an artifact never claims a state the screen did
not show. See
[Managed Dashboard Query API → Per-chart metric coverage](../02-dashboards/dashboards-managed-query-api.md#33-calculate-managed-dashboard-charts-and-contextual-options).

---

## 5. User Profile Page (`/profile`)

**Component:** `features/users/ui/UserProfile.tsx`
**Access:** Authenticated users
**Profile link** is present in the top navigation bar on all authenticated pages.

### UI Elements

| Element | Type | Description |
| --- | --- | --- |
| Email display | Read-only text | User's email address |
| Display Name display | Read-only text | User's `display_name` (computed from email prefix) |
| Role display | Read-only text | User's role (`admin`, `editor`, or `viewer`) |
| Change Password button | `Button` | Navigates to `/profile/change-password` |
| Delete Account button | `Button` | Only visible for non-admin users; opens a confirmation dialog |
| Delete confirmation dialog | `Dialog` | Confirms account deletion with "Cancel" and "Delete" options |

### API Endpoints

| Action | Method | Endpoint | Description |
| --- | --- | --- | --- |
| Get profile | `GET` | `/api/v1/auth/me` | Returns current user profile (also available from login response) |
| Delete account | `DELETE` | `/api/v1/users/me` | Self-deletion (non-admin only) |

### Flow

1. Profile data is initialized from the login response via TanStack Query (no extra API call needed).
2. The profile displays email, display_name (computed from email prefix), and global role — all read-only.
3. Non-admin users see a "Delete Account" button.
4. Clicking delete opens a confirmation dialog.
5. On confirmation, `DELETE /api/v1/users/me` is called; on success, user is logged out and redirected to `/login`.

---

## 6. Change Password Page (`/profile/change-password`)

**Component:** `features/users/ui/ChangePasswordPage.tsx`
**Access:** Authenticated users
**Entry point:** Button on the Profile page, or forced redirect from login.

### UI Elements

| Element | Type | Description |
| --- | --- | --- |
| Info Alert | `Alert` | Shown in force mode: "Password change is required. Please set a new password to continue." |
| Current password field | `TextField` | Required; `type="password"` |
| New password field | `TextField` | Minimum 8 characters (validated via Zod) |
| Confirm password field | `TextField` | Must match new password |
| Change Password button | `Button` | Submits the form |
| Cancel button | `Button` | Navigates back to `/profile`; disabled in force mode |
| Error alert | `Alert` | Shown on failure |

### Force Mode

When the URL contains `?force=true`, the page enters **force mode**:
- An informational `Alert` is displayed at the top: "Password change is required. Please set a new password to continue."
- The Cancel button is disabled (user must change password to proceed)
- The form fields and validation remain identical to normal mode

Force mode is triggered automatically when the login response or silent refresh returns `force_password_change: true`. The frontend redirects to `/profile/change-password?force=true` using `window.location.href`.

### API Endpoints

| Action | Method | Endpoint | Request Body |
| --- | --- | --- | --- |
| Change password | `POST` | `/api/v1/auth/change-password` | `{ current_password, new_password, confirm_password }` |

**Success response:** `200` `{ message: "Password changed successfully" }` — redirect to `/profile` with success notification. The `force_password_change` flag is automatically cleared on the backend after a successful change, and **every token the user holds is revoked at the same time**, so the change signs the user out of this session too; a fresh login with the new password is required before `/profile` loads.

**Error responses:** `422` (confirmation mismatch, or new password below the strength floor), `401` (current password incorrect).

### Notes

- **The user is signed out by a password change.** Every token the user holds is revoked, including the one that made the change, so a fresh login with the new password is required. A session established *after* the change works normally.
- Form validation via Zod (`changePasswordSchema`): current password required, new password min 8 chars, confirmation must match.

---

## 7. Admin Panel (`/admin`)

**Component:** `features/admin/ui/AdminPanel.tsx`
**Access:** Admin only (enforced by `RoleBasedAccess` with `roles={['admin']}`)

### UI Elements

The admin panel uses a tabbed interface with 4 sections. Tab state (pagination, sorting) is preserved when switching between tabs by keeping all tab content mounted but hidden (`display: none/block` pattern).

| Tab | Component | Description |
| --- | --- | --- |
| User Management | `UserManagement` | DataGrid with inline role editing (singleSelect dropdown), row highlight during save, ConfirmDialog for delete and reset password, toast notifications, ResetPasswordResultDialog for displaying temp password |
| Registration Requests | `RegistrationRequests` | DataGrid with approve/reject actions via ConfirmDialog with configurable labels ("Approve"/"Reject"), toast notifications |
| Dashboard Management | `DashboardManagement` | DataGrid with short UUID, create/edit dialogs, ConfirmDialog for delete, toast notifications |
| Log Viewer | `LogViewer` | Processing logs with filtering and pagination |

### API Endpoints

| Action | Method | Endpoint |
| --- | --- | --- |
| List users | `GET` | `/api/v1/admin/users` |
| Update user role | `PATCH` | `/api/v1/admin/users/:id/role` |
| Delete user | `DELETE` | `/api/v1/admin/users/:id` |
| Reset user password | `POST` | `/api/v1/admin/users/:id/reset-password` |
| List registration requests | `GET` | `/api/v1/admin/registration-requests` |
| Approve request | `POST` | `/api/v1/admin/registration-requests/:id/approve` |
| Reject request | `POST` | `/api/v1/admin/registration-requests/:id/reject` |
| List processing logs | `GET` | `/api/v1/admin/logs/` |
| Get single log | `GET` | `/api/v1/admin/logs/:log_id` |
| Dashboard CRUD | `GET/POST/PUT/DELETE` | `/api/v1/dashboards/` |

### User Management Tab — Password Reset Flow

1. Each user row in the `UserManagement` DataGrid includes a "Reset Password" action button (Key icon) alongside the Delete button.
2. Clicking Reset Password opens a `ConfirmDialog` with the message: "Generate a new temporary password for {email}? The current password will be immediately invalidated."
3. On confirmation, `POST /api/v1/admin/users/{user_id}/reset-password` is called.
4. On success, a `RetrievePasswordDialog` opens with a "Show Password" button.
5. Clicking "Show Password" calls `POST /api/v1/admin/temp-passwords` with `{ retrieval_token }` in the request body.
6. On success, the password is displayed in `ResetPasswordResultDialog` with a Copy button (uses `navigator.clipboard.writeText` + toast "Copied").
7. On error (404 — expired/already retrieved), a toast "Password expired or already retrieved" is shown. A `503` means the store is unreachable, which is a different condition and is surfaced separately, not as a spent token.
8. The admin copies the temp password and communicates it securely to the user.
9. The user's `force_password_change` flag is set to `True`, so on next login they are forced to change their password.

### Registration Approval Flow

1. Admin views pending registration requests in a DataGrid table.
2. Approve/reject actions use `ConfirmDialog` with configurable `confirmLabel` ("Approve" / "Reject").
3. On approve: `POST /api/v1/admin/registration-requests/:id/approve` creates a user with a random temporary password.
4. On success, a `RetrievePasswordDialog` opens with a "Show Password" button.
5. Clicking "Show Password" calls `POST /api/v1/admin/temp-passwords` with `{ retrieval_token }` in the request body.
6. On success, the password is displayed in `ResetPasswordResultDialog` with a Copy button.
7. On error (404 — expired/already retrieved), a toast "Password expired or already retrieved" is shown.
8. On reject: the request status is set to `rejected`.

> **Note:** Both flows use a two-step retrieval pattern — reset/approve returns a `retrieval_token`, and the password is fetched separately via `POST /admin/temp-passwords` with the handle in the **request body**. Carrying the handle in the body keeps it out of the request line and therefore out of the **application's** access log; the legacy `GET /admin/temp-passwords/{token}` still serves and is deprecated, with removal named for release 1.0.9. This ensures plaintext passwords never appear in the reset/approve API responses. Toast notifications confirm success/failure of actions.
>
> Each issuance response also carries `credential_stored`. If it is `false`, the temporary password never reached the store and the returned token will not work. The recovery for either flow is a **new admin reset** for the returned `user_id` (`POST /api/v1/admin/users/{user_id}/reset-password`), which issues a fresh handle; a reset can simply be issued again. An approval cannot be repeated, because the request is already `approved` and a second approve answers `409`. The response status is still `200`, because the password change itself succeeded.

---

## 404 Page

**Component:** `shared/components/NotFound.tsx`
**Access:** Public
**Rendered** for any unmatched route (`*` path).

---

## Cross-References

- [Auth Flow](auth-flow.md) — Detailed authentication and authorization flow
- [Upload UI](upload-ui.md) — Upload modal and file handling details
- [Frontend Security](frontend-security.md) — Security measures for all pages
- [Authentication API](../01-auth/auth-api.md) — Backend auth endpoint specs
- [Processing API](../03-processing/processing-api.md) — Upload, data endpoint specs, and the served `metrics` / `dimensions` / `layout` contract
- [Dashboards API](../02-dashboards/dashboards-api.md) — Dashboard and graph CRUD
- [Admin API](../04-admin/admin-api.md) — Admin panel endpoints
