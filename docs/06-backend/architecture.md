---
id: backend-architecture
domain: backend
tags:
  - clean-architecture
  - layers
  - service-layer
  - repository
  - startup-lifecycle
  - stateless-design
  - transactions
  - concurrency
related:
  - configuration
  - logging
  - testing
  - data-flow
  - system-overview
---

# Backend Architecture

Configuration changes follow the approved [project-wide configuration standard](configuration-management-standard.md).
The approved implementation tasks track delivery of enforcement.

## Overview

The backend follows **Clean Architecture** principles with a strict layered design. FastAPI serves as the HTTP layer, delegating all business logic to the service layer, which in turn coordinates data access through repositories.

```
Browser (React SPA)
       ↓ HTTPS/JSON
FastAPI (REST API)
       ↓
Service Layer
       ↓
Repository Layer
       ↓
PostgreSQL
```

## Key Principles

1. **All business logic resides in the service layer** — API route handlers contain no business logic.
2. **React is UI-only** — the frontend contains no business logic, only presentation state.
3. **Access control is enforced on every request** — the backend validates permissions for every API call.
4. **No overengineering** — proven libraries are used directly without unnecessary abstraction layers.
5. **Internationalization** — Full Cyrillic and Latin character support through UTF-8 encoding. The standard user-facing date format is `dd/mm/yyyy`.
6. **Profile first** — capacity work is admitted only on a measurement of both publication paths with the environment's interference measured; a component span evidences that work was removed, never that a phase improved. See [`PERF-R7`](../00-overview/decision-register.md#capacity-and-admission).
7. **One source for every contract** — a contract defined by a model has one definition and one validation path into storage; the boundary validates through it, and no performance change may fork it. See [`PERF-R6`](../00-overview/decision-register.md#performance-and-single-pass-processing) and the section below.
8. **No unnecessary computation** — a transformation runs once per input, and work whose result cannot be read is not performed; where unreachability can be proved, that proof replaces a timing. See [`PERF-R1`](../00-overview/decision-register.md#performance-and-single-pass-processing) and [`PERF-R6`](../00-overview/decision-register.md#performance-and-single-pass-processing).
9. **No compensation by resources** — a performance finding is answered by removing the redundancy, never by more CPU, memory, replicas, timeouts, caps or budgets. See [`PERF-R3`](../00-overview/decision-register.md#performance-and-single-pass-processing).
10. **Evidence and provenance** — every number states its method, conditions and scope; a diagnostic is labelled and never presented as a production measurement; a corrected figure is reported beside the measured one, never instead of it. See [`PERF-R8`](../00-overview/decision-register.md#performance-and-single-pass-processing).

## Layer Responsibilities

### API Layer (`src/mkobi/api/`)

- Defines HTTP routes and request/response models
- Handles JWT authentication via dependencies
- Validates input using Pydantic models
- Delegates to service layer for all business logic
- Enforces role-based access control at route level

**Dependency direction:** API → Service → Repository

**Accepted debt — the API layer names repository classes.** The remaining route
modules `api/routes/admin.py` and `api/routes/auth.py` import
`mkobi.db.repositories.*` for request-bound transaction dependencies, and
`api/deps.py` carries overlapping classes under its existing `TYPE_CHECKING`
block. The route modules removed with the Generic dashboard paths
(`dashboards_filters.py`, `dashboards_graphs.py`, `data.py`) are no longer
present, so their repository imports are gone. **No new runtime coupling was
created.** Each remaining route already received a concrete repository from its
`Depends` provider and already called methods on it; the provider's return type
was `Any`, so the edge existed and was merely invisible to the type checker.
What the change altered is **compile-time visibility, not runtime coupling**.
The route-module imports are runtime rather than `TYPE_CHECKING`-only because
FastAPI evaluates every `Depends` parameter annotation at function-definition
time and those modules do not declare `from __future__ import annotations`; a
guarded import would raise `NameError` at application startup, which the type
checker reports nothing about. `api/deps.py` does declare the future import
and keeps its imports guarded. Clearing this debt therefore means introducing
repository interfaces or relocating the factories — restructuring decisions
this section records rather than makes.

### Service Layer (`src/mkobi/services/`)

- Contains all business logic
- Orchestrates data access through repositories
- Handles the managed processing pipeline (ingestion batch → parse → transform → aggregate → save)
- Manages authentication, authorization, and rate limiting
- Coordinates background task processing

### Repository Layer (`src/mkobi/db/repositories/`)

- Provides data access abstraction over SQLAlchemy models
- Each repository corresponds to a domain entity
- Uses async SQLAlchemy 2.0 sessions
- No raw SQL — all queries through SQLAlchemy ORM/Core parameterized queries

### Data Layer (`src/mkobi/data/`)

- CSV/CSV.gz file parsing using **Polars** (pandas is forbidden)
- Data transformation according to dashboard processing configurations
- Aggregation (groupby, YoY, shares, custom metrics)
- Formula parser for custom metric expressions

#### Single-pass transformation and derived completeness (PERF-R1, PERF-R2)

Two rules bind the processing pipeline for **every dashboard template, existing and future**:
the managed Theiss package and any future packaged template alike. They are stated
normatively here and argued in the register; this subsection states what a template must do, not
why the alternative was rejected.

- **D1 — one canonical transformation per member (`PERF-R1`).** A member's canonical
  transformation executes **exactly once per upload member**, and the materialised result is
  reused by every aggregate reduction that follows. A per-graph re-execution, including a lazy
  plan collected once per graph, is not a permitted strategy. The escape hatch is memory, not
  repetition: where the whole-member frame cannot fit the worker's memory ceiling, bounded-memory
  chunked processing with incremental reduction is the permitted alternative, and the choice must
  be deliberate and measured. A reduction may still be computed once per graph — the rule governs
  the transformation, not the number of reductions.
- **D2 — derived completeness (`PERF-R2`).** A chart's completeness is derived from the
  reduction's own result wherever exact equivalence can be proven, instead of re-processing the
  same population in a second statement. Exactness is the gate: `observed_facts ==
  applicable_facts`, `measured_facts`, `missing_dimension_facts`, the distinction between a
  source-absent fact and a system-imposed omission, and a truthful `output_limit` must all be
  preserved. **One** bounded refusal-path query remains allowed; a second statement elsewhere
  needs its equivalence argued, not assumed.
- **Supporting rules.** No redundant scan, query or validation survives where correctness is
  preserved, and inefficiency is never compensated by more CPU, memory, timeouts, caps or
  budgets (`PERF-R3`). Performance work may not trade accuracy, completeness, atomicity,
  idempotency or product behaviour for speed.

The rulings, their rejected alternatives and their consequences are the rows `PERF-R1` to
`PERF-R3` of [the decision register](../00-overview/decision-register.md#performance-and-single-pass-processing);
the milestone that proves them, its scope over ingestion and publication (T1) and dashboard
retrieval (T2), and its acceptance conditions are [the PERF track](../roadmap/r-05-dashboard-performance.md#perf-01).
What the pipeline writes, the managed overlap contract and the served response shapes remain
owned by [the processing API](../03-processing/processing-api.md#aggregation-architecture),
[data flow](../00-overview/data-flow.md#aggregation-architecture) and
[the managed package-query API](../02-dashboards/dashboards-managed-query-api.md).

**Current conformance is not assumed.** The shipped code is where the rules are checked, so this
paragraph states what it does rather than what it intends. Preparation materialises each member's
canonical frame once and hands that one frame to every stored graph's reduction, so the
projection, casts, eligibility filter and derived fields are paid once per member; a second
execution of that step is the D1 defect, wherever it appears. The admitted row ceiling is
compared with what the batch will publish — the merged rows it stores — while member parts are
accounted as intermediate work bounded by the intermediate budget, and the stored-row probe that
merges an additive key is skipped for a graph that provably held no stored rows when the
publication transaction began, while a populated graph still probes and still merges. Retrieval
executes each managed chart reduction once and carries its exact total in that same execution, and
derives the chart's completeness from the result it already holds: the annual and weekly family
sums the source facts of its own buckets; the comparable-YTD family carries its window's census as
full-relation window aggregates beside its exact count and observed bounds, so complete and
refused charts state the same pre-count coverage in that one statement; and the segment family —
every profile chart, G05-G10 — takes its scope total and its missing-dimension count from one
segment reduction that retains the null-segment row, so the scope's rows partition into rendered
segments plus that row — and the retained row is excluded from every group window, where it could
otherwise reach a segment list, a group total, a share denominator or a group's coverage. A
profile chart that rendered no segment (an empty window or a whole scope of null segments) uses
the bounded census fallback rather than a second reduction. The entity scatter's reduction is
single-execution as well: its page, its exact drawable count and the whole-scope market tuple its
centres are derived from are window totals of one statement, so the centres never move with the
selection and a refusal still states its coverage pair from the execution that refused it. The
scatter's retained `scope_census` is a different claim — it answers `store_covered`, not how many
rows the reduction read — and it is not a second execution of the reduction.

**Every retained population statement, with its reason.** The read-path condition permits a chart
to keep its own population statement only where exact derivation cannot be proven, and requires
that reason to be stated. The comparable-YTD and profile families retain none: G03's census
projections ride its one totals reduction as full-relation window aggregates, and every profile
chart (G05-G10) derives its scope total and missing-dimension count from the segment reduction,
falling back to the bounded `scope_census` only when no segment rendered. The census and
missing-dimension helpers that lost their last caller (`comparable_ytd_census`,
`_missing_segment_facts`, `group_missing_dimension_facts`,
`group_missing_dimension_facts_by_year`, `_census_coverage`, `scope_census_with_missing`) are
removed rather than kept as an unused statement surface. The statements that remain are:

- **G11 — `scope_census`.** Retained for `store_covered` alone: the coverage state G11 reports is
  **scope-local**, while the bounded `_graph_is_covered` witness is **graph-wide**, so that probe
  would answer a different question. This is a claim about the coverage state, not about the
  reduction: the entity scatter's reduction is single-execution and carries its page, its exact
  drawable count and the whole-scope market tuple in one statement, so the census is not a second
  execution of it.
- **The scatter family — `scatter_window_census`.** Its windowed reduction returns positions, not
  facts, so no derivation exists. The family is not reachable by the shipped package today; it is
  listed so the reason is on record before a template reaches it.

**The permitted refusal-path query is not one of those statements.** The single bounded
`_graph_is_covered` probe answers whether a store carries coverage at all when the chart's own
scope folded no row — an empty window over a covered store, or a scope with no stored row. No
bucket can answer it: with no row there is nothing to say whether coverage exists, and "covered
store, empty window" would otherwise collapse into "no rows at all". It is an existence read, not
a population statement — the one bounded refusal-path query the rule allows. Treating it as an
exception invents one; treating an unproven derivation as this probe excuses one.

**Cross-template disposition.** Only `theiss` ships as a package — the reference implementation of
a template — with one processor per version over identical declarative resources, both consumed by
the same generic managed pipeline. The D1 violation therefore belonged to that generic pipeline,
not to a template: it re-executed each member's canonical plan once per stored graph, and a claim
of the form "theiss re-runs the transform" names the site imprecisely. D2 is a property of the
managed read path; the retired legacy generic upload path was D1-compliant — one materialised
frame, one transformation pipeline applied to it, one group-by per graph — and had no census
concept at all, so D2 did not apply to it. Its own redundancy is different: it held every
aggregate record in memory before one set-based write, bounded by the legacy row caps. The
generic upload route is retired and not an HTTP/UI surface. The
delivered changes bind every template, because they sit in the shared pipeline and the shared read
path, and a new template is bound by the rule from its first upload
([Create Dashboard → Plan the processing path](../11-guides/create-dashboard.md#plan-the-processing-path)).

**Superseded history, kept on purpose.** At the registration of `PERF-01` the shipped managed
preparation built one lazy canonical plan per member and executed it once per stored graph, and
the managed read path computed a separate population census for some chart families. Both
statements were true of the code then and are false now. The shipped entity scatter executed its
reduction twice as well — a whole-scope summary aggregate followed by the filtered page — which
was also true then and is false now: `379` replaced the pair with one windowed statement, and the
paragraph above states the delivered behaviour and the separate `scope_census` claim that
remains. These statements stay here, attributed to `PERF-01`, because a page that rewrites its
own history cannot show the next template author what changed, and a reviewer cannot tell
whether the new statement was verified or merely edited.

What may be changed in this pipeline, and on what grounds, is the storage-boundary
rule: [One authoritative schema at the storage boundary](#one-authoritative-schema-at-the-storage-boundary-perf-r6)
(`PERF-R6`).

#### Loader Memory Ceiling and `.csv.gz` Expansion (`PRF-8`)

The CSV loader is **measured, not optimised**: it is a known scaling ceiling,
not a performance defect, and no code changed to record this. The figures below
are one Implementor measurement run with its conditions attached. They differ
from an earlier Phase-1 run (different synthetic data shape and host), so they
are recorded as the current delivery rather than reconciled with it.

**Measurement conditions.** 400,000 rows × 6 columns (`region`, `category`,
`year`, `revenue`, `units`, `margin`), synthetic. `.csv.gz` at gzip level 6.
Run as a **single isolated process**, never through the serving process, inside
a throwaway container enforcing a **512 MiB** memory limit (`--memory 512m
--memory-swap 512m`, network-disabled). The measured process is the production
`prod` image's `/app/.venv/bin/python`; peak RSS is `ru_maxrss` and current RSS
is `/proc/self/statm`. `lazy_threshold_mb` is the resolved default `10.0`, so a
decompressed file past 10 MB is built through the lazy query engine
(`_read_csv_via_scan`, i.e. `pl.scan_csv(...).collect()`) — the 10.73 MB CSV
measured here takes that branch.

| quantity, 400,000 rows × 6 cols | plain CSV | `.csv.gz` (level 6) |
| --- | --- | --- |
| on disk | 10.73 MB (11,253,908 B) | 2.72 MB (2,851,496 B) |
| `CSVLoader.load()` wall | 0.11–0.18 s | 0.08–0.12 s |
| RSS growth after load | ~53 MB | ~31 MB |
| peak RSS growth (load) | ~58 MB | ~42 MB |
| `df.estimated_size()` | 13.99 MB | 13.99 MB |
| **gzip ratio (on-disk)** | — | **3.95×** |
| **in-frame expansion (memory ÷ on-disk)** | **1.30×** | **5.14×** |
| **peak-RSS expansion (peak RSS ÷ on-disk)** | **5.15×** | **14.6–15.2×** |
| `group_by().agg()` wall | 0.02–0.06 s | 0.02–0.03 s |
| RSS growth *during* `group_by` | 19–23 MB | 0 MB (release path) |
| peak RSS total for the whole run | ~150 MB | ~192–195 MB |

**The two ceilings it is measured against.** The `rq-worker` container limit is
**512 MiB** (and 0.5 CPU); the `app` container limit is **1 GiB** (and 1.0
CPU). The measured peak for the `.csv.gz` form is **~192–195 MB**, i.e. roughly
**38 %** of the worker's 512 MiB ceiling and **~19 %** of the app's 1 GiB
ceiling. Both fit with headroom.

**The `.csv.gz` expansion is the number other phases consume.** A `.csv.gz` that
passes the compressed-size check expands **~5.1× in frame memory** and
**~14.6–15.2× in peak RSS** relative to its on-disk (compressed) size. The
compressed artefact is what sits on disk (the `app_data` budget), while the
expansion is **residency** that bounds the worker's memory ceiling, not the disk
budget.

**Naming defect, not this phase's.** `_read_csv_via_scan` materialises the whole
file (`collect()`), so the "lazy" name is misleading; that naming is phase 05's
`PB-12` / `D-05-O`, and `data/loaders/loader.py` is unmodified here.

### Core Layer (`src/mkobi/core/`)

- Security utilities (JWT creation/verification, password hashing via bcrypt)
- Permission checking logic
- Logging configuration (structured JSON logging)
- Redis client for rate limiting
- Background task submission (RQ, `core/task_queue.py`) — the only submission
  path; the in-process `asyncio.Queue` has been removed
- Redis-backed lease for the stale-processing reconciler (`core/reconciler_lease.py`)

### Models (`src/mkobi/models/`)

- Pydantic v2 models for request/response validation
- All constants and statuses defined as `StrEnum` (see `src/mkobi/models/enums.py`)

## One authoritative schema at the storage boundary (PERF-R6)

A business contract that is defined by a model has **one** authoritative definition and **one**
validation path into storage. The managed additive aggregate is that instance, and this section
states the contract, the two points that enforce it, the alternative that was rejected, and the
line between the two kinds of change a performance review may admit. The ruling, its rejected
alternative and its consequence are row
[`PERF-R6`](../00-overview/decision-register.md#performance-and-single-pass-processing) of the
decision register; what follows is the rule as it binds code.

### The contract

`__mkobi_coverage` is the instance. A managed aggregate's `metrics` is one JSONB document: the
measure values, plus that single reserved key carrying `eligible_facts`, one `MeasureObservation`
per measure with its `observed` count, and one `PairObservation` per raw/standard pair with its
`joint_observed` count and its two sums. `AggregateCoverage` is the model of that key, and
`coverage_of` reads it back from a stored document — returning `None` for a row written before the
key existed, so a legacy row stays exactly readable and no count is invented for it.
`validate_additive_metrics` is the store-boundary entry point that compares each stored value with
the observation count accompanying it. It parses a row's coverage once through `coverage_of` and
returns that `AggregateCoverage`, and `merge_additive_metrics` reuses the model parsed for each
side instead of parsing either document a second time.

Six invariants are enforced:

| Invariant | What it refuses |
| --- | --- |
| A value with zero observations | a non-null measure whose `observed` count is `0` |
| Observations without a value | a `null` measure whose `observed` count is positive |
| No observed or joint count exceeds `eligible_facts` | any stated count above the row's own population |
| A joint pair count may not exceed either marginal | a pair count above the `observed` count of one of its measures |
| A pair with no joint observation carries no sums | either sum beside a `joint_observed` that is `null` or `0` |
| A jointly observed pair carries both sums | a positive `joint_observed` with either sum missing |

Two points enforce them: the producer, while it builds the row, and the storage boundary, while it
writes that row.

### Why twice, and why one definition

The producer must not be trusted by the boundary, and `save_aggregates` has more than one caller, so
the boundary validates independently of whoever built the document. Independent enforcement is not
independent definition: both points reach the same model. The rules themselves live in two named
pure functions over plain data — `enforce_population_invariants` and `enforce_pair_sum_parity` — and
the model's validators call them, so the store's reach is `AggregateCoverage.model_validate`, a row
is evaluated once at each point, and one error contract covers both. That is the only permitted
shape of sharing, because the definition stays single; a second structural validator is not that
shape, and the difference is precisely whether the model itself calls the extracted rule. Reusing
a parsed model is not a second evaluation either: the additive chunk validates every incoming row
once before the stored-row probe (the probe skip never removes that loop), keeps the coverage
model that validation parsed, and its matched-key merge reuses it for the incoming side while
still validating the stored row, which the store never checked. The public
`merge_additive_metrics` still validates both sides itself.

### The rejected alternative, as a worked example

A dict-level fast path was built and proved output-equivalent: over the corpus's **677,349 stored
rows** and **28 adversarial documents** it produced no verdict, exception-class or message
difference from the model. It was removed anyway. It inspected the document's shape and
reimplemented the model's acceptance rules in order to skip the model, and mirroring fails silently
in both directions — a widened model disables the fast path, a narrowed one leaves it more
permissive than the model. The equivalence proof was real and the saving it measured was real; the
rejection is on the principle. A later reader must not conclude that the change was wrong or that it
went unmeasured.

### The two things that are easy to confuse

Removing **unreachable work** is not adding **a second validator**. A lookup into an empty map
cannot match, so skipping it removes work that provably could not change the result: that needs a
proof of unreachability, its proof is a property of the code rather than of a stopwatch, and no
timing demonstrates it. A predicate that re-decides what the model would accept adds a second
definition of the contract; it is prohibited whatever it saves, and no measurement licenses it. The
approved instance of the first is the additive chunk guard in
`StorageManager._merge_additive_chunk` — when the stored-row read returns nothing, the identity
lookup cannot match, so the chunk is returned as it came in and no per-row key is rendered.

### The non-mutation contract

That guard returns the caller's rows uncopied when there is nothing to merge with, and on a
non-empty map the same contract covers every unmatched new key: it is returned as the caller's own
row, while only a matched key receives a new outer dict carrying its merged `metrics`. This is a
contract of the method, not a remark about today's call site: a consumer must treat the returned
rows as read-only and owns no copy of its own. The single consumer,
`StorageManager._write_set_based`, builds the document from them and never mutates one. A consumer
that mutated a returned row would be mutating the caller's objects.

The chunk also renders each row's canonical `dims` once, reusing the rendering the stored-row probe
already made for its input document, and returns those rendered dims beside the rows so the write
document reuses them for both the key lookup and the document instead of canonicalising a row
again. The write-surface rule itself is unchanged: `_canonicalize_dims` still runs at the write
surface before the conflict target `((dims)::text)`, and the returned dims are read-only like the
rows.

### Product-wide scope

Every rule in this section is about the managed additive aggregate contract, and it applies to
**every dashboard template, existing and future**. A new template inherits the contract and the
boundary; it does not define its own. Theiss is the reference implementation and the benchmark, not
the boundary of the rule, and a template that stores a model-defined contract is held to this shape
from its first publication.

### Where batch orientation goes next

Validation and record construction are per row today: each row of a chunk is validated through the
model, and each row becomes its own document object. The direction is one assertion per chunk over
the frame, through the same shared functions the model calls — not a third definition of the rules —
and without constructing an object per row. That direction is **not licensed** yet. Its estimated
gain came from a microbenchmark bridge that overestimated a comparable change by 3–4×, so it
requires a direct measurement of the decode-versus-construction split first, separating the cost of
reading stored documents back from the cost of building the outgoing one. No figure is offered here;
the condition is the measurement.

## Transaction Ownership

**A request's unit of work belongs to the service layer.** The seam is `IUserService`: its write
methods — `create_user`, `update_user_role`, `update_user_active_status` and `delete_user` — each
end their own transaction, so a write is durable when the method returns and nothing is committed
when it raises.

The transport layer holds **no** boundary of its own:

- `api/deps.py::get_db_dependency` and `db/session.py::get_session` / `get_db` yield a session and
  close it. They **commit nothing and roll nothing back**. **Closing the session is not a
  transaction boundary** — a write that was never committed is discarded when the session closes,
  and a route that adds a `commit()` of its own duplicates a boundary the service already owns.
- Repositories (`db/repositories/`) `add`/`setattr` and then `flush()`; they do not commit. That is
  why the driver's `IntegrityError` is raised at flush time and is classified in the service, which
  is the layer that knows what the error *means*.
- Nine `await db.commit()` call sites remain in six route modules under `api/routes/`. That
  inconsistency is recorded, not resolved here; the rule above is the direction the codebase is
  moving in.

A caller that needs **two** writes in one transaction cannot get it from this seam and must open the
transaction itself. The worker's aggregate rebuild is the notable case: it is a long
multi-statement transaction owned by the worker rather than by a service, and is described under
[Aggregate Rebuild Exclusion](#aggregate-rebuild-exclusion).

## Stateless Design

The application is fully stateless:

- **No server-side sessions** — authentication state is carried in JWT tokens
- **JWT tokens** are validated on every request via FastAPI dependencies
- **React SPA stores JWT** in memory (production) or sessionStorage (development)
- **No sticky sessions** — any server instance can handle any request

This enables horizontal scaling and simplifies deployment.

### Account Deactivation: The Database Row Is Authoritative

Deactivating a user pairs two effects that cannot be made transactional together: the `is_active`
write on the `users` row, and a Redis **user-level** revocation marker
(`core/security.py::revoke_all_user_tokens`). The database half is **durable**, and after `AB-4`
nothing is split: the **`is_active` row is authoritative on all three surfaces** below. The marker
is the mechanism that withdraws already-issued credentials, and it is **co-authoritative only at
refresh** — where it runs before the row and keeps its own `TOKEN_REVOKED` contract. On the
protected gate and at login the row alone decides; the marker is not consulted. The table beneath
is the enumeration of which surface consults which.

> **The marker is not deactivation-specific.** `revoke_all_user_tokens` also writes it on a
> successful password change and on a successful admin password reset, with a different intent:
> rotation withdraws the credentials that predate the rotation and nothing more, while deactivation
> additionally blocks every **future** session through the `is_active` checks. The comparison
> semantics below are shared by all three writers.

| Surface | Authority | Consequence |
| ------- | --------- | ----------- |
| Every **protected** endpoint, via `api/deps.py::get_current_user_dependency` | the **database row** — the dependency re-reads the user on **every** authenticated request and rejects `is_active is False` | a committed deactivation stops the user immediately, independently of Redis |
| `POST /auth/refresh` | the **database row**, co-authoritative with the **Redis user-level marker** — the marker branch runs first and keeps its `TOKEN_REVOKED` contract, then the freshly re-read row is compared | revokes already-issued access *and* refresh tokens without touching the row, and independently refuses a deactivated row whose marker has expired or been flushed |
| `POST /auth/login`, `POST /auth/login/form` | the **database row**, consulted at login | a deactivated user is refused **at login** with `401 AUTHENTICATION_FAILED`, indistinguishable from a wrong password; the marker is deliberately not consulted there, and no freshly signed tokens are issued |

**The ordering is deliberate and direction-specific.** On **deactivation**,
`PATCH /admin/users/{user_id}/active` calls `update_user_active_status()`, which commits, and only
then revokes in Redis. On a true **reactivation** (inactive→active) the withdrawal cutoff is
established *before* the service commits the active state, so a failed cutoff leaves the account
inactive and a retry is safe; activating an already-active account performs no withdrawal work.
Three reasons follow for the deactivation order, in order of weight:

1. **It fails closed on the axis that matters.** A committed deactivation stops the user at every
   protected endpoint on its own. The reverse order fails open: an account believed deactivated
   stays fully usable and merely has its current tokens revoked.
2. **This failure is reported; the reverse one is silent.** A Redis fault after the commit is a
   **503 SERVICE_UNAVAILABLE** naming the condition ("User was deactivated successfully, but
   revoking the user's tokens failed because the token revocation store is unavailable..."),
   and the endpoint is idempotent, so a retry re-commits the same `is_active` and re-issues the
   marker. With the commit *after* the revocation, a database fault would leave `is_active`
   unchanged, the user would log in again, and nothing in the response would say the deactivation
   never happened.
3. **The residual exposure is bounded and enumerated.** The login gap this paragraph used to name
   was **closed in phase 04** — `is_active` is now authoritative at login and on `POST /auth/refresh`
   — so what remains is narrower and honest. (i) **Reactivation establishes the withdrawal cutoff
   before it commits**: a true inactive→active transition writes the user-level marker first and
   leaves the account inactive if that write fails, while setting an already-active account to
   active performs no withdrawal work. The marker is **never cleared**, so a credential issued
   before the withdrawal stays refused after reactivation and the account must sign in again; a
   fresh login has a later origin and works immediately. The cutoff also outlives a failed
   deactivation, so a retry is safe. (ii) A Redis flush between a deactivation and a request leaves
   the **database row** as the only backstop, which is correct for protected access and for the two
   token-issuing paths, but means the already-issued-token revocation is lost with the marker.

The route's `await db.rollback()` in its `except Exception` handler **stays** and is still correct
for the pre-commit window (a failure inside `update_user_active_status`, where the session does need
one). It can no longer undo the write, and its docstring says so.

## Request Observability

Every HTTP request emits exactly one structured log record from
`core/request_duration.py::RequestDurationMiddleware`. The middleware is
registered in `app.py::create_app` after `SecurityHeadersMiddleware`, which
makes it the outermost user middleware, so the record carries the status the
client finally receives, including the error layer's `500`.

The record has four fields and no others:

| Field | Source | Notes |
| --- | --- | --- |
| `route` | `request.scope["route"].path` (FastAPI stamps the matched `APIRoute`) | The router template, e.g. `/api/v1/dashboards/{dashboard_id}`. An unmatched request logs the stable placeholder `unmatched`. |
| `method` | `request.method` | The HTTP method token. |
| `status` | `response.status_code`, or `500` when the handler raises | The status the client receives. |
| `duration_ms` | `time.perf_counter()` around `call_next` | Rounded to microseconds. Covers handling up to the response start; a streamed body is not awaited. |

The concrete path, query string, headers, body, credentials and user-supplied
identifiers are never read. This is the application half of the rule the edge
access log already follows: `docker/nginx/nginx.conf.template` logs `$uri` and
never `$request_uri`, so a `filters=` payload cannot reach a log line. Naming the
router template keeps the same guarantee for path segments that carry an
identifier. `tests/test_request_duration.py` pins the exact field set, proves
that a request with a bearer token, cookie, query value, header and body leaves
none of them in the record, and reads the edge template to confirm the
`$request_uri` redaction rule is still in force. Emitting the record is
exception-safe: a logging failure cannot turn a served response into a failed
one.

The application record deliberately does **not** carry edge timing. Adding
`$request_time` / `$upstream_response_time` to the single redacted
`log_format` is plan 10's change; this middleware exists so latency evidence is
available before that lands.

The same middleware also updates the bounded operational metrics registry
(`core/operational_metrics.py`) with a route-template request-duration
histogram and status-class counters (`route`, allowlisted `method`,
`status_class` only; never a concrete path, query string, credential or
per-request identifier). The log record's four fields are unchanged, and a
metrics observation failure cannot break the served response. See
[Health API](../05-health/health-api.md#operational-metrics-revision-and-alert-classification)
for the metric schema, absence semantics and the deployed-revision correlation.

### Load profile

`.ai/tools/load_profile.py` is the reproducible, sanitized workload behind the
latency and capacity numbers. It drives the current managed capability read and
ingestion timings against an explicit `--base-url`, using synthetic identifiers
and a synthetic CSV; it also retains probes of the retired layout-metadata,
legacy upload-status, aggregate-read and legacy upload route templates, which now
record their refusal statuses. A bearer token is read from `MKOBI_PROFILE_TOKEN`
and never printed.

```powershell
$env:MKOBI_PROFILE_TOKEN = '<editor-bearer-token>'
docker compose -p mkobi-test-<name> -f docker/docker-compose.test.yml `
  run --rm --no-deps test-app python /app/.ai/tools/load_profile.py `
  --base-url http://host.docker.internal:8000 `
  --database-url "$env:MKOBI_PROFILE_DATABASE_URL" `
  --redis-url "$env:MKOBI_PROFILE_REDIS_URL"
```

The report prints `Measured <UTC date> revision <rev>` and one p50/p95 line per
route template and status, so a row joins the middleware's `route` field in the
application log. Each metric names a real source: returned rows from the served
aggregate response bodies; scanned rows from `pg_stat_user_tables` deltas;
PostgreSQL connection high-water from `pg_stat_activity` sampled during the run;
queue depth and oldest-job wait from the `rq:queue:<name>` list and the job's
`enqueued_at`; storage headroom from `shutil.disk_usage` on `--storage-path`;
resident memory from `docker stats` when `--container` is supplied; refusals from
the observed `429`/`503`/`413` statuses. A metric that cannot be read prints
`unavailable: <reason>` (for example `pg_stat_statements is not installed`, or
`no --database-url supplied`) and is never estimated. The report is
reproducible: re-running it regenerates the numbers, and the header records the
date and revision the run belongs to.

## Application Startup Lifecycle

On startup, FastAPI runs initialization through `DatabaseStarter` (lifespan context manager, `src/mkobi/db/starter.py`):

### Step 1: Dependency Check (`startup.py`, called from `main.py`)

`check_dependencies()` verifies that all required Python packages are importable. The application exits with a clear error message if any critical module is missing.

The gate and both of its lists live in `src/mkobi/startup.py`, a module with no
FastAPI application and no other import-time side effect. That is what lets the
RQ worker entrypoint certify its own dependencies **without** constructing the
web application: `main.py` calls `check_dependencies(APP_REQUIRED_MODULES)` at
module scope and then imports `create_app`, while
`mkobi.rq_worker_wrapper.start_rq_worker` calls
`check_dependencies(WORKER_REQUIRED_MODULES)` and never imports `mkobi.main`.
`main.py` re-exports `check_dependencies` and both lists for compatibility, so
`main.check_dependencies` remains a valid symbol.

The gate certifies two disjoint sets, one per entrypoint, so each process gates on the libraries it actually reaches rather than on a shared list:

- **App-required** — loaded by the API entrypoint (`main.py` module scope): `aiofiles`, `fastapi`, `sqlalchemy`, `pydantic`, `polars`, `redis`, `bcrypt`, `jose`, `alembic`, `asyncpg`, `magic`.
- **Worker-required** — loaded by the RQ worker entrypoint (`mkobi.rq_worker_wrapper.start_rq_worker`): `rq`. It is a *worker* contract the API app never imports, which is why it is not in the app set.

`httpx` is a **test-tier** contract (used by `tests/conftest.py` and the API test modules), not an application dependency, and is gated at neither entrypoint.

**`HO-7` resolved — the dependency manifest and the gate agree.** `pyproject.toml` no longer
declares `plotly`, `httpx`, `requests`, `asgiref`, `pyjwt` or `tenacity` as runtime dependencies.
`httpx` is a `[dependency-groups].dev` entry because the tests import it directly, while `requests`
is not declared in `dev` and is reachable only through the dev chain
`testcontainers -> docker -> requests`. `python-jose` stays: `jose` is the JWT library the
application imports. `tests/test_runtime_manifest.py` pins the manifest to the `src/` import graph,
so a re-added distribution with a real importer fails the suite.

### Step 2: Database Connectivity Check

- Verifies the main database (`bidb`) is reachable by executing `SELECT 1`
- Checks for the existence of the `alembic_version` table to confirm schema is initialized
- Raises `DatabaseNotFoundError` or `SchemaNotFoundError` on failure

### Step 3: Alembic Migrations

- Applied automatically when `AUTO_MIGRATE=true`
- Runs via `asyncio.to_thread()` to avoid blocking the event loop
- Uses the `alembic.ini` configuration with the database URL overridden from settings
- The migration run is guarded by a **session-scoped** `pg_try_advisory_lock` whose wait is **bounded** (30 attempts at 10 s, ≈4 m 50 s) and **logged at every refusal**. The same guard covers `alembic check` (`.\Makefile.ps1 migration-check`) and `alembic current`: both run `env.py` online and take the lock, so a lock refusal there prints *"refusing to migrate"* — a lock verdict, not a drift verdict.
- A lock that cannot be acquired in that window is a **refusal to migrate** — the process exits non-zero and the stack does not start
- **What it does not cover** — everything `DatabaseStarter.startup` does after `alembic upgrade head` returns: the admin user, the development seeders, old-log cleanup and test-database recreation. It also does not cover the stale temp-file sweep, which is not a startup step at all: it runs on the periodic reconciler loop (see [Stale Processing Log Cleanup](#stale-processing-log-cleanup))

### Step 4: Admin User Creation (after an optional reset — see Step 5)

- Idempotent — safe to run on every startup
- `ensure_admin_user()` opens **one top-level transaction** (`async with db.begin()`) and issues a
  single `INSERT ... ON CONFLICT (email) DO NOTHING`. The concurrent-startup race is handled by
  the `ON CONFLICT` clause, **not** by a SAVEPOINT or any nested transaction: there is no
  nested transaction on this path, and the surrounding top-level transaction commits
  unconditionally — it either inserted the row or deliberately did nothing
- **The outcome is distinguished, not assumed.** The insert's `rowcount` is read inside the same
  transaction block, so "created" and "already existed" are different facts with different
  consequences:

  | Outcome | Log | Effect |
  | ------- | --- | ------ |
  | Inserted (`rowcount > 0`) | `INFO` — `Admin user created: <email>` | proceed |
  | Conflict on an existing **admin** | `INFO` — `Admin user already existed: <email> (id=…, role=admin)` | proceed |
  | Conflict on an existing **non-admin** occupant | `WARNING` in development, **`ValueError` in production** | production refuses to start |
  | Conflict reported but no row readable | `INFO` — `Admin user already existed: <email>` | proceed, and the log says what happened rather than claiming a creation |

  The non-admin occupant is the case that matters: the `ON CONFLICT` clause silently declines to
  promote anyone, so a production tier whose configured admin address is held by a viewer would
  otherwise start up "successfully" with **no** admin. It now refuses, with the same
  environment scoping as the weak-password guard below. Only `id` and `role` are read back —
  `password_hash` is neither fetched nor compared — and **no credential is ever logged**.
- Credentials sourced from `ADMIN_USERNAME` and `ADMIN_PASSWORD` environment variables
- A known-placeholder password **raises** in the production tier and only warns elsewhere; a
  weak *username* only warns, because `Settings.validate_admin_credentials()` and this function
  share the predicate but not the action (see
  [Configuration → Admin Credentials](configuration.md#admin-credentials))
- Because the conflicting insert does nothing, a restart never overwrites an existing admin's
  stored password hash

### Step 5: Test Database Reset (explicit request only)

- Reached **only** when `RECREATE_TEST_DB=true` is set. The test tier alone no
  longer resets: two test-tier startups with the flag unset preserve the data
  in the configured test database (task 089). Before 089 the tier's
  `env == TEST` disjunct fired unconditionally, so `RECREATE_TEST_DB` was
  decorative under pytest and every test-tier `startup()` dropped the database.
- The reset runs **before** the admin seed (Step 6) and after the schema check
  above, so a reset requested this run is applied to the database the process
  serves and the configured admin is seeded after it survives.
- **Guarded twice before any statement reaches the target**: recreation is
  refused unless the *configured* environment is `test`, and refused again unless
  the database name matches `^bidb_test(_[A-Za-z0-9]+)?$` (the convention
  `tests/conftest.py` derives for pytest-xdist workers). A refusal raises
  `UnsafeTestDatabaseRecreationError` — it is never logged and ignored
- `RECREATE_TEST_DB` selects recreation inside a test tier; it can never
  authorise one anywhere else
  - On success: terminates existing connections, drops and recreates the database,
    then applies Alembic migrations
  - The entire recreation (terminate, drop, create, grant, migrate) is mutually
    excluded by a **PostgreSQL session-scoped advisory lock** keyed by the test
    database name (`db/test_database_lock.py::acquire_test_database_recreate_lock`).
    It is taken on the autocommit admin connection, because the `DROP`/`CREATE`
    that follows needs AUTOCOMMIT and cannot run inside a transaction block.
    Acquisition is a single statement: a transaction-scoped `lock_timeout`
    (`set_config('lock_timeout', …, true)`) bounds the wait for `pg_advisory_lock`
    by `DATABASE__LOCK_TIMEOUT_MS` (default 180000 ms; `0` is PostgreSQL's
    unbounded sentinel). A wait that outlives the bound raises SQLSTATE `55P03`
    and fails the recreation rather than proceeding. The session lock survives
    that statement and is held across terminate/drop/create, the schema grants and
    `_apply_migrations`, so two xdist workers that resolve the same test database
    name cannot interleave recreate and migrate; differently named test databases
    use different keys and do not serialise. It is released with
    `pg_advisory_unlock` in a `finally`, with the admin connection closing as the
    backstop. While a recreation waits, `pg_locks` is the operator's window on the
    holder. It is a PostgreSQL lock and is independent of the Redis reconciler
    lease described below.
- The pytest session fixture (`setup_test_database`) and the explicit CLI
  (`python -m mkobi.db.starter --recreate-test-db`) still call
  `recreate_test_database()` **directly**; they do not depend on the startup flag
  and are unchanged by 089.

### Step 6: Admin Seed and Application Ready

- The configured admin is seeded **after** the optional reset above, so an
  intentional reset cannot destroy the admin it creates in the same startup
- FastAPI begins accepting HTTP requests
- All API endpoints are available
- Background work is submitted to the RQ queue and executed by the `rq-worker`
  process; the application process no longer runs a queue worker of its own
- The periodic reconciler loop is scheduled (see below): both processing-log
  sweeps, the stale temp-file sweep and managed-batch reconciliation

### Stale Processing Log Cleanup

Two sweeps reap processing logs, on **one** configured horizon,
`STALE_PROCESSING_TIMEOUT_MINUTES` (default: **30 minutes**; `get_config().stale_processing_timeout_minutes`
returns the effective value). `DEFAULT_STALE_PROCESSING_TIMEOUT_MINUTES = 5` in
`workers/data_worker.py` is only the *signature* default of `cleanup_stale_processing_logs()` and
is a fallback only — `app.py::lifespan` always passes the setting, so **the running value is the
configured one, 30 minutes out of the box**, and the `5` never decides anything.

| Sweep | Status it reaps | When it runs | Horizon |
| ----- | --------------- | ------------ | ------- |
| `mark_orphaned_uploaded_logs_failed()` | `UPLOADED` | **Periodic** — on the reconciler loop, every tick, lease-guarded | same setting |
| `cleanup_stale_processing_logs()` | `PROCESSING` | Periodically, every `STALE_PROCESSING_CLEANUP_INTERVAL_SECONDS` (default 300 s), lease-guarded | same setting |

Both mark the row `FAILED` with a message naming the cleanup, so a crashed or killed worker becomes
visible instead of leaving a row that reads "processing" forever.

The same loop runs two further operations on every tick. `cleanup_stale_temp_files()` removes
temporary upload files older than `STALE_FILE_THRESHOLD_HOURS` (default 24 hours), sweeping both the
flat compatibility `upload_temp_dir` (one level, regular files only) and each owned per-user
residence `<UploadSettings.temp_dir>/users/<uuid>`; `IngestionBatchReconciler.tick()`
then reconciles managed batches. The temp-file sweep is **not** part of `DatabaseStarter.startup`: it
runs here so a removal that fails is retried on the next tick instead of waiting for a process
restart. With the aggregate budget enabled, the tick then rewrites the shared artefact counter
from one bounded walk, so a tick that freed bytes publishes the post-deletion value in the same
tick ([Temp File Cleanup → The Aggregate Budget](../03-processing/file-cleanup.md#the-aggregate-budget-dp-10-7-v2)).

**Why one horizon, and what it fixed.** The `PROCESSING` transition is a **durable commit on its own
session before the work begins**, so a committed `processing` row now exists for the first time and
the periodic sweep finally has input — "prevents indefinite `PROCESSING` states" is now literally
true rather than an intention. Before that, the row read `uploaded` from every other connection
until it jumped to `completed`, so a worker killed mid-job left nothing for the sweep to find. That
same commit changed the *meaning* of a row still reading `UPLOADED`: it now means only "not picked
up yet". The boot-time marker therefore had to adopt the sweep's horizon instead of keeping a
one-minute literal of its own — with a short literal of its own, any worker restart would flip
queued-but-unstarted rows to `FAILED` while the still-queued job would later move them back to
`completed`. The two predicates are disjoint by status (`UPLOADED` vs `PROCESSING`), so they never
contend for the same row; sharing the horizon keeps their *notion of "too old"* from diverging.

**What the horizon bounds, stated honestly: time to first report, not job lifetime.** It is not a
job-duration limit. A legitimately long rebuild that runs past the horizon can be flipped to
`FAILED` by a sweep tick while it is still working, and the worker's own later commit then
overwrites that back to `completed`. The end state is coherent, but the audit trail briefly shows a
false failure. `DATABASE__LOCK_TIMEOUT_MS` must therefore stay well **below** this horizon
(3 minutes against 30 by default) so a rebuild waiting on the rebuild exclusion cannot be swept
while it is legitimately waiting.

**The orphan marker runs on the periodic reconciler loop**, not once per process start. It runs
on every tick, under the same Redis-backed lease that gates the `PROCESSING` sweep, sharing the
sweep's horizon so "too old" cannot diverge between the two disjoint-by-status sweeps. An orphan
that crosses the horizon is marked `FAILED` on the next tick that holds the lease, rather than
waiting for a process restart. There is therefore no "full horizon plus a restart" window: a
stranded row is reclaimed within one tick interval of becoming eligible.

The production container runs a single Uvicorn process — `docker/Dockerfile` starts one process with no `--workers` fan-out — so one `lifespan` starts one copy of this loop. The loop remains lease-guarded because a scaled deployment, or a second replica of the app, would otherwise run duplicate copies: a Redis-backed lease (`core/reconciler_lease.py`) elects a single replica to run all four operations. The lease **fails open**: a replica that cannot reach Redis sweeps anyway, because the cleanup is a monotone, idempotent `UPDATE` and skipping it during an outage would leave nobody sweeping. Only a replica that reached Redis and found the lease held by a live peer suppresses its own sweep. Which replica won the election is published on `/health/detailed`; see [Health API](../05-health/health-api.md).

### Shutdown

- Database engine connections are disposed
- Resources are released cleanly

### Connection-Pool Budget

There are **five** `AsyncEngine` construction sites, but only **three** of them
participate in the steady-state budget. Two are per-call and test-tier gated, so
they never coexist with the production workload; the table classifies all five:

| # | Engine | Location | Pool | Lifetime |
| --- | --- | --- | --- | --- |
| 1 | **Application engine** | `db/session.py::get_async_engine` | `QueuePool`, parameters from `DATABASE__POOL_SIZE` / `MAX_OVERFLOW` / `POOL_TIMEOUT` / `POOL_RECYCLE` | **per-process**, steady-state |
| 2 | **Starter GRANT engine** | `db/starter.py::DatabaseStarter.startup` (`_main_engine`) | `QueuePool` with its own pinned constants `5 + 10 = 15` | **per-process**, steady-state |
| 3 | **Migration engine** | `alembic/env.py` | `NullPool` — one connection per migration run, no budget | **per-call** (migrate container only) |
| 4 | **Test-recreation admin engine** | `db/starter.py::recreate_test_database` (`admin_engine`) | AUTOCOMMIT, SQLAlchemy defaults `5 + 10 = 15` | **per-call**, disposed in `finally` |
| 5 | **Test-recreation grant engine** | `db/starter.py::recreate_test_database` (`test_admin_engine`) | AUTOCOMMIT, SQLAlchemy defaults `5 + 10 = 15` | **per-call**, disposed in `finally` |

Engine 2 exists for a reason that is not size. `DROP DATABASE` / `CREATE DATABASE`
**require an AUTOCOMMIT connection**, and the starter must not share the
application engine: putting start-up reads on the request pool would expose them
to a pool timeout during cold start, the worst possible moment for one. So the
divergence is deliberate and its values are pinned as named constants in
`db/starter.py`, which makes a future drift a visible diff rather than an
accident of SQLAlchemy's defaults.

**One deliberate exception.** `DatabaseStarter.ensure_admin_user`
(`db/starter.py::ensure_admin_user`) opens its transaction on the **application
sessionmaker** (`get_async_sessionlocal()`) rather than on engine 2, and performs
a single bounded, idempotent `INSERT … ON CONFLICT (email) DO NOTHING` (one row,
inside a `begin()` block). That is intentional, not drift: the cold-start rule
above guards against *long-lived start-up reads* on the request pool, and this is
a single committed write, not a read under cold-start budget pressure. If the
bootstrap ever grows beyond that one-row upsert, it must move onto engine 2.

Engines 4 and 5 cannot appear in the steady-state budget, on two independent
grounds. `recreate_test_database` is reached through `DatabaseStarter.startup`
when `RECREATE_TEST_DB` requests it (and the *configured* environment is `test`),
and through the documented CLI entry point
`python -m mkobi.db.starter --recreate-test-db`; either way the method refuses
unless the configured environment is `test`, so no production process ever
constructs them. And both are **per-call** — created inside the method and disposed
in its `finally` before it returns — so even in the test tier they hold connections
for the duration of one recreation, not for the process lifetime. They are listed
for completeness, not omitted: the reader should be able to see that the
steady-state count is three *by the code's lifetime*, not by an unstated
assumption. (Adjacent engine 3, the migration engine, is `NullPool` and so carries
no standing pool either; that is a property of engine 3's own lifetime, not an
additional ground for engines 4 and 5.)

Engine 2 is disposed only in `DatabaseStarter.shutdown()`, so it counts toward the
**steady-state** budget, not merely a start-up spike. Its small ceiling is free
only because its five call sites run **sequentially** — if one is ever made
concurrent, the divergence stops being free and becomes a second, unconfigured
budget.

The arithmetic below uses the starting defaults and the store ceiling this
repository declares: `max_connections=100` with `superuser_reserved_connections`
of `3` inside it, set as explicit `postgres -c` arguments on the `db` service
(see [Store Connection Ceiling](#store-connection-ceiling-prf-9)). `DatabaseStarter.startup`
runs inside the FastAPI `lifespan` (`app.py`), so the starter engine exists once
per API process (one Uvicorn process, no `--workers` fan-out); it does **not**
run in the `rq-worker`, which reaches the database only through `get_session()`
and therefore carries the application engine, not a starter engine. The
migration container runs `alembic upgrade head` and never the `lifespan`, so it
contributes no application or starter engine; the budget still keeps one
connection for it because a rolling redeploy can overlap the migrator with live
pools.

```
per app process:     application engine 10 + 20 = 30    starter GRANT engine 1 reachable (5 + 10 pool, sequential calls)
per work horse:      application engine 10 + 20 = 30    no starter engine (no lifespan)

steady pools:        1 × 30  +  1 × 30                                        =  60
startup/migration:   1 starter (one app process)  +  1 migration (NullPool)   =   2
operator headroom:   explicit reserve for psql/backup/restore sessions        =  10
required:                                                                     =  72
available:           max_connections 100 - superuser_reserved 3               =  97
spare:                                                                        =  25
```

The deployable budget is `72` required against `97` available, `25` spare. The
arithmetic is owned by `.ai/tools/verify_deployment_config.py`
([`ConnectionBudget`](../../.ai/tools/verify_deployment_config.py)) and is
computed from declared counts only: the API process count comes from the
one-process production contract, the work-horse count from the
`rq.Worker([queue])` construction, the pool from `DATABASE__POOL_SIZE` +
`DATABASE__MAX_OVERFLOW`, plus one starter connection per app process, one
migration connection and the operator headroom. The pool values are
*ceilings, not demand*: a `QueuePool` grows only to its concurrent high-water
mark, so a quiet process holds fewer connections than its budget. If every pool
saturated at once the unconstrained ceiling would be `30 + 15 + 30 = 75`, still
below the `97` application capacity. The `pg_stat_activity` and
`engine.pool.status()` views below are the server-side and client-side halves of
the same measurement.

Operators can see the server-side half in `pg_stat_activity`:

```sql
-- current count by state
SELECT state, count(*) FROM pg_stat_activity
WHERE datname = current_database() GROUP BY state ORDER BY 2 DESC;

-- the maximum, and what predicts "sorry, too many clients already"
SELECT current_setting('max_connections')::int                AS max_connections,
       current_setting('superuser_reserved_connections')::int AS superuser_reserved,
       (SELECT count(*) FROM pg_stat_activity)                AS total_now,
       (SELECT count(*) FROM pg_stat_activity
          WHERE backend_type = 'client backend')               AS client_backends_now,
       (SELECT count(*) FROM pg_stat_activity
          WHERE state = 'idle in transaction')                 AS idle_in_transaction,
       (SELECT count(*) FROM pg_stat_activity
          WHERE wait_event_type = 'Lock')                      AS waiting_on_lock;
```

`engine.pool.status()` is the client-side half PostgreSQL cannot give: how many
connections the pool has opened, how many are checked out, and how many are
overflowing. Both halves are needed — the server sees connections, the pool sees
budget.

`DATABASE__POOL_RECYCLE=300` is the recommended production value. It sits below
every binding anchor: PgBouncer's `server_idle_timeout` (600 s) and
`server_lifetime` (3600 s), and a managed proxy's 1800 s idle and 24-hour hard
client cap. It is a starting recommendation, not a decision: the sizing choice
belongs to the performance phase. The default remains `-1` (no recycle) so
rollout changes nothing.

### Store Connection Ceiling (`PRF-9`)

The budget arithmetic itself is in [Connection-Pool Budget](#connection-pool-budget)
above; this records the declared ceiling and the sizing choice. The actual
values were read from the tree rather than taken from a plan, and they **match**
the plan's record:
`pool_size=10`, `max_overflow=20`, `pool_timeout=30`, `pool_recycle=-1`,
`application_name=mkobi-app`, all on `DatabaseSettings`; `pool_pre_ping` is the
module-level `POOL_PRE_PING = True` constant (`db/session.py`), not a setting —
its only correct value is its default. No value differs from the plan.

**The store's `max_connections` is declared in the deployment definition.**
`docker/docker-compose.yml` starts the `db` service with
`postgres -c max_connections=100 -c superuser_reserved_connections=3`, so both
sides of the arithmetic are visible in the tree instead of one side silently
following the image default. The values equal PostgreSQL 18's shipped defaults;
declaring them makes a later change a reviewable diff and pins the ceiling the
budget is checked against. The development override does not redeclare the
command, so the PG 19 development database inherits the same ceiling; the
standalone test stack resolves the same `100 / 3` values from its own image.
These are start-up arguments, not init-script changes: they apply on the next
database container start against an existing data volume as well.

**The budget is verified, not just documented.**
`.ai/tools/verify_deployment_config.py` computes

```
required  = (app processes + work horses) × (pool_size + max_overflow)
          + app processes × 1 starter connection
          + 1 migration connection
          + operator headroom
available = max_connections - superuser_reserved_connections
```

and exits `1` when a topology's `required` exceeds `available`, naming the
arithmetic and the fix. Rendered mode checks that the shipped one-app/one-worker
topology fits the declared ceiling; runtime mode supplies the live replica
counts (`-AppReplicas` / `-WorkerReplicas` / `-WorkerHorses`) and reads both
server settings from the running container. Under the declared ceiling the
shipped topology requires `72` and leaves `25` spare (see
[Connection-Pool Budget](#connection-pool-budget)).

**The sizing choice.** `docs/SPEC.md` assigns the pool-sizing decision to the
performance phase. The choice, as the sections above already state, is to
**keep the values and document the budget** (option (a) of `DP-11-C`), not to
reduce them: the pool is left at `10 + 20 = 30` per application process and the
`DATABASE__POOL_RECYCLE` default stays `-1` (rollout is a no-op). The ceiling is
now declared in the deployment file and enforced by the budget check, and is
observable at runtime in `pg_stat_activity` / `engine.pool.status()`.

### Worker Topology and Throughput Ceiling (`PRF-7`)

The RQ successor to the retired in-process `asyncio.Queue` is priced below. This
**records** the topology; it does not change it (`DP-11-D` keeps one replica),
and it **does not assert that the worker receives work** — the queue key is
transient, and a run in which no job arrives is a valid observation, not a
failure (`TOPO-002` / `TOPO-003` own that question and are not re-opened here).

**Topology as configured.** One `rq-worker` replica (no `deploy.replicas` and no
`scale:` key in either compose file), consuming `rq:queue:default`
(`DEFAULT_QUEUE_NAME`). The worker is constructed as `rq.Worker([queue])` and
started with a bare `worker.work()` (`rq_worker_wrapper.py`), so the following
are **absent**, verified by searching `src/`, `docker/` and `pyproject.toml` for
each symbol:

| Bound | Symbol searched for | State |
| --- | --- | --- |
| `--burst` (drain and exit) | `--burst` | **absent** — the worker runs forever |
| Result TTL | `result_ttl` | **absent** — results use rq's library default |
| Queue-depth alert | `mkobi_rq_queue_depth` | **metric present** — the internal `queue-metrics` exporter collects depth, oldest-job age and live subscribers; the alert receiver is operator-gated (see [Monitoring gaps](../10-deployment/deployment.md#monitoring-gaps)) |
| Rate limits | — | **absent** — nothing bounds the submission rate |

**Job timeout.** A duration bound **is** present, applied at the managed delivery
seam rather than in the worker constructor. Two deadlines sit one above the
other:

- The **managed execution deadline** is `job_timeout_seconds`. Its tracked
  settings default is **900 s** (`ManagedBatchSettings.job_timeout_seconds`).
  This is the deadline the managed loop enforces itself.
- The **RQ `job_timeout`** passed at that seam is managed + **60 s**
  (`MANAGED_DELIVERY_GRACE_SECONDS`, via `managed_delivery_timeout`). Initial
  delivery and redelivery apply the same rule.

Two other number sets are often confused with those defaults, and they are
distinct:

- **Historical sizing authorization — 1800 / 1860 / 1920 s.** The approved
  bounds manifest sizes the managed deadline at **1800 s**, the RQ delivery at
  **1860 s**, and the RQ monitor threshold at **1920 s**. These were derived from
  preparation time alone and remain the immutable sizing evidence; they are not
  the tracked settings default.
- **Current `THEISS-B07` overlay — 2400 / 2460 / 2520 s.**
  `docker/docker-compose.b07.override.yml` sets
  `MANAGED_BATCH__JOB_TIMEOUT_SECONDS: "2400"` on both `app` and `rq-worker`, so
  RQ delivery asks for **2460 s** and the monitor threshold is **2520 s** — the
  2460 s `job_timeout` plus the monitor's own 60 s grace. The overlay supersedes
  the manifest values **for that deployment only**; every other sizing limit
  stays in force.

For a non-cooperative job, the RQ monitor checks for elapsed time above
**2520 s** on its default 30-second interval. Within that ordering a
**controlled deadline has 60 s to roll back and commit a terminal `failed`
status for the generation it still owns** — no partial aggregates, no revived
lease, no stale generation published. Existing hard-kill reconciliation covers
executions that outlast that grace.

Because the monitor polls on an interval rather than watching a wall clock, the
**2520 s** threshold is not an exact kill time: the kill lands on the first
monitor tick at or after it. The narrowed owned-deadline settlement and the
generation fences just stated are unchanged by that interval.

The client observation hint is deliberately larger than the kill: the server
advertises `job_timeout_seconds` + **300 s**, so **2700 s** under `THEISS-B07`.
That hint outlives the 2520 s monitor threshold on purpose — after the kill the
server still has to roll the publication back and record the terminal
settlement — so the hint never promises observation past the kill. See
[Upload UI → Observation window](../07-frontend/upload-ui.md#observation-window).

**Retry policy and backoff.** `rq_worker_wrapper.py` retries the **startup**
connection only: `MAX_RETRIES = 3`, `BASE_DELAY_SECONDS = 2`, with exponential
backoff `2 ** attempt` (so 1 s, then 2 s, then fail). This is a *connection*
retry, not a *job* retry — there is no per-job retry policy.

**Logging at worker startup.** `start_rq_worker` calls `setup_logging` before
any validation or connection check, so the worker's retry and failure paths log
through the configured handler (JSON or plain) rather than the bare `lastResort`
handler. This mirrors the application's sole call site in `app.py` and ensures
`LOGGING__LEVEL` / `LOGGING__JSON_LOGGING` govern the worker identically to the
app tier. RQ's own `setup_loghandlers` short-circuits on the resulting root
handler, so no idempotence guard is needed.

**Worker-liveness TTL.** `WORKER_LIVENESS_TTL_SECONDS = DEFAULT_WORKER_TTL + 60`
= **420 + 60 = 480 s** (rq 3.0.1, `DEFAULT_WORKER_TTL = 420`). The healthcheck
judges a registered worker's `last_heartbeat` against this, so a heartbeat older
than the hash's own TTL proves the hash has expired. RQ 3 also shortens the
**worker hash** TTL while a job executes: `maintain_heartbeats` calls
`heartbeat(job_monitoring_interval + 60)` (90 s at the default 30 s interval)
and refreshes `last_heartbeat` every interval, so the executing hash is renewed
far inside the 480 s bound. RQ 3 records each in-flight execution under a
separate `rq:execution:*` namespace and, on 3.0.1, restores an expired worker
hash during the executing path; the idle path still writes only
`last_heartbeat`. The 480 s ceiling therefore applies to both paths.

**Published ceiling, with its measurement conditions.** The ceiling is the
**one replica** above, measured under the `rq-worker` container's applied limit
of **512 MiB / 0.5 CPU**. There is **no measured throughput number**: the
longest legitimate job duration is not measured here, and nothing in the
repository bounds throughput — which is precisely the ceiling the queue-depth
metric makes visible. The internal `queue-metrics` service exports
`mkobi_rq_queue_depth`, `mkobi_rq_queue_oldest_job_age_seconds` and
`mkobi_rq_queue_live_subscribers`, plus `mkobi_metrics_scrape_up`; a healthy
empty queue is `scrape_up 1` with depth `0`, while an unavailable Redis is
`scrape_up 0` with no queue series. The exporter collects only; no alert
receiver is shipped and wiring one remains operator-gated (see
[Monitoring gaps](../10-deployment/deployment.md#monitoring-gaps)).

**Observed registry state (transient, with conditions).** At the time of
measurement, against the **test** cluster's Redis (`mkobi-test-test-redis-1`),
the worker registry held **1** member in both the global `rq:workers` set and
the per-queue `rq:workers:default` set, and the queue key held
`rq:queue:default`. This is the test tier, not production, and the queue key is
transient — the observation is recorded as a state with its conditions, not as a
claim that the production worker is consuming work.

## Aggregate Rebuild Exclusion

Two rebuilds of the same dashboard clear and rewrite the same `aggregated_data` rows, so they must
not interleave. Historically they serialised on an *undeclared* row lock — an accident, with an
unbounded and unlogged wait. It is now a **declared, bounded exclusion**
(`src/mkobi/db/advisory_lock.py`), and its scope is worth stating precisely because it is narrower
than "the rebuild is locked":

- **Per `dashboard_id`, not global.** The key is a stable `blake2b` digest of
  `mkobi:aggregate-rebuild:<dashboard_id>` rendered as a signed int64
  (`dashboard_rebuild_lock_key`). Two rebuilds of *one* dashboard exclude each other; rebuilds of
  different dashboards never wait on each other. It is a digest rather than Python's `hash()`,
  which is salted per process — with more than one app process, or the `rq-worker`, each replica
  would otherwise take a *different* lock and the exclusion would not exist at all.
- **Transaction-scoped.** The worker takes `pg_advisory_xact_lock` as the **first statement inside
  its own `session.begin()` block**, and the transaction releases it — on commit, on rollback, and
  at session end if the connection dies. There is no explicit unlock to leak. The worker's
  failure-compensation handler runs *after* that block has rolled back, so the `FAILED` row is
  written on a fresh session while the lock is already gone.
- **Bounded, per transaction, by `DATABASE__LOCK_TIMEOUT_MS`** (default 180000 ms = 3 minutes).
  It is applied with `set_config('lock_timeout', …, true)` rather than a bare `SET`, because a
  bare `SET` survives `COMMIT` on a pooled connection and would then bound every unrelated lock wait
  in the process.
- **What the bound covers: every lock wait in the worker's transaction, not only the advisory one.**
  PostgreSQL has no per-lock timeout, so a row-lock wait later in the same job that exceeds the bound
  raises the same SQLSTATE `55P03` and is classified the same way. The timeout log line names the
  advisory lock because that is the common case; `pg_locks` remains the operator's window on any
  other waiter.
- **A timeout is not a failure of the job.** It is classified `PROCESSING_IN_PROGRESS` on the
  processing log (not `PROCESSING_FAILED`) and surfaced to the client through the stored
  `error_code`. The 3-minute default must stay **below** `STALE_PROCESSING_TIMEOUT_MINUTES`
  (30 minutes) — a lock wait that outlives the mechanism meant to clean it up is not a bound at
  all.
- `DATABASE__LOCK_TIMEOUT_MS = 0` means **unbounded**, which is PostgreSQL's own sentinel for
  "wait forever". Do not set it in production: a wedged holder would hold a pooled connection
  indefinitely.

## Configuration

See [Configuration](configuration.md) for details on config source priority, secrets management, and production credential enforcement. See [Deployment](../10-deployment/deployment.md) for Docker and production deployment details.

## Cross-References

- [System Overview](../00-overview/overview.md) — Technology stack and project structure
- [Data Flow](../00-overview/data-flow.md) — End-to-end data processing pipeline
- [Configuration](configuration.md) — Config sources, secrets, and environment variables
- [Logging](logging.md) — Logging standards and structured JSON logging
- [Testing](testing.md) — Pytest strategy and coverage areas
- [Database Schema](../09-database/schema-core.md) — PostgreSQL table definitions and indexes
- [API Capability Inventory](../99-reference/api-capability-inventory.md) — Complete endpoint listing with its authorization gates
- [Deployment](../10-deployment/deployment.md) — Production deployment and Docker configuration
- [Task Queue](../03-processing/task-queue.md) — Background processing and Redis/RQ migration
