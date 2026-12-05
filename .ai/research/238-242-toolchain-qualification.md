# Toolchain qualification record — tasks 237, 239, 241, 242, 243

**Purpose.** Durable, committed record of the versions, digests, qualification
outcomes and rollback coordinates established for the batch's toolchain tasks.
The raw artefacts (logs, chart dumps, comparison scripts, container receipts)
remain in the git-ignored `.ai/tmp/` tree (`.gitignore` excludes it), so this
file carries the conclusions. Task 240's PostgreSQL 19 record lives in
`docs/10-deployment/deployment.md`.

**Labels.**
- **Measured** — read directly from the registry, image, lock file or a running
  container during qualification (reproducible with the recorded command).
- **Observed** — read from a live worker/broker/browser run.
- **Recorded** — transcribed from the named evidence artefact; not re-measured
  while writing this file.

| Task | Commit | Status |
| --- | --- | --- |
| 237 Node 24 LTS builder | `c923065c` | Accepted; the missing amd64/rollback evidence is recorded here (validator F-6). |
| 239 Polars 2.2 | `be411800` | Accepted with retirement; the task file was redefined inside the move (validator F-3). |
| 241 RQ 3 | `dbed9055` | Accepted. |
| 242 Redis 8.2 | `f5ca28a1` + `a7e94a7f` | Accepted; the close-out correction scoped the pin to development. |
| 243 Plotly 4 | `5f91b614` | Accepted; PDF half unverified (D-A). |

---

## 237 — Node 24 LTS frontend builder and dev image

| Fact | Value | Type |
| --- | --- | --- |
| Image | `node:24-alpine` | Measured |
| Index digest | `sha256:c20202e30389495313c0525dea9595a486ff2b09dda6bdf40bf95706e2498a54` | Measured (matches `docker/Dockerfile:16` and `docker/Dockerfile.frontend.dev:12`) |
| amd64 manifest | `sha256:799beaca4211c16c8f7f2694f74cb730473e3eb1828521ffbd3cc618d3db7b22` | Measured (registry, validator F-6) |
| Runtime | `node v24.23.0`; `npm 11.21.3` | Observed (inside the pinned image) |
| Root `package-lock.json` SHA-256 | `2C482E17E07FB3234DDE3ABF37D4B4F639ABA26AAC0AA0885D78EFF1A99B7762` | Measured; unchanged by 237 |
| Frontend `package-lock.json` SHA-256 | `799059991C5730DAEB7A4EC84CA5DA3CC132AD137D3DAA278AF2F0FA052C3583` | Measured at 237 (CRLF checkout; unchanged by 237). Task 243 later rewrote this lock; the current worktree hash is `FD012CB5EE5BA1AE4BD1EF2A5ACBED2F4D77503D5AFF4D4AA1FF0B4814595BA1`. |

**Rollback coordinate (prior builder + prior artefacts):**
- prior builder line: `node:20-alpine@sha256:fb4cd12c85ee03686f6af5362a0b0d56d50c58a04632e6c0fb8363f609372293` (Measured from `c923065c^:docker/Dockerfile`);
- prior built artefacts: `mkobi-frontend:latest` = `sha256:d1c2cb25cf285ff86ae68c0511207289afdb7576bbab44df4e3de09f934f4ae6`, `mkobi/nginx:local` = `sha256:adc35767432a01cfadd5d0587acb557532f0c30c90ca5a5799c693ab4c4fddc4` (Measured with `docker image inspect`).

**Note.** The pin is a fresh index resolution (tag last pushed 2026-12-04), not
the stale `a9de004a…` figure the audit had read; the validator verified the
index digest against the registry.

---

## 239 — Polars 2.2 qualification (retirement path)

| Fact | Value | Type |
| --- | --- | --- |
| Installed / lock | `polars 1.41.2` (`uv.lock`) | Measured |
| Candidate | `polars 2.2.0` | Recorded (207/239 evidence) |
| Verdict | **pinnable** — both arms reproduce equal results | Recorded |
| Arm result | Both arms reproduce equal results: identical 571,683 aggregate rows; max relative difference ≤ 5.7e-16 | Recorded (`validate-batch` re-run / `.ai/tmp/239-evidence`) |
| Input `_18` SHA-256 | `5BF0F7C377767C1D4982412C07899DBBB9A95872A7F28C03F353B2199C63D5F2` | Measured over the Theiss inventory |
| Input `_19` SHA-256 | `38ADD8E083EB27E6B4A77E069FD6244BA137847834C9552C1FE93945F32C426A` | Measured over the Theiss inventory |
| Lock at stock | `polars 1.41.2`, unchanged by 239 | Measured |

**Outcome.** The accepted implementation retired the unused loader dtype
conversion (`be411800`). The task file was redefined inside the move (`R052`,
validator F-3) — a record-keeping issue, not a code defect. The raw two-arm
artefacts stay in `.ai/tmp/239-evidence`.

---

## 241 — RQ 3 (2.9.1 → 3.0.1)

