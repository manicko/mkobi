# Task 209 - Renovate extraction and lookup receipt

Hand-authored summary of the local discovery run for `renovate.json`. It records
what the pinned CLI reported, so the claims in
`docs/10-deployment/dependency-maintenance.md` can be checked without the
transient trace logs that produced them.

## Tool and host

- CLI: `renovate@45.13.1`, invoked as `npx --yes --package renovate@45.13.1 renovate ...`.
  This is the validated CLI version; it is not a project dependency and does not
  appear in `package.json` or either lockfile.
- Environment used for the extraction and lookup receipts: Node `24.23.0`.
- Environment used for the validator transcripts: the host Node `24.15.0`. The
  validator exits `0` there; the extraction run does not, exiting `1` with
  `ERROR: Unsupported node environment detected. Please update your node version.`
  (see `.ai/research/209-renovate-policy/` neighbours and the document's toolchain
  section). `renovate@45.13.1` declares `engines.node` `^24.22.3 || ^26.13.1`.
- All runs used `--platform=local`, so the working tree was the repository and no
  token, branch or pull request was involved.

## Extraction result

Command:

```powershell
npx --yes --package renovate@45.13.1 renovate --platform=local --dry-run=extract
```

Exit `0`. `INFO: Dependency extraction complete` reported:

| Manager | Package files | Dependencies |
| --- | --- | --- |
| `docker-compose` | 4 | 4 |
| `dockerfile` | 2 | 13 |
| `npm` | 2 | 47 |
| `pep621` | 1 | 80 |
| total | 9 | 144 |

Package files, in the order the CLI listed them:

- `docker-compose`: `docker/docker-compose.b07.override.yml`,
  `docker/docker-compose.override.yml`, `docker/docker-compose.test.yml`,
  `docker/docker-compose.yml`.
- `dockerfile`: `docker/Dockerfile`, `docker/Dockerfile.frontend.dev`.
- `npm`: `package.json` with `package-lock.json`, `frontend/package.json` with
  `frontend/package-lock.json`.
- `pep621`: `pyproject.toml` with `uv.lock`.

The two override Compose files extract no dependencies; the four `docker-compose`
dependencies come from `docker-compose.yml` and `docker-compose.test.yml`.
`uv.lock` is not a separate manager: `pep621` marks those dependencies with
`depType: uv.lock`.

## Lookup counters

Command:

```powershell
LOG_LEVEL=trace npx --yes --package renovate@45.13.1 renovate --platform=local --dry-run=lookup
```

Exit `0`.

| Counter | Value |
| --- | --- |
| Disabled updates filtered before lookup | `2` (`Filtered out 2 disabled update(s). 49 update(s) remaining.`) |
| Branches returned | `40` (`Returning 40 branch(es)`) |
| Datasource cache, `pypi` (`https://pypi.org/pypi`) | `hit: 41`, `miss: 2`, `set: 2`, `skip: 0` |
| Datasource cache, `npm` (`https://registry.npmjs.org`) | `hit: 0`, `miss: 0`, `set: 0`, `skip: 45` |
| HTTP hosts | `api.github.com` 1, `pypi.org` 2, `registry.npmjs.org` 10; `requests: 13` |
| Repository timing (ms) | `init 3029`, `onboarding 0`, `extract 2668`, `lookup 16657`, `update 0`, total `22372` |
| Repository problem | `⚠️ WARN: Rate limit exceeded for api.github.com, as no hostRules set for this host. Please set a GITHUB_COM_TOKEN` |

There is no `docker` datasource bucket: the image and toolchain tags held by
`enabled: false` are disabled before any registry lookup, and the held
dependencies appear in the update list with `skipReason: disabled`. The nine
Dockerfile OS packages carry `skipReason: unspecified-version` because the
Dockerfile pins no version, and npm lock entries inside their range carry
`skipReason: lockfile-only`.

## Validator transcripts

`validator.txt`, `validator-strict.txt` and `validator-repoconfig.txt` hold the
verbatim `INFO` output of three separate invocations. Each ends with
`INFO: Config validated successfully against 1 file(s)` and exit `0`.

- `validator.txt` - `INFO: Validating renovate.json` (default invocation).
- `validator-strict.txt` - `INFO: Validating renovate.json as global config`
  (explicit-filename form).
- `validator-repoconfig.txt` - byte-identical to `validator.txt`. A `--strict` run
  against an already-valid configuration prints the same two `INFO` lines; that
  was re-checked on the host Node `24.15.0` while this receipt was written.

## Resolved security precedence

`security-precedence.log` holds the `generateBranchConfig` trace excerpts and the
pinned CLI implementation of the separate vulnerability budget. It is copied
verbatim; the trace log it was extracted from stays uncommitted (see below).

## What is deliberately not committed

The multi-megabyte trace products - `extract.log`, `extract-node-24.15.0.log`,
`lookup.log` and the extracted branch diff - stay in `.ai/tmp/209-evidence/`,
which is gitignored. This directory holds only what is needed to re-check the
numbers above: the resolved-configuration excerpt, the three validator
transcripts and this summary.

## Reproduction

Both drift questions are answered by re-running the two commands above with the
pinned CLI. The counts are point-in-time: extraction is deterministic for a given
working tree, while lookup counts depend on the advisory data and registry state
at run time.
