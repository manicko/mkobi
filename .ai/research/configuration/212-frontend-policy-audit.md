# Task 212 — Project-wide frontend settings, design tokens and contract synchronization

Read-only audit. No source, test, manifest, lockfile or configuration file was modified; the only
files created are the three deliverables plus git-ignored scratch under `.ai/tmp/212/`.

| Item | Value |
| --- | --- |
| Evidence revision verified at | `018298216f4f6ae0d8c04792b182c47ae0e5b5ce` (`feat/react`) |
| Working tree at verification | `frontend/` and `src/` clean (verified with `git status --porcelain -- frontend src`). Other owners changed out-of-scope paths while this audit ran: `M Makefile.ps1`, untracked `.ai/plans/80-dependency-maintenance-batch.md`, `.ai/tools/run_dependency_scan.py`, `tests/test_dependency_scan.py` (the 207–210 dependency batch). None of them touches this audit's scope. |
| In-scope tracked files | 254 (`git ls-files frontend`) — every one has a ledger row |
| Ledger | `.ai/research/configuration/212-frontend-file-ledger.csv` — 254 data rows (65 `reviewed_with_policy`, 183 `reviewed_no_policy`, 6 `excluded`) |
| Inventory | `.ai/research/configuration/212-frontend-configuration-inventory.csv` — 70 concepts |
| Cross-check | ledger path set equals `git ls-files frontend` exactly (0 differences); every concept id cited by the ledger exists in the inventory |

**Revision drift note.** The task pins `0182982`. HEAD was still `0182982` at the end of this audit. Two
in-flight changes from other owners were observed and are out of scope: the 207–210 dependency batch
(`M Makefile.ps1`, new untracked dependency-scan files) and the sibling audit deliverables under
`.ai/research/configuration/`. [observation] Because `git status --porcelain -- frontend src` stayed
empty, no in-scope path changed and no re-check was required. If HEAD later advances from
documentation-only commits, only the ledger's `evidence_revision` column and the counts above need
re-confirmation.

**What "verified" means here.** Every claim below is derived from reading the file at the cited line at
`0182982`, or from a read-only probe. No live backend, browser, container or database was started, and
no real `.env*` file was read; tracked `.env.example`-class files (`docker/.env.production`) were read
because they are the legitimate documented operator surface. [observation] No effective deployment
value is claimed anywhere: every default below is the code default, and nothing was measured against a
running service.

---

## 1. Findings, ordered by user-visible wrongness

Ordering rule: a displayed limit that disagrees with what the server accepts outranks a cosmetic
literal; a present-tense false statement outranks a latent one. Findings that need an operator ENV
change (F1–F3, F6, F8) are separated from internal constants (F4, F5, F9–F11) and from design tokens
(inventory rows `ui.design.*`, `ui.export.*`, `ui.inspection.*`, and §4a).

### F1 — The browser's 64-member ceiling is a deployment policy copy, and the controller's copy is dead code

- **Concept / unit:** `ingestion.batch.max_members` — members.
- **Authority:** `src/mkobi/config.py:610` → `max_members: int = Field(default=64, ge=1, le=64)`,
  propagated as `MANAGED_BATCH__MAX_MEMBERS` (`docker/docker-compose.yml:196`, `:310`), pinned to `35`
  by the historical B07 overlay (`docker/docker-compose.b07.override.yml:25`, `:61`). [observation]
- **Frontend copy:** `frontend/src/features/upload/model/managedBatchState.ts:40` →
  `export const MAX_BATCH_MEMBERS = 64`.
- **Default:** 64. **Effective runtime value:** the server's effective value was not measured (no live
  service). [unmeasured] The client's effective value is 64 and is measured: probe output
  `MAX_BATCH_MEMBERS 64`, `ADMISSION_LIMITS {"maxMembers":64,...}`.
- **End-to-end trace (selection → draft → admission → copy → recovery):**

  | Step | Location | Behaviour |
  | --- | --- | --- |
  | Selection | `frontend/src/features/upload/ui/ManagedBatchUploadModal.tsx:230` → `controller.setFiles` | no component-level count rule |
  | Pure draft validation | `managedBatchState.ts:196` (`files.length > MAX_BATCH_MEMBERS`) inside `draftMembersFromFiles` | **this is the enforcement point**: refusal reason `count` |
  | Controller admission | `useManagedBatchController.ts:1509-1510` | converts the pure refusal into `rejection('stale_draft', { result })`; no second count check |
  | Start gate | `useManagedBatchController.ts:1557` and `ManagedBatchUploadModal.tsx:205`, both calling `isDraftReadyToStart` (`managedBatchState.ts:221-222`) | `members.length <= MAX_BATCH_MEMBERS` |
  | Controller "limit" | `useManagedBatchController.ts:224` → `maxMembers: MAX_BATCH_MEMBERS` inside `ADMISSION_LIMITS` | **never read anywhere** (`git grep maxMembers -- frontend` returns only this declaration) |
  | Copy | `managedBatchState.ts:102` (interpolated), `ui/BatchFileDropzone.tsx:115`, `ui/ManagedBatchUploadModal.tsx:277` | all three interpolate the same constant, so copy and validator cannot disagree *with each other* |
  | Error recovery | `useManagedBatchController.ts:1502-1512` (`setFiles` returns the typed refusal; nothing is sent) and `:1860-1868` (`budgetRefusal`, the sibling terminal refusal) | a count refusal leaves the draft unchanged and dispatches nothing |

  **Correction to the triage premise.** The triage stated the controller value is "a mirror constant
  whose enforcement flows through the pure predicate". [observation] That is right about enforcement
  but understates the redundancy: `ADMISSION_LIMITS.maxMembers` is not merely a mirror, it is **dead**.
  There are exactly two live count checks, both in `managedBatchState.ts` (`:196`, `:222`).
- **Duplication / conflict:** one concept, one declaration and five live consumers plus one dead mirror
  (`managedBatchState.ts:102,196,222`; `BatchFileDropzone.tsx:115`; `ManagedBatchUploadModal.tsx:277`;
  dead at `useManagedBatchController.ts:224`). The conflict is not internal — it is against the server:
  with `MANAGED_BATCH__MAX_MEMBERS=500` (the stated functional requirement) the UI still refuses file 65
  and says "Choose between 1 and 64 files". [observation]
  Server-side the value is additionally capped by `BatchCreateRequest.members` `max_length=64`
  (`src/mkobi/models/ingestion_batch.py:459`), so today a raised setting is refused at three layers
  (213/211 own the DTO and ORM layers).
