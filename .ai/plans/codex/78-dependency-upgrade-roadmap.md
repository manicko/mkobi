# Dependency and toolchain upgrades

Inventory captured on 2026-12-03 at `be7bb1119a5422afcc8b8596589bc7d415ecfbc2`. Compare supported releases with the actual Python, Node and container environments. Prefer upgrades that fit the current application structure, can be verified using existing checks, and can be rolled back independently.

## Verified baseline

The tracked manifests declare 82 direct runtime and development dependencies across Python, the root npm tools and the frontend, plus two Python build requirements. The Python lock has 78 package records including mkobi. The npm locks have 64 root and 658 frontend dependency entries, including transitive and optional platform variants. A dependency requirement and its selected lock version can differ.

| Surface | Repository or measured local installation |
| --- | --- |
| Backend, worker, migration and test images | Digest-pinned Python 3.12 slim Bookworm base. Project requirement `>=3.12`. The Windows virtual environment reports Python 3.14.0. |
| Frontend build and dev server | Node 20 Alpine in both Dockerfiles. The production asset builder pins the image digest. The frontend dev Dockerfile uses the floating `node:20-alpine` tag. |
| npm | Windows host reports Node 24.15.0 with npm 11.12.1. The Dockerfiles use the npm bundled with the selected image. The Docker daemon rejected the base image inspection in this session, so the exact image npm version remains unverified. Neither manifest declares `engines` or `packageManager`. The root lock uses format 3 and the frontend lock uses format 2. |
| TypeScript | Both local installs and both locks resolve 6.0.3. Root and frontend have separate compiler constraints. Root `@types/node` resolves 25.7.0 and frontend resolves 24.12.2. Docker still builds on Node 20. |
| Python package tooling | Docker pins uv 0.11.16 and the installer checksum. The Windows binary reports uv 0.11.28. The isolated setuptools and wheel build requirements have ranges and no resolved entry in `uv.lock`. |
| Database and broker | Default and test Compose pin PostgreSQL 18 Bookworm and Redis 7.4 Alpine by digest. The same PostgreSQL digest reported 18.6 during task 200. Verify the Redis patch and selected deployment image separately. |
| Edge | Production frontend assets are served by digest-pinned nginx 1.27 Alpine. |
| OS and host tooling | Debian packages explicitly installed in the Dockerfile are `build-essential`, `libpq-dev`, `libpq5`, `libmagic1`, `curl` and test-only `git`. The apt commands do not pin those package versions. The host reports Docker CLI 29.9.2, Compose 5.6.1 and PowerShell 7.6.9. |

## M02 compatibility and adoption decisions

[Task 207](../../research/207-dependency-and-toolchain-compatibility.md) is accepted. The delivered 99-row matrix records compatibility evidence and the estimated cost of each independently releasable group. The initial public release check below is the planning baseline. Use the delivered matrix and recheck versions before changing a pin. [Research and decisions](../../research/207-dependency-and-toolchain-compatibility.md)