| Fact | Value | Type |
| --- | --- | --- |
| Lock move | `rq 2.9.1 → 3.0.1`; exactly one package block (version, sdist, wheel); 3 insertions / 3 deletions | Measured |
| Transitives | `croniter 6.2.2`, `redis-py 8.0.0`, `click 8.4.1` — unchanged | Measured |
| Worker liveness | `rq:workers`, `last_heartbeat`, `DEFAULT_WORKER_TTL = 420` → 480 s ceiling | Measured |

**Real broker receipts (owned project, Redis 7.4):**
- **Registration:** `rq:workers` member; hash `version=3.0.1`, `state=idle`,
  `last_heartbeat` fresh; healthcheck exit 0. (**Observed**)
- **Delivery:** candidate producer `enqueue_job(time.sleep, 2)` → `finished`.
  (**Observed**)
- **Duplicate:** `ensure_batch_delivery` twice → `pending`/`pending` and queue
  1 → 1; direct `unique=True` enqueue → `DuplicateJobError`. (**Observed**)
- **Timeout:** `job_timeout=3` on a 600 s sleep → `failed`,
  `JobTimeoutException`. (**Observed**)
- **Abandoned-job recovery:** worker killed mid-job → `rq:wip` +
  `rq:execution:*`; on restart the job settled `failed` with
  `AbandonedJobError`. (**Observed**)

**Status contract.** `RATE_LIMITED` and `READY_TO_ENQUEUE` normalize to
`PENDING`; an unknown state still raises `FILE_PROCESSING_ERROR`; identity
mismatch still raises `INVALID_TRANSITION`; `NoSuchJobError` is still the only
`MISSING` (Measured in `core/task_queue.py` and the focused tests).

---

## 242 — Redis 8.2 (dev-only after the close-out correction)

| Fact | Value | Type |
| --- | --- | --- |
| Image | `redis:8.2-alpine` | Measured |
| Index digest | `sha256:7bf99e749e708a74bdd2834487531700d2a5d60c0898bcafcdee48a5e7ad5571` | Measured |
| amd64 manifest | `sha256:eb6bc52cd87093a2f3bf5eeb612db2b68852a81cb5cdb6a8d01afb23212e87a9` | Measured |
| Image version | `REDIS_VERSION=8.2.12` | Measured |
| Line | 8.2 is the **Extended** line (GA, EOL 2030-09-01); not the newest 8.x | Recorded (redis.io version management) |

**Selection after the correction.** The 8.2 pin lives **only** in the dev
override (`docker/docker-compose.override.yml`) and the standalone test compose
(`docker/docker-compose.test.yml`). The base `docker/docker-compose.yml` — the
production deployment — keeps `redis:7.4-alpine@sha256:858f009f9709ce576febc734aa78b8f6d624b82571f9ddb6bda4377c833b3499`
on `redis_data`. Resolved-config proof: dev → 8.2 on `redis8_data`; production
(`--profile production`) → 7.4 on `redis_data` (Measured).

**Dev qualification.** Fresh `redis8_data` (`mkobi_redis8_data`) at `/data`;
`redis_version=8.2.12`; app `/health` 200; worker registered `version=3.0.1`;
a new job finished. (**Observed**)

**Licence (distribution note).** Redis Open Source 8 and later is tri-licensed
under **RSALv2 / SSPLv1 / AGPLv3**; the official image advertises no licence
label and bundles no licence file, and AGPLv3 is the only OSI-approved option.
The choice is a product/compliance decision. (**Recorded**)

**Rollback to 7.4.** The base already pins 7.4 for production. To roll the dev
broker back, remove the override's `redis` block on an empty broker, remove the
`redis` container and the dev `redis8_data` volume, and recreate. The prior
7.4.11 image was started on a fresh volume and verified (`PING`, and a marker
surviving a restart). (**Observed**)

---

## 243 — Plotly v4 runtime family

| Fact | Value | Type |
| --- | --- | --- |
| `plotly.js` | 4.3.1 | Measured (`frontend/package.json`) |
| `plotly.js-dist-min` | 4.3.1 | Measured |
| `react-plotly.js` | 4.1.0 (peer `plotly.js >=3.0.0`) | Measured |
| `@types/plotly.js` | removed (no v4; the runtime ships its own types) | Measured |
| Frontend lock | `lockfileVersion: 2`, unchanged format | Measured |
| Browser comparison | **0 diffs** across 2,695 managed numbers | Recorded (`compare_browser.py`, validator re-run) |

**Caveats.**
- **PNG:** the export produced the same image in the browser fixture; the PNG
  bytes were not archived, so byte-identity is not independently evidenced
  (validator F-7).
- **PDF:** **not verified**. D-A is a pre-existing app-orchestration defect;
  the baseline PDF path issued zero `toImage` calls (`baseline-pdf-calls.json`
  is `[]`), so the refusal predates the v4 upgrade. (**Recorded**)

---

**Artefact locations.** Raw logs, chart dumps and comparison scripts for
237/239/243 remain under the git-ignored `.ai/tmp/` tree (`237-evidence/`,
`239-evidence/`, `243-evidence/`); the 241/242 broker receipts were captured in
the session run logs and are restated above. The committed conclusions are this
file plus the task/commit records.