- **Scope:** global per deployment; not dashboard-scoped.
- **Visibility:** public — it is displayed copy.
- **How it is built/refreshed:** compiled into the bundle at `npm run build`; changing it requires a
  frontend rebuild and redeploy. No runtime read exists.
- **Min/max provenance:** server `ge=1, le=64`; Compose default `64`; B07 overlay `35`.
- **Existing tests:** `frontend/src/features/upload/model/__tests__/managedBatchState.test.ts:192`
  ("accepts exactly 64 members and a 255-character basename") and the count-refusal cases in the same
  file. `managedBatchAdmission.test.ts:605,625` exercise `ADMISSION_LIMITS.budgetMs`, not the count.
- **Smallest recommendation:** [proposal] treat the frontend ceiling as a *supplied* value, not a
  module constant: add an explicit `memberLimit` parameter to `draftMembersFromFiles` and
  `isDraftReadyToStart` (defaulting to a client safety cap, never to a deployment claim), delete the
  dead `ADMISSION_LIMITS.maxMembers`, and feed the value from the capability read in §3. Copy sentences
  already interpolate, so they follow for free.
- **Compatibility / rollout risk:** [proposal] an old bundle stays at 64 (acceptable per plan 79 §5);
  a new bundle with no capability must not silently claim 64 as "server-agreed" — it should say the
  limit is unknown and let the server refuse. Deleting `ADMISSION_LIMITS.maxMembers` is a public-export
  change (`frontend/src/features/upload/index.ts:11` exports `ADMISSION_LIMITS`), so it needs a
  deprecation note.
- **Acceptance check:** with a stub capability of 500, `draftMembersFromFiles(…, 500 files)` returns
  `ok: true`, the dropzone sentence contains "500", and `start()` dispatches a create with 500 members;
  with no capability, the Start control states that the limit is unknown and no client-side number is
  displayed as authoritative.

### F2 — The 110-second admission budget is an independent constant that disagrees with the server's 120-second admission window

- **Concept / unit:** `ui.batch.admission_budget_ms` (client) vs `ingestion.admission.timeout_seconds`
  (server) — milliseconds vs seconds.
- **Authority:** the server owns the admission window:
  `src/mkobi/config.py:621` → `admission_timeout_seconds: int = Field(default=120, gt=0)`, applied at
  `src/mkobi/db/repositories/ingestion_batch_repo.py:78-79` and revalidated before every member
  upload at `src/mkobi/db/repositories/ingestion_batch_repo.py:157-168`; the effective deadline is
  `min(admission_deadline, expires_at)` (`src/mkobi/services/ingestion_batch_service.py:386`).
  [observation]
- **Frontend copy:** `frontend/src/features/upload/model/useManagedBatchController.ts:226` →
  `budgetMs: 110_000` inside `ADMISSION_LIMITS` (`:222-233`). The file's own comment (`:212-220`) calls
  it "the shared timing contract's whole local admission/transfer/finalize window" and concedes "the
  server may configure a shorter deadline, which always remains authoritative". [observation]
- **Default:** 110 000 ms client / 120 s server. **Effective runtime values:** client measured
  (`ADMISSION_LIMITS.budgetMs === 110000`); server not measured. [unmeasured]
- **Enforcement shape (important):** the budget is a *dispatch gate*, not a wall-clock cap.
  `isBudgetSpent()` (`:1543-1546`) is consulted before the create (`:1563`), before each member PUT
  (`:1753`) and before the finalize (`:1791`). Nothing cancels an in-flight request at the deadline, and
  `ADMISSION_LIMITS.memberUploadMs: 30_000` (`:228`) — documented as "the longest one member PUT may
  run before the local deadline clips it" — **is never read** (`git grep memberUploadMs` returns only
  the declaration). [observation] The real per-request bound is the axios timeout
  `INGESTION_MEMBER_UPLOAD_TIMEOUT_MS = 30_000` (`frontend/src/features/upload/api/ingestionBatchApi.ts:50`,
  applied at `:188`).
- **Consequence:** a PUT dispatched at 109.9 s may still be in flight at ~139.9 s, i.e. past the
  server's 120 s deadline, where the server refuses it. In the other direction, a batch that would
  finish at 115 s is abandoned at 110 s with the typed `budget` refusal ("The upload ran out of time",
  `:1848`). [observation]
- **What breaks if the server policy changes:** if an operator lowers the admission window the client
  keeps sending until its own 110 s and receives mid-transfer server refusals, so the last member is
  reported as a member failure rather than as an expired window (safe — nothing is replayed — but
  misattributed); if it is raised the client aborts early and reports a false timeout. [observation]
  Both directions are wrong, neither is detected.
- **Latent, not active, today:** [observation] `MANAGED_BATCH__ADMISSION_TIMEOUT_SECONDS` is **not**
  propagated by Compose (absent from `docker/docker-compose.yml` and from the documented list in
  `docker/.env.production:53-70`), so an operator cannot currently move the 120 s default through the
  supported surface. The disagreement becomes reachable the moment that key is added.
- **Distinct budgets that must not be conflated:** whole-admission window (110 s / 120 s); per-request
  transport timeouts (10 s read / 15 s write / 30 s member upload); status observation window
  (`observation_window_seconds`, server-derived `job_timeout_seconds + 300`, consumed by the client —
  see F5); Stop command bounds (10 s read + 10 s settle, `useManagedBatchController.ts:247-250`);
  uncertain-write reconciliation (3 reads / 45 s, `:203-205`).
- **Existing tests:** `managedBatchAdmission.test.ts:605,625` advance the fake clock by
  `ADMISSION_LIMITS.budgetMs` and assert the `budget` refusal; `managedBatchController.repeatedAdmission.test.ts:788`
  advances by `budgetMs * 3`. No test compares the client budget to any server value. [observation]
- **Smallest recommendation:** [proposal] derive the client window from a supplied server value with an
  explicit, documented allowance (e.g. `serverAdmissionSeconds * 1000 - settlementAllowance`), keep the
  constant only as the no-capability fallback, delete the dead `memberUploadMs`, and stop the loop at
  the deadline rather than only before the next dispatch if the intent is a hard cap.
- **Compatibility / rollout risk:** [proposal] lowering the client window is safe; raising it without a
  server value lengthens the window in which a batch can be abandoned. Do not silently reuse 120 s.
- **Acceptance check:** with a stub capability of 45 s, `isBudgetSpent()` becomes true at 45 s and no
  further request is dispatched; with 600 s, a 300 s fake-clock run still dispatches and the refusal
  message no longer claims a fixed 110 s.