| Priority | Newer releases and project-specific question |
| --- | --- |
| Node and npm support | Node 20 is EOL. Node 24 and 26 are supported LTS lines. Screen the newer supported builder with its bundled npm first, including the frontend dev path. Node 26.14.0 ships with npm 11.21.3. npm 12.2.3 is a separate candidate. Check engines, clean installs and whether the format-2 frontend lock changes. [Node support](https://nodejs.org/en/about/previous-releases) · [Node 26.14.0](https://nodejs.org/en/download/archive/v26.14.0) · [npm releases](https://docs.npmjs.com/cli/using-npm/changelog/) |
| Polars 2 | PyPI lists 2.2.0 after 2.1.0. The 2.0 migration guide changes the default LazyFrame engine, the implementation of `read_csv`, and strict concat behavior. Check the gzip reader, diagnostic counts, streaming preparation and persisted results using production entry points. Compare the 1.44.2 line as a fallback only if the 2.x findings justify it. [PyPI](https://pypi.org/project/polars/#history) · [Polars upgrade guide](https://docs.pola.rs/releases/upgrade/2/) |
| TypeScript and frontend tools | TypeScript 7.0.2 is available. The installed `typescript-eslint` 8.59.2 peer requires TypeScript below 6.1. TypeScript 7.0 lacks the JavaScript compiler API and Microsoft documents keeping compiler 6 and 7 side by side for tooling that needs it. Test an isolated 7.x compiler candidate before any shared compiler change. Check the root `ts-morph` and `ts-node` usage and the frontend lint and types paths. Vite 8.4.1 is available within the existing major. [TypeScript registry](https://www.npmjs.com/package/typescript) · [TypeScript upgrade notes](https://devblogs.microsoft.com/typescript/announcing-typescript-7-0/) · [Vite registry](https://www.npmjs.com/package/vite) |
| Python libraries and runtime | Example candidates include FastAPI 0.165.0, Pydantic 2.14.4 and SQLAlchemy 2.1.9. Map their compatibility with Starlette, Pydantic Core/settings, Alembic and asyncpg. Python 3.12 is in security support and 3.14 and 3.15 are in bugfix support. Verify wheels for the runtime candidate on the selected platform and include uv compatibility with the existing lock. [FastAPI](https://pypi.org/project/fastapi/) · [Pydantic](https://pypi.org/project/pydantic/) · [SQLAlchemy](https://pypi.org/project/SQLAlchemy/) · [Python support](https://devguide.python.org/versions/) · [uv releases](https://github.com/astral-sh/uv/releases) |
| Infrastructure | PostgreSQL 18.7 and 19.0 are supported. Assess the 18.x image refresh separately from a PostgreSQL major data migration. Redis 7.4 remains in extended support, with newer 8.x releases available. Check RQ and persistence semantics and the Redis license before choosing an upgrade. nginx 1.30.8 is listed as stable. Verify the image digest and existing proxy, static asset and CSP behavior. [PostgreSQL support](https://www.postgresql.org/support/versioning/) · [Redis support](https://redis.io/docs/latest/operate/oss_and_stack/install/version-mgmt/) · [nginx releases](https://nginx.org/en/download.html) |

Recommend a small set of independent batches. Each recommendation needs tested versions or a named blocker, a person-hour range, a compatibility check, and rollout and rollback steps. A standard rebuild of existing images fits the scope. A major database upgrade needs its own data migration decision. Keep the existing import performance acceptance and build/test gate active. The previous selective client update was deleted with the validated history in `28ad617c`.

## Proposed recurring maintenance

Use **Renovate for update proposals** and **Trivy for vulnerability reports** on the existing test runner. Renovate covers the PEP 621 manifest and uv lock maintenance, both npm workspaces, Dockerfiles and Compose images. Use the supported integration for the actual Git provider. Verify its dry-run shows both npm workspaces, `uv.lock` and the deployed image references. Keep custom version declarations such as the uv installer/checksum in the existing maintenance inventory until a joint update can be verified. [Renovate managers for PEP 621](https://docs.renovatebot.com/modules/manager/pep621/) · [npm](https://docs.renovatebot.com/modules/manager/npm/) · [Dockerfiles](https://docs.renovatebot.com/modules/manager/dockerfile/) · [Compose](https://docs.renovatebot.com/modules/manager/docker-compose/) · [platforms](https://docs.renovatebot.com/modules/platform/)

| When | Action |
| --- | --- |
| Daily | Rescan the accepted branch's three lockfiles and the deployed image digests with a current vulnerability database. Include development and build tools in the report and label their exposure separately. During rollout, verify dev-dependency coverage in the selected scanner release using known entries from each lock. On a scan failure, report the check as unavailable. [Trivy Python coverage](https://trivy.dev/docs/latest/coverage/language/python/) · [Trivy npm coverage](https://trivy.dev/docs/latest/coverage/language/nodejs/) |
| Weekly | Open small PRs for compatible patch and minor releases, grouped only where packages have to move together. Start with one or two PRs per cycle and a three-day age floor for routine npm and PyPI releases with reliable timestamps. Verify what changed in transitive resolutions. Review end-of-support versions and larger upgrades monthly using task 207's matrix. [Renovate release age](https://docs.renovatebot.com/configuration-options/#minimumreleaseage) |
| On a dependency PR | Check matching manifests and locks with `uv lock --check` or `uv sync --locked` and `npm ci` in both npm workspaces. Scan the new lock entries and rebuild and scan affected images. Compare findings with the base revision and retain the exact package versions, image digests and reports. [uv lock validation](https://docs.astral.sh/uv/concepts/projects/sync/#checking-the-lockfile) |
| On an urgent advisory | The Tech Lead triages applicability to the deployed version and exposure the same working day for known exploited or critical reachable issues. Use an individual fix PR outside the routine update window with the applicable test gate. If a fix is unavailable, record mitigation, owner and review deadline. Keep existing findings visible, including those without vendor fixes. [Trivy advisory handling](https://trivy.dev/docs/latest/guide/scanner/vulnerability/) |

Scan both the locks and actual release images. The frontend npm tree is present during build, and the nginx image contains compiled assets. Scanning the nginx image alone misses that source dependency inventory. Conversely, lockfile scanning misses OS libraries in the final app and nginx images and packages in the PostgreSQL and Redis images. At release, save the scan result for the exact digest promoted to production. [Trivy artifact coverage](https://trivy.dev/docs/dev/coverage/language/)

### Merge checks

| Change | Required evidence after reproducible installation and scanning |
| --- | --- |
| Routine patch or minor with limited scope | Relevant existing checks from `Makefile.ps1`. A frontend dependency must pass lint, typecheck/build and the relevant frontend tests. A backend dependency must pass lint/typecheck and tests at the boundary it affects. |
| Polars, Python, Node/npm, TypeScript, authentication or database client | One dependency family per PR. Run the relevant full existing gate for shared changes and the targeted end-to-end smoke test. For Polars, use exact row, key, coverage and diagnostic checks plus the existing numeric tolerance with the bounded two-member import. Run that workload serially. |
| Base image, PostgreSQL or Redis | Build the affected image, run startup and integration checks, and verify the deployed configuration. Compare digests and keep the previous release available. A stateful major upgrade needs a separate migration and tested recovery plan against a disposable copy. |

Start with human merge approval for every update. Allow automatic merge later only for an explicit list of low-impact patches after several clean cycles, a protected branch with required checks, and a green report against the final PR revision. Keep major upgrades, behavior-critical packages, toolchain changes and image updates under review. Treat 0.x minor changes as potentially breaking and assess actual compatibility. The bot opens PRs and has no production credentials or deployment authority.

Block a dependency PR that introduces an applicable high-risk vulnerability, a failing required check or an unreviewed compatibility change. Triage the initial baseline separately so unrelated PRs can still move. Record any temporary exception with the advisory, affected version and exposure, mitigation, named owner and expiration date. Use one backlog list for findings and EOL dates. A vulnerability-free report covers known findings in the scanned scope and database version.

### First rollout

The CI maintainer confirms a runner, the protected target branch, registry access and ownership of scheduled checks. The local scan baseline and Renovate dry run are accepted. The hosted pilot must still run the existing relevant checks and demonstrate visible failure outcomes. Daily scans and weekly proposals remain pending hosted validation. [Existing CI dependency](theiss-roadmap.md#repository-test-workflow) · [Qualified checks](75-clean-checkout-gate-merge-review.md)

## M03 dependency maintenance and CI/CD rollout

| Task | Status and owner | Outcome |
| --- | --- | --- |
| [208](../../tasks/done/208-add-repeatable-dependency-and-image-scans_DONE.yaml) | Accepted through `b894c5c9`. | The local Trivy command covers three locks and five images. The baseline reports findings and the empty-cache offline run reports unavailable. [Baseline](../../research/208-scan-baseline/summary.md) |
| [209](../../tasks/done/209-configure-renovate-update-proposals_DONE.yaml) | Accepted through `55ed2709`. | Local policy and discovery are verified. Security proposals bypass the routine window and age floor. [Receipt](../../research/209-renovate-policy/extract-receipt.md) |
| [248](../../tasks/done/248-prepare-github-actions-pr-checks_DONE.yaml) | Accepted locally. | Draft the first PR workflow for the GitHub origin and map the existing local commands. |
| [234](../85-multi-task-batch-210-252.md) | Accepted locally at `7220a69e`. | Add configuration and contract checks to the first PR workflow. |
| [210](../../tasks/todo/210-wire-dependency-checks-tests-and-release-gate-into-ci.yaml) | Codex after the maintainer-run pilot. Local prerequisites accepted. | Verify hosted PR checks and required branch rules. |
| [251](../../tasks/done/251-add-read-only-dependency-maintenance-workflow_DONE.yaml) | Accepted at `233d619c`. | Keep the scanner jobs. Make the weekly artifact report available updates. |
| [252](../../tasks/todo/252-qualify-release-images-and-rollback.yaml) | After 210 and maintainer registry/rollback inputs. | Qualify the tested release image digests and exercise isolated rollback. |

Keep `IMAGE_TAG` as the operational selector. The registry must enforce tag immutability. Release qualification records each registry digest and verifies the pulled images against that record before migration or service recreation. Keep the previous qualified digest set for rollback. The isolated pilot qualifies a separate baseline if there is no prior release. Task 210 verifies the hosted PR pilot and branch rules. Task 252 owns the registry and rollback requirements. Tasks 248 and 234 contribute to one PR workflow.

### Hosted CI prerequisites and rollout

On 2026-12-05 GitHub authenticated GH_READ_TOKEN and returned HTTP 200 for
repository contents and the Actions workflow list. GitHub reported zero
workflows. This verifies read access. Token grants are controlled in GitHub.
The maintainer confirms Actions availability, runner and target branch before
the pilot.

| Stage | DeepSeek delivers | Maintainer provides |
| --- | --- | --- |
| PR workflow 248 | Workflow draft, lock-based setup, Compose lifecycle, backend `test-all`, frontend checks, migration drift and local evidence | No hosted access needed for the draft |
| Configuration checks 234 | Add offline drift, generated contracts and applicable rendered overrides to the 248 workflow | Review alongside 248 |
| Hosted pilot 210 | Codex verifies the hosted receipts through read-only access | Publish 248 and 234 together, run passing and failing cases, and configure required checks |
| Scheduled maintenance 251 | Dependency PR scan, daily Trivy scan and weekly read-only Renovate proposal report | Review and enable schedules on the default branch |
| Release qualification 252 | Build once, scan and smoke-test exact images, check runtime overrides, record digests and exercise isolated rollback | Approved registry with immutable release tags, maintainer-owned publish/pull access and an isolated rollback baseline |

Start with a standard GitHub-hosted Ubuntu VM and the existing Compose test
PostgreSQL and Redis. Validate available disk, Docker Compose and the qualified
toolchain in the pilot. The PR pilot needs no deployment registry or production
credentials. Require actual named checks in the branch ruleset after they run.
Scheduled workflows need the default branch, which may differ from the branch
protected for the PR pilot. Record maintainer decisions and pilot URLs in this
plan. See [runner selection](https://docs.github.com/en/actions/how-tos/write-workflows/choose-where-workflows-run/choose-the-runner-for-a-job),
[required checks](https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-rulesets/available-rules-for-rulesets#require-status-checks-to-pass-before-merging)
and [scheduled events](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#schedule).

Agents use the local checkout and maintainer-provided run receipts. If remote
reads are needed, use a separate repository-scoped read-only credential. Keep
the maintainer account, browser session and writable credentials outside the
agent environment. The maintainer owns all remote changes and registry writes.
PR checks use `contents: read` and `persist-credentials: false`. Weekly
Renovate reports need no PR writer. A maintainer can opt in to automated PRs
later through a separate bot identity. See [GitHub token scopes](https://docs.github.com/en/authentication/keeping-your-account-and-data-secure/managing-your-personal-access-tokens)
and [workflow permissions](https://docs.github.com/en/actions/reference/workflows-and-actions/workflow-syntax#permissions).

## M04 first controlled upgrade

[Task 236](../../research/236-nginx-edge-qualification/qualification.md) is accepted at merge `da4919c5`. The amd64 edge preserved assets, API proxying, health and CSP in the composed smoke check. Switching back to the previous image was exercised. One advisory database reported 80 HIGH/CRITICAL rows on the baseline and 13 on the candidate. The 13 candidate rows cover nine advisories and all list a fixed package version. Review a confirmed upstream image rebuild with those fixes before replacing the pin again. The narrow nginx Renovate rule remains gated on required hosted edge checks under 210. [Qualification and advisory evidence](../../research/236-nginx-edge-qualification/qualification.md)

Task 237 was deleted by its own implementing commit `c923065c`; it is ready for DeepSeek with Codex verification. Qualify the Node 24 LTS builder and dev image with the bundled npm, both current lockfiles and the generated OpenAPI type check delivered under C01. The owned local build and test run can proceed while 210 awaits hosted inputs. Production promotion and automated image updates keep their existing boundaries.

Use the task 208 baseline as the security triage backlog. The Tech Lead owns applicability and remediation decisions for the Python and frontend findings independently of nginx. Prioritize supported fixes according to affected functionality and deployed exposure.

## M05 Polars compatibility and deferred upgrade review

[Task 239](../../research/249-polars-2-2-0-adoption.md) retired the unused dtype conversion inside `CSVLoader` and qualified Polars 2.2.0. The shipping lock now resolves 2.2.0. [Task 249](../../research/249-polars-2-2-0-adoption.md) is accepted at 916ae5ef. The lock, scoped checks and bounded Theiss pair are recorded in the [adoption receipt](../../research/249-polars-2-2-0-adoption.md).

The managed Theiss processor and the legacy worker's explicit date-format path already use `strptime`. Both production loader constructions omit `column_types`. The worker consumes persisted `column_types` itself and passes them to `DataValidator`. Keep those live contracts. The module-level async wrapper has no repository consumer. The offset difference demonstrated by the direct parser probe belongs to the retired path. Both local `_18` and `_19` gzip files match the 187 hashes. Keep the existing bounded managed-import comparison and resource checks for the 2.x lazy engine changes. [Polars migration guide](https://docs.pola.rs/releases/upgrade/2/) · [207 probe records](../../research/207-dependency-and-toolchain-compatibility/probes.md)

### Disposition of the 207 deferred candidates

Reviewed against the current call sites and available upstream and audit evidence. This review adds one local temporal semantics probe. Each remaining candidate test is recorded in the table.

| Candidate | Confirmed constraint and next useful check |
| --- | --- |
| Polars 2.2 | The unused loader casts fail for Date and Datetime. Task 239 removes their branch and verifies active date paths and one bounded real import. |
| Legacy CSVLoader temporal support | Only the unused async wrapper can pass declared types into CSVLoader in source. Retire the duplicate loader conversion. Preserve configured transformations in the worker, package preprocessing and validator checks. |
| Polars 1.44.2 | A possible smaller 1.x step. A run against the current tests is pending. Check it only if the 2.2 candidate remains blocked and the intermediate update has a reason to ship. |
| TypeScript 7 | The direct 7.0.2 install built successfully and failed during type-aware ESLint loading. The two-compiler host probe passed. The currently published typescript-estree native path is experimental and targets 7.1; the original compiler peer remains below 6.1. Keep the current single compiler until the supported path clears lint, build, tests and the OpenAPI drift check on the qualified image. [TypeScript announcement](https://devblogs.microsoft.com/typescript/announcing-typescript-7-0/) · [Parser peer requirements](https://github.com/typescript-eslint/typescript-eslint/blob/main/packages/typescript-estree/package.json) |
| Node 26 and npm 12 | Separate runtime choices. Node 24 meets the known frontend engine floor. Task 237 tests its bundled npm on both existing lockfiles. A later npm 12 probe should test the same supported Node line where npm's engines permit it, and cover clean installs, native packages and lockfile stability. The 207 audit ran neither candidate. |
| Redis server 8 | Redis documents a supported standalone upgrade from 7.x. Task 242 starts from an empty dev volume and tests new job persistence and restart behavior with the accepted RQ version. Redis 8.2 is an Extended release. License options remain relevant to a later distribution decision. [Support table](https://redis.io/docs/latest/operate/oss_and_stack/install/version-mgmt/) · [License options](https://redis.io/legal/licenses/) · [Standalone upgrade](https://redis.io/docs/latest/operate/oss_and_stack/install/upgrade/standalone/) |
| PostgreSQL 19 | Existing clusters need a major migration. The approved dev upgrade in task 240 starts with an empty cluster and checks role bootstrap and Alembic to head. asyncpg 0.32 advertises 19 support. The production server stays on its existing line. [PostgreSQL migration](https://www.postgresql.org/docs/19/release-19.html#RELEASE-19-MIGRATION) · [asyncpg releases](https://github.com/MagicStack/asyncpg/releases) |
| RQ 3.0.1 | Its Redis version floor allows the current server line. mkobi relies on worker registration keys and heartbeat TTLs, job state and duplicate delivery recovery. Task 241 keeps the server fixed and tests real worker startup, enqueue/deduplication, timeout and restart recovery with new jobs. [RQ package](https://pypi.org/project/rq/3.0.1/) |
| Frontend Plotly.js 4 | The React wrapper currently resolves `plotly.js` and managed export separately imports `plotly.js-dist-min` and calls `toImage()`. Task 243 upgrades both after the Node 24 builder and checks Vite loading, real charts, PNG and PDF. Python Plotly is outside its scope. [Plotly.js migration guide](https://plotly.com/javascript/guides/migrating-to-v4/) |
| react-dropzone 20 and @hookform/resolvers 7 | Dropzone v20 requires Node 22, so 237 addresses the engine floor. Then check actual file selection, drag and drop, rejected files and the server-provided maxFiles. Some current unit checks mock `useDropzone`. Forms use the Zod resolver with compatible declared peers. Check valid and invalid submit flows after a standalone resolver bump. There is also an in-range 5.x candidate from 207. [Dropzone releases](https://github.com/react-dropzone/react-dropzone/releases) · [Resolver releases](https://github.com/react-hook-form/resolvers/releases) |
| Ruff 0.17 and mypy 2.4 | Dev-only. mypy updates `librt` and `ast-serialize`, and 207 found suitable wheels. A candidate lint/typecheck diff establishes the actual effort. Start with the existing settings and test each tool separately. |
| Debian trixie | The project uses Bookworm in the Python base and apt sources. Debian 12 LTS runs to June 2028 on the listed architectures. Confirm coverage for required system packages when refreshing Bookworm. A trixie trial must verify native package names, wheel builds, `libmagic` and image startup. [Debian Bookworm lifecycle](https://www.debian.org/releases/bookworm/) |

SQLAlchemy 2.1 is a separate recommended group from 207. Its asyncio dependency can be made explicit with `sqlalchemy[asyncio]`. mkobi already selects asyncpg in its database URL. Verify the manifest change with a clean install and database tests when scheduling it. FastAPI's API and multipart behavior can be qualified separately from the ORM upgrade. [SQLAlchemy 2.1 asyncio installation](https://docs.sqlalchemy.org/en/21/orm/extensions/asyncio.html#asyncio-platform-installation-notes)

## M06 development database, broker and frontend upgrades

The approved development cutover starts PostgreSQL and Redis with fresh volumes and uses new RQ jobs. No existing dev database or queue compatibility is needed. Production server changes and updates to the hosted release process remain separate. The frontend upgrade preserves current chart and export behavior.

| Task | Readiness | Scope |
| --- | --- | --- |
| 240 | Accepted | PostgreSQL 19 in dev/test on fresh storage, with migration and bounded import evidence. Production stays on PostgreSQL 18. |
| 241 | Accepted | RQ 3.0.1 with delivery, timeouts and recovery qualified on Redis 7.4. |
| 242 | Accepted | Redis 8.2.12 in dev/test. Production stays on Redis 7.4. |
| 243 | Runtime qualified | The two Plotly v4 paths are shipped. The real managed PDF export criterion was accepted under 250. |
| 250 | Accepted at `49e0f6cc` ([plan 85 completion entry](../85-multi-task-batch-210-252.md)) | Trace the independently reproduced PDF refusal on the bounded production-profile fixture. Dense development export and production PNG generation passed. |

The task files for 240, 241, 242, 243 and 250 were deleted by the retention commit `28ad617c`; their
identifiers above are therefore plain text and their acceptance records are the commit history, not a task file.

Codex verifies each task. Prefer qualifying RQ on Redis 7.4 before changing the dev broker. The two qualifications can be staged independently. Run Docker builds, imports and shared dev cutovers serially so one candidate cannot change the resource or version baseline for another.

For 216, the runtime already carries a published 7-archive PostgreSQL 19 dashboard
(`c99367a3-46d2-40b7-9642-a679a4a5170b`, batch `f6bc5419-…`, 1,523,149 aggregate rows, 11 charts), so
repopulating the 35-file inventory is no longer the first step. Run both timing arms on that fixture or
on a documented rebuild, at one PostgreSQL version and one set of resource limits. The earlier PG18
measurements provide historical context for the new pair.

## Direct dependency inventory

| Scope | Declared requirement | Resolved version |
| --- | --- | --- |
| Python runtime | `aiofiles>=25.1.0` | `25.1.0` |
| Python runtime | `alembic>=1.18.4` | `1.18.4` |
| Python runtime | `asgiref>=3.11.1` | `3.11.1` |
| Python runtime | `asyncpg>=0.30.0` | `0.31.0` |
| Python runtime | `bcrypt>=5.0.0` | `5.0.0` |
| Python runtime | `email-validator>=2.3.0` | `2.3.0` |
| Python runtime | `fastapi>=0.110.0` | `0.136.3` |
| Python runtime | `httpx>=0.28.1` | `0.28.1` |
| Python runtime | `platformdirs>=4.0.0` | `4.10.0` |
| Python runtime | `plotly>=5.20.0` | `6.8.0` |
| Python runtime | `polars>=0.20.16` | `1.41.2` |
| Python runtime | `pydantic-settings[yaml]>=2.2.1` | `2.14.1` |
| Python runtime | `pydantic>=2.6.4` | `2.13.4` |
| Python runtime | `pyjwt>=2.12.1` | `2.13.0` |
| Python runtime | `python-jose>=3.3.0` | `3.5.0` |
| Python runtime | `python-magic>=0.4.27` | `0.4.27` |
| Python runtime | `python-multipart>=0.0.26` | `0.0.32` |
| Python runtime | `redis>=7.4.0` | `8.0.0` |
| Python runtime | `requests>=2.33.1` | `2.34.2` |
| Python runtime | `rq>=2.8.0` | `2.9.1` |
| Python runtime | `sqlalchemy>=2.0.29` | `2.0.50` |
| Python runtime | `tenacity>=9.1.4` | `9.1.4` |
| Python runtime | `uvicorn>=0.29.0` | `0.49.0` |
| Python dev/test | `mypy>=1.10.0` | `2.1.0` |
| Python dev/test | `pytest-asyncio>=1.3.0` | `1.4.0` |
| Python dev/test | `pytest-cov>=5.0.0` | `7.1.0` |
| Python dev/test | `pytest-mock>=3.15.1` | `3.15.1` |
| Python dev/test | `pytest-xdist>=3.0.0` | `3.8.0` |
| Python dev/test | `pytest>=9.0.0` | `9.1.0` |
| Python dev/test | `ruff>=0.15.1` | `0.15.17` |
| Python dev/test | `testcontainers[postgres,redis]>=4.0.0` | `4.14.2` |
| Python dev/test | `types-aiofiles>=25.1.0.20260508` | `25.1.0.20260518` |
| Python dev/test | `types-pyyaml>=6.0.12.20260408` | `6.0.12.20260518` |
| Python dev/test | `types-requests>=2.33.0.20260408` | `2.33.0.20260518` |
| Python dev/test | `watchfiles>=1.0.0` | `1.2.0` |
| Python build | `setuptools>=61.0` | Build isolation |
| Python build | `wheel>=0.37.1` | Build isolation |
| Root tools | `@types/js-yaml ^4.0.9` | `4.0.9` |
| Root tools | `@types/node ^25.7.0` | `25.7.0` |
| Root tools | `js-yaml ^4.1.1` | `4.1.1` |
| Root tools | `ts-morph ^28.0.0` | `28.0.0` |
| Root tools | `ts-node ^10.9.2` | `10.9.2` |
| Root tools | `tsx ^4.21.0` | `4.21.0` |
| Root tools | `typescript ^6.0.3` | `6.0.3` |
| Frontend runtime | `@emotion/react ^11.14.0` | `11.14.0` |
| Frontend runtime | `@emotion/styled ^11.14.1` | `11.14.1` |
| Frontend runtime | `@hookform/resolvers ^5.2.2` | `5.2.2` |
| Frontend runtime | `@mui/icons-material ^9.0.0` | `9.0.0` |
| Frontend runtime | `@mui/material ^9.0.0` | `9.0.0` |
| Frontend runtime | `@mui/x-data-grid ^9.0.4` | `9.0.4` |
| Frontend runtime | `@mui/x-date-pickers ^9.0.4` | `9.0.4` |
| Frontend runtime | `@tanstack/react-query ^5.100.9` | `5.101.0` |
| Frontend runtime | `axios ^1.20.0` | `1.21.1` |
| Frontend runtime | `date-fns ^4.1.0` | `4.1.0` |
| Frontend runtime | `pdfmake 0.3.13` | `0.3.13` |
| Frontend runtime | `plotly.js-dist-min ^3.5.1` | `3.5.1` |
| Frontend runtime | `react ^19.2.5` | `19.2.5` |
| Frontend runtime | `react-dom ^19.2.5` | `19.2.5` |
| Frontend runtime | `react-dropzone ^15.0.0` | `15.0.0` |
| Frontend runtime | `react-hook-form ^7.75.0` | `7.75.0` |
| Frontend runtime | `react-hot-toast ^2.6.0` | `2.6.0` |
| Frontend runtime | `react-plotly.js ^2.6.0` | `2.6.0` |
| Frontend runtime | `react-router-dom ^7.18.2` | `7.18.7` |
| Frontend runtime | `zod ^4.6.6` | `4.6.7` |
| Frontend dev | `@eslint/js ^10.0.1` | `10.0.1` |
| Frontend dev | `@tanstack/react-query-devtools ^5.100.9` | `5.101.0` |
| Frontend dev | `@testing-library/jest-dom ^6.9.1` | `6.9.1` |
| Frontend dev | `@testing-library/react ^16.3.2` | `16.3.2` |
| Frontend dev | `@testing-library/user-event ^14.6.1` | `14.6.1` |
| Frontend dev | `@types/node ^24.12.2` | `24.12.2` |
| Frontend dev | `@types/plotly.js ^3.0.10` | `3.0.10` |
| Frontend dev | `@types/react ^19.2.14` | `19.2.14` |
| Frontend dev | `@types/react-dom ^19.2.3` | `19.2.3` |
| Frontend dev | `@vitejs/plugin-react ^6.0.1` | `6.0.1` |
| Frontend dev | `@vitest/coverage-v8 ^4.1.7` | `4.1.7` |
| Frontend dev | `eslint ^10.2.1` | `10.3.0` |
| Frontend dev | `eslint-plugin-react-hooks ^7.1.1` | `7.1.1` |
| Frontend dev | `eslint-plugin-react-refresh ^0.5.2` | `0.5.2` |
| Frontend dev | `globals ^17.5.0` | `17.6.0` |
| Frontend dev | `jsdom ^29.1.1` | `29.1.1` |
| Frontend dev | `typescript ~6.0.2` | `6.0.3` |
| Frontend dev | `typescript-eslint ^8.58.2` | `8.59.2` |
| Frontend dev | `vite ^8.0.10` | `8.0.10` |
| Frontend dev | `vitest ^4.1.6` | `4.1.7` |