### F3 — The upload error copy hardcodes the default of an operator setting and mislabels two other refusals

- **Concept / unit:** `ui.upload.error_message.max_file_size` — a sentence, projecting **two** different
  server limits depending on which path produced the refusal: `upload.max_file_size_mb` (legacy
  unmanaged upload, `src/mkobi/config.py:591`, default 100, bytes derived at `:1257-1259`) and
  `ingestion.member.max_compressed_bytes` (managed path, `src/mkobi/config.py:611`, default 100 × 1024²).
- **Authority:** `src/mkobi/config.py:591` (`max_file_size_mb: int = Field(default=100, …)`, legacy) and
  `src/mkobi/config.py:611` (`max_member_compressed_bytes: int = Field(default=100 * 1024**2, gt=0)`,
  managed), the latter propagated as `MANAGED_BATCH__MAX_MEMBER_COMPRESSED_BYTES`
  (`docker/docker-compose.yml:197`, `:311`). [observation]
- **Frontend copy:** `frontend/src/features/upload/model/errorMessages.ts:10` →
  `'File size exceeds the allowed limit (maximum 100 MB)'`, pinned by
  `frontend/src/features/upload/model/__tests__/errorMessages.test.ts:8`.
- **Default:** 100 MB (legacy, 104 857 600 bytes) and 104 857 600 bytes (managed). **Effective runtime
  values:** not measured. [unmeasured]
- **Duplication / conflict:** two problems in one string.
  1. The number is a copy of an operator setting's default on both paths. Setting
     `MANAGED_BATCH__MAX_MEMBER_COMPRESSED_BYTES=52428800` (or `UPLOAD__MAX_FILE_SIZE_MB=50`) makes the
     sentence false. [observation] One sentence cannot be right for two independently configurable
     limits; it is already ambiguous which limit it describes.
  2. `ErrorCode.FILE_TOO_LARGE` is reused by the server for three different refusals:
     member compressed bytes (`src/mkobi/services/ingestion_batch_service.py:435,450`), the aggregate
     row budget (`src/mkobi/data/processing/package_batch.py:87-91`) and the intermediate byte budget
     (`:95-99`). The interceptor renders `"${localizedMessage}: ${message}"`
     (`frontend/src/shared/api/axiosInstance.ts:129-131`), so a row-budget refusal is shown as
     "File size exceeds the allowed limit (maximum 100 MB): Managed aggregate row budget exceeded".
     [observation]
- **Scope:** the unmanaged/legacy upload surface and any `FILE_TOO_LARGE` toast. [observation] The
  managed batch surface is *not* affected: batch calls set `skipErrorToast` and render the server's own
  detail (`frontend/src/features/upload/ui/BatchProgress.tsx:109,292`).
- **Visibility:** public copy.
- **Existing tests:** the exact-string test above. It is a legitimate snapshot expectation, not an env
  finding, but it also freezes the wrong number.
- **Smallest recommendation:** [proposal] remove the number from the sentence ("File size exceeds the
  configured limit") and let the server's RFC 9457 detail carry the effective bound; if a number is
  wanted, derive it from a capability field, never from a literal.
- **Compatibility / rollout risk:** low — copy-only change plus one test expectation.
- **Acceptance check:** a test asserts the sentence contains no digit-and-unit limit, and an
  override-based test with a 50 MiB member ceiling asserts the displayed text does not claim 100.

### F4 — Seven managed-query request bounds are mirrored across tiers by hand; three are dead

- **Concepts / unit:** `api.query.chart_ids.max`, `api.query.option_controls.max`,
  `api.query.selection.max_values`, `api.query.value_max_length`, `api.query.request.max_bytes`,
  `api.query.option_page.limit` (counts, characters, bytes).
- **Authority:** `src/mkobi/models/dashboard_query.py:48-54` (`MAX_CHART_IDS=64`,
  `MAX_OPTION_CONTROLS=8`, `MAX_SELECTION_VALUES=10_000`, `MAX_VALUE_LENGTH=256`,
  `MAX_REQUEST_BYTES=1 MiB`, `MAX_OPTION_PAGE_LIMIT=200`, `DEFAULT_OPTION_PAGE_LIMIT=100`), enforced at
  `:120` (`limit` field), `:137-138,165,169` (selection lists) and `:199` (serialized request size).
  [observation]
- **Frontend copy:** `frontend/src/shared/types/managedDashboard.types.ts:41-47`, whose own comment
  says "Request bounds mirroring `dashboard_query.py` module constants". Live consumers:
  `MAX_SELECTION_VALUES` (`managedDashboardApi.ts:1006`, `ManagedDashboardView.tsx:594`),
  `MAX_VALUE_LENGTH` (`ManagedDashboardView.tsx:1154`), `MAX_OPTION_PAGE_LIMIT`
  (`managedDashboardApi.ts:787,977`), `DEFAULT_OPTION_PAGE_LIMIT`
  (`ManagedDashboardView.tsx:386,527,817`).
- **Dead copies:** `MAX_CHART_IDS`, `MAX_OPTION_CONTROLS`, `MAX_REQUEST_BYTES` are exported and never
  read by any frontend consumer (`git grep` finds only the declarations). [observation] Consequence:
  the client has **no** request-size preflight and no chart-id/control-count preflight; an oversized
  managed query is only refused by the server.
- **Duplication / conflict:** seven duplicated values, one drift guard absent. The only cross-tier
  guard that exists is for *enums* (`frontend/src/shared/types/__tests__/enums.test.ts:47,89-199`),
  which parses `../src/mkobi/models/enums.py` as text — a working, cheap precedent, not applied to
  numeric bounds.
- **Scope:** per request. **Visibility:** public (server refuses), internal (client copy).
- **Existing tests:** none compare these to the backend. [observation]
- **Smallest recommendation:** [proposal] extend the existing source-parsing parity test pattern with
  one case that reads `src/mkobi/models/dashboard_query.py` and asserts the seven exported TS values;
  delete or wire the three dead ones.
- **Compatibility / rollout risk:** none for the test; wiring `MAX_REQUEST_BYTES` changes behaviour and
  is optional.
- **Acceptance check:** changing `MAX_OPTION_PAGE_LIMIT` in the Python module alone makes the frontend
  test fail with the differing pair named.

### F5 — A runtime capability channel already exists for the observation window (the pattern to reuse, plus one clamp to review)

- **Concept / unit:** `ingestion.status.observation_window_seconds` (derived server value) →
  `BatchStatus.observation_window_seconds` (wire) → `ui.batch.observation.*` (client policy), built from
  `ingestion.status.observation_settlement_allowance_seconds`.
- **Authority:** `src/mkobi/models/ingestion_batch.py:126` →
  `OBSERVATION_SETTLEMENT_ALLOWANCE_SECONDS = 300`, derived at
  `src/mkobi/services/ingestion_batch_service.py:326-329` as `job_timeout_seconds + 300`; declared on
  the DTO at `src/mkobi/models/ingestion_batch.py:500` (`gt=0`, nullable). [observation]
- **Frontend consumption:** `frontend/src/features/upload/model/managedBatchObservationPolicy.ts:106-112`
  consumes it defensively: absent/null/non-finite/non-positive keeps the legacy 900 000 ms, a valid
  value is multiplied by 1000 and clamped to `maxAdvertisedWindowMs = 3_600_000`
  (`useManagedBatchController.ts:193`). Measured: `advertisedWindowMs({observation_window_seconds:2400}) === 2_400_000`,
  `(2700) === 2_700_000`, `(999_999) === 3_600_000`, `(undefined) === 900_000`. [observation]
- **Why it matters for this audit:** it is the *only* server-owned policy the client currently reads at
  runtime, and it proves three things the capability design needs: (a) a nullable, optional field on an
  existing authenticated response is enough to ship a policy value; (b) the client can clamp and fall
  back without inventing a value; (c) the value is a *recommendation*, and the client's own hard cap
  (`maxPollReads = 300`) is never raised by the server. [observation]
- **Conflict to note:** the legacy fallback (900 s) is shorter than the server's own derived window
  (900 + 300 = 1200 s at the default), so an older server that omits the field is under-observed by
  300 s. This is conservative, not wrong. [observation]
- **Smallest recommendation:** [proposal] reuse exactly this shape for the member ceiling and the
  admission window; do not create a second capability endpoint for the same dashboard if the status
  payload already carries the channel.
- **Acceptance check:** a status payload without the field keeps today's 900 s budget; a payload with
  `2400` yields 2 400 000 ms; a payload with a 4-hour window is clamped to 1 h.

### F6 — The dashboard update form allows a description the server refuses

- **Concept / unit:** `api.contract.dashboard_description_max_length` — characters.
- **Authority:** `src/mkobi/models/dashboard.py:131` (create) and `:217` (update), both
  `description: str | None = Field(None, max_length=200)`. [observation]
- **Frontend copy:** `frontend/src/shared/types/formSchemas.ts:31` (create, 200 — correct) and
  `:40` (update, **500** — wrong). The same 200 also appears at
  `frontend/src/features/admin/model/dashboardCreation.ts:27` (package mode). [observation]
- **Default:** 200. **Effective runtime value:** not measured. [unmeasured]
- **Duplication / conflict:** a genuine client/server disagreement in one direction only: the update
  form accepts 201–500 characters and the server rejects the value as a validation error. User-visible
  as a failure after submit.
- **Existing tests:** `frontend/src/shared/types/__tests__/formSchemas.test.ts:86-88` is titled "rejects
  description longer than 500 characters" but asserts 501 against a schema whose bound is 200 — it
  passes for the wrong reason and would keep passing if the schema were widened to 500. Nothing pins
  the update description bound to the server. [observation]
- **Smallest recommendation:** [proposal] set the update schema to 200 and add one parity case (same
  source-parsing pattern as F4) covering create and update description bounds.
- **Acceptance check:** `updateDashboardSchema.safeParse({description: 'x'.repeat(201)}).success === false`
  and a test that reads `src/mkobi/models/dashboard.py` fails if the two diverge.

### F7 — The change-password form enforces a strict subset of the server's password policy

- **Concepts / unit:** `auth.password.min_length` (8), `auth.password.character_classes`
  (digit **and** letter), `auth.password.max_length_bytes` (72, bcrypt budget).
- **Authority:** `src/mkobi/utils/validators.py:120` (`min_length: int = 8`), `:152` (digit), `:155`
  (letter), `:158-161` (byte ceiling from `src/mkobi/core/security.py:38` `MAX_PASSWORD_LENGTH = 72`).
  [observation]
- **Frontend copy:** `frontend/src/shared/types/formSchemas.ts:57-58` — minimum 8 and "at least one
  digit". No letter rule, no byte ceiling.
- **Duplication / conflict:** the client accepts `"12345678"` and the server refuses it (no letter);
  the client accepts a 100-character password the server refuses (bcrypt bytes). Both are
  present-tense user-visible failures that a client-side rule was supposed to prevent.
- **Existing tests:** `formSchemas.test.ts:209` pins the 8-character rule only. [observation]
- **Smallest recommendation:** [proposal] add the letter rule to the frontend schema; expose the byte
  ceiling as a length hint only if the product wants it (it is an internal constant, not operator
  policy).
- **Acceptance check:** a schema test refuses `"12345678"` and a 73-byte ASCII password, matching the
  server validator.

### F8 — The package-catalog page size duplicates a server default

- **Concept / unit:** `api.catalog.page_limit` — rows.
- **Authority:** `src/mkobi/models/dashboard_package_catalog.py:70` →
  `limit: int = Field(default=20, ge=1, le=100)`. [observation]
- **Frontend copy:** `frontend/src/features/admin/model/useDashboardPackageCatalog.ts:25` →
  `PACKAGE_CATALOG_PAGE_SIZE = 20`, always sent explicitly (`:110`). [observation]
- **Conflict assessment:** benign today — the client always sends the value and the server accepts
  1–100, so a changed server default does not break the picker; a changed *maximum* below 20 would.
  Low severity, but it is still a second authority for one concept and the comment calls it "the server
  default".
- **Smallest recommendation:** [proposal] treat it as a client page-size choice (rename to
  `CATALOG_PAGE_SIZE`) or read the server's `limit` from the response envelope; do not describe it as
  the server's default.
- **Acceptance check:** a test that changes the Python default to 50 leaves the frontend green and the
  frontend no longer claims to mirror it.

### F9 — The shared transport has no default request timeout

- **Concept / unit:** `ui.transport.default_request_timeout_ms` — milliseconds.
- **Location:** `frontend/src/shared/api/axiosInstance.ts:16-21` — `axios.create({ baseURL, withCredentials, headers, maxRedirects })`,
  no `timeout`. [observation]
- **Consequence:** only the callers that pass an explicit timeout are bounded — batch API
  (`ingestionBatchApi.ts:44,47,50`), managed reads (`managedDashboardApi.ts:362,1063`), auth writers
  (`authApi.ts:10`). Everything else is unbounded: `dashboardApi.ts:135,145,159` (my dashboards,
  dashboard detail, aggregated data), `dashboardApi.ts:170` (filter values), `adminApi.ts` (all admin
  reads/writes), `dashboardPackageApi.ts:30` (catalog), `uploadApi.ts:16,34,38` (legacy upload).
  [observation]
- **Why it is a configuration finding and not a bug report:** the timeout is an unowned transport
  policy: it is neither a named constant nor an operator setting, so it cannot be audited, tested or
  changed in one place.
- **Recommendation:** [proposal] give the shared instance one named default (or a per-caller policy
  table) and document the exception list; do not add an ENV for it.
- **Acceptance check:** a test asserts every `axiosInstance` call site in `src/` either inherits a
  finite default or passes an explicit timeout.

### F10 — A server rate-limit refusal is unclassified on the batch path

- **Concepts / unit:** `auth.upload.rate_limit` — 100 attempts per 3600 s per actor, at
  `src/mkobi/services/ingestion_batch_service.py:396-404`; the refusal carries `Retry-After`.
  [observation]
- **Frontend:** `classifyIngestionBatchError` (`frontend/src/features/upload/api/ingestionBatchApi.ts:308-326`)
  maps 404/403/409/422/timeout and leaves 429 as `unknown`; the shared interceptor deliberately
  suppresses its toast for 429 (`frontend/src/shared/api/axiosInstance.ts:128`). [observation]
- **Consequence:** a rate-limited member upload becomes a generic failure with no `Retry-After`
  guidance. Behaviourally safe — a 4xx is a definite refusal, so nothing is replayed
  (`useManagedBatchController.ts:1912-1914`) — but not actionable, and the limit itself is invisible to
  the user and to the client.
- **Recommendation:** [proposal] classify 429 explicitly, surface the server's `Retry-After` in the
  failure detail, and never auto-retry a batch mutation.
- **Acceptance check:** a 429 response produces a failure whose message names the wait, and no second
  request is dispatched.

### F11 — Blank-cell display bounds are duplicated from the server's bounded-response constants

- **Concept / unit:** `ingestion.diagnostics.max_columns`, `ingestion.diagnostics.max_samples`,
  `ingestion.diagnostics.header_max_length` — 50 columns / 3 samples / 120 characters.
- **Authority:** `src/mkobi/models/ingestion_batch.py:101-106`
  (`BLANK_COLUMNS_MAX = 50`, `BLANK_SAMPLES_MAX = 3`, `BLANK_HEADER_MAX_LENGTH = 120`). [observation]
- **Frontend copy:** `frontend/src/features/upload/model/managedBatchState.ts:624,627,630`, applied at
  `:708,711,715,683`. The client re-truncates a response the server already bounded.
- **Conflict assessment:** harmless (the client can only truncate further) but it means a server that
  raises `BLANK_COLUMNS_MAX` shows fewer columns than it sent, silently, and the copy says the totals
  stay exact while the details are client-truncated.
- **Recommendation:** [proposal] keep only a defensive cap (e.g. `slice` without a shared number) or
  import the bound through the generated contract; do not restate the server's number as a display
  rule.
- **Acceptance check:** a response with 60 columns renders all 60 when the server bound is 60.

### F12 — Deliberate, documented restatements that must not be "fixed"

- [observation] `frontend/src/features/dashboards/inspection/png/inspectionLimits.ts:1-14` and
  `frontend/src/features/dashboards/inspection/pdf/inspectManagedDashboardPdf.ts:103-110` restate the
  export contract's ceilings *on purpose*, with the stated rationale that the inspector is the writer's
  independent oracle and a shared constant would hide a symmetric defect. This is a legitimate
  exception to "derive, do not copy". [proposal] Record it as an allow-listed exception in whatever CI
  guard F4 introduces, rather than removing it.

### F13 — Manual API types, runtime decoders and the absent generation command

- [observation] Manual wire types: `frontend/src/shared/types/api.types.ts` (609 lines, no numeric
  bounds), `shared/types/ingestionBatch.types.ts` (172), `shared/types/managedDashboard.types.ts`
  (476), `shared/types/enums.ts` (345), `features/admin/model/dashboardPackage.types.ts` (59).
- [observation] Runtime validation that actually exists: the JWT payload schema
  (`shared/auth/tokenStore.ts:7-48`, zod); the catalog page narrowing
  (`features/admin/model/useDashboardPackageCatalog.ts:28-48`); the palette narrowing
  (`managedChartPalette.ts:117-119`); the bounded-cell projection (`managedBatchState.ts:700-727`);
  RFC 9457 error narrowing (`shared/api/errorHandler.ts:37-70`); the PDF expectation parser
  (`features/dashboards/inspection/pdf/pdfExpectation.ts`).
- [observation] There is **no** runtime validation of a success payload: `BatchStatus`,
  `DashboardDetail`, `AggregatedDataResponse` and the managed query responses are consumed as cast
  TypeScript shapes. The one defensive read of a capability field is
  `typeof advertised === 'number'` in `managedBatchObservationPolicy.ts:108`.
- [observation] There is **no** schema-generation command. `frontend/package.json:6-16` has only
  `dev, build, lint, test, test:watch, inspect:png, inspect:pdf, fixture:pdf, preview`; no
  `openapi.json` is tracked (`git ls-files` → only `tests/test_openapi.py`); the only `openapi` mention
  in `frontend/` is a prose comment. `Makefile.ps1` has no generation target.
- [observation] The only cross-tier contract check that exists is the enum parity test
  (`shared/types/__tests__/enums.test.ts`), which reads `../src/mkobi/models/enums.py` as text.

### F14 — Frontend environment exposure is minimal and carries no secret

- [observation] Exactly one build-time variable is read: `VITE_API_URL`
  (`frontend/src/shared/config/env.ts:13,23`), defaulting to the same-origin `/api/v1` (`:10`) with a
  parity test against the backend prefix (`env.test.ts`). `import.meta.env` is otherwise used only for
  `DEV`/`PROD` mode (`app/providers.tsx:48`, `shared/auth/tokenStore.ts:127`,
  `shared/components/ErrorBoundary.tsx:35`, `shared/components/ErrorPage.tsx:11`).
- [observation] No `VITE_*` value names a limit, host, credential or feature policy; nothing in the
  bundle is a secret. The development-only proxy target `http://app:8000` lives in
  `frontend/vite.config.ts:11` and never reaches a production build.
- [observation] `ui.auth.token_storage_mode` is derived from the build mode: production keeps the access
  token in memory only, development falls back to `sessionStorage`
  (`shared/auth/tokenStore.ts:52-64,127-128`). [proposal] Keep this as a build-mode derivation; do not
  turn it into an ENV toggle, because a mis-set flag would silently weaken credential storage.

---

## 2. Additional copied limits, enums, units and pagination found (no finding raised)

| Item | Location | Authority | Assessment |
| --- | --- | --- | --- |
| Batch filename length 255 | `managedBatchState.ts:43`, used `:103,133` | `src/mkobi/models/ingestion_batch.py:444` | DTO shape constraint, correctly mirrored; the probe confirms a 256-character name is refused with the same rule as the server. [observation] |
| Accepted extensions `csv`/`csv.gz` | `managedBatchState.ts:46-49`, `ui/FileDropzone.tsx:25,34-35,60-62` | `src/mkobi/models/enums.py` `FileExtensionEnum`; `ingestion_batch.py:449-454` | Enum is guarded by the parity test; the legacy dropzone's suffix check is a second, unguarded copy. [observation] |
| Batch lifecycle enums | `shared/types/enums.ts:306-345` | `src/mkobi/models/enums.py` | Guarded in both directions by `enums.test.ts:151-176`. [observation] |
| Dashboard name 3–100 and package name 3–100 | `formSchemas.ts:26-27,39`; `dashboardCreation.ts:25-26,63-64` | `src/mkobi/models/dashboard.py:138-141`; `src/mkobi/models/dashboard_package.py:74` | Correct values, three separate literals, no parity guard. [observation] |
| `MAX_SELECT_ALL_RESTARTS = 1`, `MAX_GENERATION_RETRIES = 1` | `managedDashboardApi.ts:764,96` | frontend-only retry policy | Internal UX policy, not a server copy. [observation] |
| 429 handling and `Retry-After` ceiling 30 s | `managedBatchObservationPolicy.ts:35-64` | client policy | See F10. [observation] |
| Data-grid page sizes 10/25/50 | `DashboardManagement.tsx:353`; `LogViewer.tsx:138` | frontend presentation | Client-side paging over a full response; not server policy. [observation] |
| `FILE_TOO_LARGE` also covers row/byte budgets | `package_batch.py:87-99` | server | See F3. [observation] |

---

## 3. Runtime capability loading: safe integration points and required behaviour

**Where a capability can enter without touching transport or replay semantics** [proposal, grounded in
observed seams]:

1. **Scope and lifetime already exist.** `useManagedBatchLane` creates one lane per
   `(actorId, sessionRevision, dashboardId)` and re-acquires it on any scope change
   (`frontend/src/features/dashboards/ui/managed/useManagedBatchLane.ts:67-102`). A capability read
   keyed by the same triple inherits lane ownership, session fencing and dashboard scoping for free.
2. **A registration seam already exists for shared reads.** `shared/auth/identity.ts:36-43`
   (`registerIdentityLoader`) plus a revision-scoped query key is exactly the pattern a
   `capabilities` loader should copy; it keeps `shared/` free of `features/` imports (enforced by
   `shared/__tests__/layering.test.ts:57-72`).
3. **The pure functions already take their inputs as parameters** — except the limit itself.
   `draftMembersFromFiles(dashboardId, files, clock)` and `isDraftReadyToStart(members)` are pure and
   side-effect free (`managedBatchState.ts:191-223`), so adding an explicit policy argument is a local
   change with no controller or UI rewrite.
4. **The controller already accepts injected ports** (`ManagedBatchControllerPorts`,
   `useManagedBatchController.ts:129-156`) including an injected clock, timers, API port and timeouts.
   An injected `capabilities: () => BatchCapabilities | null` fits the same shape and keeps every test
   hermetic.
5. **A read-only channel exists.** `BatchStatus.observation_window_seconds` proves a nullable policy
   field on an authenticated dashboard-scoped response is acceptable; the capability can ride the same
   authorization pattern rather than a new service.

**Required behaviour** [proposal]:

- **Missing / invalid capability:** the Start control must state that the limit is unknown and must not
  display a number as if the server agreed. Do not default to 64 silently (plan 79 §"Backend-to-client
  boundary" 3). The draft may still be built; the server remains authoritative.
- **Stale capability after a dashboard or account change:** the read is keyed by
  `(actorId, sessionRevision, dashboardId)`, so a change invalidates it; the lane is re-created and the
  draft is not carried across (`useManagedBatchLane.ts:71-82` deliberately captures callbacks per
  scope).
- **Lowered limit while a draft is open:** re-evaluate the pure predicate; if the draft now exceeds the
  limit, block Start and say which entries exceed it (the refusal already carries one-based entries,
  `managedBatchState.ts:72-78`) — never silently drop files.
- **Lowered limit after a batch was accepted:** do not touch the accepted batch. The admitted inventory
  is bound once and then immutable (`resolveBatchInventory`, `managedBatchState.ts:280-311`), observation
  is read-only, and the client must keep polling a batch the server already admitted even if the new
  ceiling is lower. This preserves "admission policy changes apply to new admissions".
- **Mutation single-send / no-replay:** the capability read must be a `GET` (or a read of the existing
  status payload), must never be dispatched from inside an admission, and must never trigger a retry of
  a create/PUT/finalize/load/cancel/clear. The existing rules already forbid replay
  (`useManagedBatchController.ts:1668-1673`, `ingestionBatchApi.ts:15-21,138-142`), so a capability
  read must not opt into `skipAuthRefresh: false` on a write path or reuse the observation loop's
  backoff for a write.
- **Do not rebuild assets per policy change:** the value is read at runtime per scope; a changed
  operator setting must not require `npm run build`.
- **Do not assume 64 when the server value is unknown** — see the first bullet.

**What must not change:** the authenticated HTTP transport (`axiosInstance` + `dispatch` +
`authSessionRevision` fencing), the definite-refusal vs uncertain-write distinction
(`useManagedBatchController.ts:1896-1914`), and the write-intent sentinel that makes an unknown write
observable instead of replayable (`managedBatchPersistence.ts`, `useManagedBatchController.ts:1409-1476`).

---

## 4. Generated types, response validation and drift detection as three separate concerns

- **Static shapes (generated TypeScript).** [observation] Hand-maintained types are the only contract
  today. [proposal] The smallest generated boundary that preserves the current transport is a single
  generated module of *type declarations only* for the ingestion contracts already mirrored by hand —
  `BatchInput`, `BatchCreateRequest`, `BatchLoadRequest`, `BatchStatus`, `BatchMemberStatus`,
  `BatchFailure`, `BatchPublicationResult`, `BlankNumericCellDiagnostics`, `DashboardPackageDataState`,
  `BatchClearResult` — plus the enums already mirrored in `shared/types/enums.ts`. Everything else
  (dashboard detail, aggregated data, admin models) stays manual until it is separately approved.
  Generation reads the backend OpenAPI document at build/CI time; it must not introduce a client
  library, an interceptor or a second transport.
- **Runtime values.** [observation] Generated types describe shapes and cannot carry a deployment
  policy either way: there is no separate scalar `max_members` property in the schema; the published
  request contract bounds the array instead, `members: tuple[BatchInput, ...] = Field(min_length=1,
  max_length=64)` (`src/mkobi/models/ingestion_batch.py:459`), which surfaces as
  `members: {maxItems: 64}`. A generated type therefore freezes today's ceiling as a static shape
  constraint whether the deployment accepts 64 or 500 (the same surface 211 records in F17). [proposal]
  Keep runtime policy in the capability response and keep the generated module free of numbers.
- **Response validation.** [observation] Nothing validates a success payload today (F13). [proposal] Do
  not add blanket runtime validation as part of this work; add it only where a wrong value would be
  acted on — the capability fields (already partly done defensively in
  `managedBatchObservationPolicy.ts:106-112`) and the batch inventory binding, which is already
  validated structurally (`resolveBatchInventory`, `managedBatchState.ts:280-311`).
- **Drift detection.** [observation] The enum parity test is the only existing guard. [proposal] Add
  two scoped guards of the same shape, not a numeric-literal ban:
  1. a regeneration/diff check for the generated type module (byte-identical output or fail);
  2. a targeted source-parsing test that asserts the live numeric mirrors named in F4, F6 and F8
     against their Python owners, with an explicit allow-list for the intentional oracle restatements
     in F12.

---

## 4a. Design tokens and chart/export geometry examined (no finding raised)

[observation] The presentation layer carries many numeric literals, and none of them is a server policy
copy. They were inspected and left alone, as the task requires:

| Area | Representative evidence | Why it is not a finding |
| --- | --- | --- |
| Chart palettes | `managedChartPalette.ts:7-115` (five palettes, default `D`, versioned storage key `:10`) | design tokens, no server counterpart |
| Chart geometry | `managedChartV2Figure.ts` (44 numeric constants: gutters, bands, legend packing), `managedScatterLabels.ts:135-208` (label candidate/comparison/attempt limits), `managedChartConversion.ts:58` (`MANAGED_CHART_HEIGHT = 320`) | measured presentation constants; changing them is a visual decision |
| PDF/export typography | `managedExportGeometryPolicy.ts:87,90,93` (pair-slot ratio 0.559, 9 pt label floor, px→pt 0.75), `managedDashboardPdfPlan.ts:70,102,116` | measured print geometry |
| Export admission ceilings | `managedExportGeometryPolicy.ts:57-69` (11 values: image/job pixels, encoded bytes, PDF bytes, page count, metadata, working buffer) | browser memory and artifact safety bounds owned by the client, not by deployment policy |
| Chart action concurrency | `useManagedChartPngAction.ts:68,71` (960×540 viewport, 12 renderers) | advisory mount bound |
| Table paging | `DashboardManagement.tsx:353`, `LogViewer.tsx:138` (10/25/50) | client-side paging over a full response |
| Theme | `app/providers.tsx:19-23` (MUI light theme, default palette) | framework defaults |
| Tooling | `scripts/*.mjs` (`TOOL_TIMEOUT_MS = 60_000`, `TOOL_MAX_OUTPUT_BYTES = 16 MiB`, exit codes) | developer tooling, not shipped behaviour |

[proposal] If an inventory-generation mechanism is introduced later, these belong in the inventory as
`design_token` / `internal_constant` rows (they already are) and must never be promoted to ENV settings.

Two inventory rows carry a *bundle* rather than a scalar: `ui.export.managed_export_limits` and
`ui.build.coverage_thresholds` each pack several distinct numbers into one `default` cell (the export
ceilings; the four coverage floors). [observation] They are deliberately kept as single rows — the
numbers only make sense together — and are typed `bundle` with `unit` `mixed` so no consumer mistakes
the cell for one scalar with one unit; the individual members are listed in `default`.

---

## 5. Recommended CI checks and override-based integration tests

All are read-only additions to the existing gate (`Makefile.ps1` `check` = lint + typecheck + fe-lint +
fe-test + migration-check; there is no hosted CI in this repository). [observation]

| Check | Shape | Catches |
| --- | --- | --- |
| Enum parity (exists) | `shared/types/__tests__/enums.test.ts` | vocabulary drift |
| Numeric mirror parity (new) | one test file reading `src/mkobi/models/dashboard_query.py`, `dashboard.py`, `dashboard_package.py`, `dashboard_package_catalog.py`, `config.py` and asserting the exported TS constants | F4, F6, F8 |
| Copy guard (new) | assert `uploadErrorMessages[FILE_TOO_LARGE]` contains no digit+unit limit, and that no `*.tsx`/`*.ts` outside `shared/types` declares a member ceiling literal | F1, F3 |
| Generated-type diff (new) | regenerate and `git diff --exit-code` on the generated module | shape drift |
| Capability integration (new) | drive the controller with an injected capability: 500 accepted, 501 refused with an actionable refusal; 45 s window stops dispatch at 45 s; missing capability blocks Start with a stated reason; a lowered capability does not disturb an accepted batch; no second mutation after a capability refresh | F1, F2, §3 |
| Transport policy (new) | assert every `axiosInstance` call site has a finite timeout or an allow-listed exception | F9 |

The parity and copy guards run offline in the existing vitest lane; the capability cases need only
injected ports (the controller already supports them) and no backend; the generated-type diff needs the
generation step to exist first. [proposal]

---

## 6. Coverage, exclusions and limits of this audit

- **Coverage:** 254/254 tracked `frontend/` paths have a ledger row; the path set matches
  `git ls-files frontend` exactly. 65 files carry at least one concept id; 183 are reviewed and carry
  none (presentation components, tests that assert component behaviour, hand-written module
  declarations, the app shell, test fixtures).
- **Exclusions (6):** `frontend/package-lock.json` → `lockfile`; `frontend/public/favicon.svg`,
  `frontend/public/icons.svg`, `frontend/src/assets/hero.png`, `frontend/src/assets/react.svg`,
  `frontend/src/assets/vite.svg` → `binary`.
- **Generated files:** [observation] none found. `git grep -il "auto-generated|generated by|do not edit|@generated" -- frontend`
  returns nothing, and the four `.d.ts` files are hand-written narrow module declarations
  (`pdfmake.d.ts`, `plotly-dist.d.ts`, `react-plotly.d.ts`, `inspection/nodeBuiltins.d.ts`). Verified
  rather than assumed, as required.
- **Vendored code:** [observation] none tracked; `plotly.js-dist-min` and every other dependency live in
  untracked `node_modules`.
- **Read-only probes executed (offline, synthetic input only):** five cases against the real modules —
  `MAX_BATCH_MEMBERS`/`MAX_BATCH_FILENAME_LENGTH`/`ADMISSION_LIMITS`/`OBSERVATION_LIMITS` values;
  `isDraftReadyToStart` at 0/1/64/65/500; `draftMembersFromFiles` at 64 (accepted) and 65 (refused,
  `reason: 'count'`, message `Choose between 1 and 64 files.`); a 256-character filename (refused,
  `reason: 'name'`); `advertisedWindowMs` at absent/null/0/2400/2700/999999. All passed; scratch lives
  in `.ai/tmp/212/`. The existing focused lane also ran green:
  `src/features/upload/model/__tests__/managedBatchState.test.ts` (64 tests).
- **Not measured (honest gaps):** [unmeasured] every server-side effective deployment value (member
  ceiling, admission window, byte ceilings, nginx body size); the real behaviour of an operator-raised
  ceiling end to end; whether any deployed bundle predates these constants; real 500-member timing and
  resource behaviour (explicitly a separate performance decision).
- **Blocked / dependent premises:** none blocked. F1's end-to-end resolution depends on 211
  (`BatchCreateRequest` `max_length=64`) and 213 (ORM `BETWEEN 1 AND 64`, migration, Compose/overlay
  projection); this report cites those layers but does not audit them.

---

## 7. Concept id alignment (for 211 / 213 consolidation)

**Reused verbatim from 211's namespace.** 211's inventory was delivered while this audit was running
and is the namespace authority, so its ids are used unchanged: `ingestion.batch.max_members`,
`ingestion.admission.timeout_seconds`, `ingestion.member.max_compressed_bytes`,
`ingestion.batch.max_total_compressed_bytes`, `ingestion.batch.max_aggregate_rows`,
`ingestion.batch.max_intermediate_bytes`, `ingestion.status.observation_settlement_allowance_seconds`,
`ingestion.status.observation_window_seconds`, `ingestion.member.filename_max_length`,
`ingestion.diagnostics.max_columns`, `ingestion.diagnostics.max_samples`,
`ingestion.diagnostics.header_max_length`, `api.query.chart_ids.max`,
`api.query.option_controls.max`, `api.query.selection.max_values`, `api.query.value_max_length`,
`api.query.request.max_bytes`, `api.query.option_page.limit`, `api.catalog.page_limit`,
`auth.password.max_length_bytes`, `auth.upload.rate_limit`.

**Naming discrepancy to record.** [observation] Task 212's brief listed the expected shared ids
`ingestion.admission.window_seconds` and `ingestion.request.max_body_bytes`. 211 actually coined
`ingestion.admission.timeout_seconds` and has no `ingestion.request.max_body_bytes` (the request-body
ceiling is the deployment edge's `NGINX_CLIENT_MAX_BODY_SIZE`, 213's scope). This report follows 211
where an id exists and keeps `ingestion.request.max_body_bytes` only as a placeholder row explicitly
marked as unconfirmed.

**Coined here — shared concepts with no id in 211's inventory** (must be confirmed or replaced at
consolidation):

| Coined id | Why it is shared |
| --- | --- |
| `api.contract.dashboard_name_length`, `api.contract.dashboard_description_max_length`, `api.contract.dashboard_package_name_length` | server DTO bounds mirrored in two frontend schemas (F6); 211 did not inventory dashboard DTO bounds |
| `auth.password.min_length`, `auth.password.character_classes` | server validator rules partly mirrored (F7); 211 has `auth.password.min_admin_length` and `auth.password.max_length_bytes` but not the user-facing minimum or class rules |
| `ingestion.request.max_body_bytes` | placeholder for the edge body ceiling (F-section 2 table); deployment-owned, confirm with 213 |

**Frontend-owned ids** (this audit is the authority; `ui.*`): `ui.batch.admission_budget_ms`,
`ui.batch.copy.member_limit_sentence`, `ui.batch.observation.*` (12), `ui.batch.command.*` (2),
`ui.transport.*` (8), `ui.upload.error_message.max_file_size`, `ui.export.*` (4), `ui.design.*` (3),
`ui.build.*` (3), `ui.cache.*` (2), `ui.debounce.*` (2), `ui.persistence.*` (2),
`ui.pagination.data_grid_page_size`, `ui.inspection.input_ceilings`, `ui.auth.token_storage_mode`.
Full metadata for all 70 concepts is in the inventory CSV.

Seven inventory rows are deliberately cited by no ledger row because they are server-owned and have no
frontend definition: `ingestion.admission.timeout_seconds`, `ingestion.batch.max_total_compressed_bytes`,
`ingestion.batch.max_aggregate_rows`, `ingestion.batch.max_intermediate_bytes`,
`ingestion.status.observation_settlement_allowance_seconds`, `auth.password.max_length_bytes`,
`ingestion.request.max_body_bytes`. They are present so the consolidation can see the frontend's
dependency edges without inventing a client copy.

---

## 8. Reproduction

```
git rev-parse HEAD                          # 018298216f4f6ae0d8c04792b182c47ae0e5b5ce
git ls-files frontend | wc -l               # 254
git grep -n "MAX_BATCH_MEMBERS\|maxMembers" -- frontend
git grep -n "memberUploadMs\|ADMISSION_LIMITS\.\|budgetMs" -- frontend
git grep -n "100 MB" -- frontend
git grep -n "MAX_CHART_IDS\|MAX_OPTION_CONTROLS\|MAX_REQUEST_BYTES" -- frontend
git grep -l -i -E "auto-generated|autogenerated|generated by|do not edit|@generated" -- frontend   # none
cd frontend && npx vitest run --config ../.ai/tmp/212/probe.vitest.config.ts --reporter=verbose       # 5 probe cases
cd frontend && npm run test -- --coverage.enabled=false src/features/upload/model/__tests__/managedBatchState.test.ts
```

Nothing outside `.ai/research/configuration/` and `.ai/tmp/212/` was created; no tracked file was
modified, staged, reverted or committed; no browser, container, database or live backend was used.
