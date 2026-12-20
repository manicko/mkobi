# Read-only agent access to GitHub Actions evidence

**Task 521 — Batch 505 — PERF-03 — OBJ-032**
**Actor:** implementor — **Date:** 2026-12-20
**Revision observed:** `f7cd7e583293a04670004c2811415e78daa29e3e`
**Qualification procedure:** [docs/99-reference/agent-verification-playbook.md](../../docs/99-reference/agent-verification-playbook.md), Recipe 17

Task 521 qualifies the Product Owner-provided `GH_READ_TOKEN` as a read-only
evidence credential and demonstrates reading a completed
`performance-qualification` run. It adds no helper or collector: the `gh` CLI
already reads runs, jobs, logs and artifacts. No write action was attempted and
no token value was printed, logged or stored.

## Environment and credential handling

- `GH_READ_TOKEN` is present in the agent shell environment (inherited from the
  Product Owner's system environment); the value was never printed or stored.
- The credential was mapped to process-local `GH_TOKEN` only inside a single
  PowerShell process per command group, only for the explicit repository
  `manicko/mkobi`, and the local variable was removed in a `finally` block after
  each group. Every check confirmed `GH_TOKEN` was absent afterwards
  (`token_after=False`).
- No stored `gh auth` credential was used or modified. No `gh auth` subcommand
  was run. There was no write probe and no push, dispatch, rerun, cancel,
  workflow edit or secret operation.
- Read requests succeeded with fine-grained **Actions Read** (run list, run
  metadata, jobs, artifacts, run log) and **Contents Read** (repository metadata
  and workflow file content). During interactive environment inspection only
  variable names were displayed: `GH_READ_TOKEN` (inherited) and a process-local
  `GH_TOKEN`; values were never shown.

## Remote run and metadata

Read from `repos/manicko/mkobi/actions/runs/50656923356` and its `/jobs` and
`/artifacts` endpoints on 2026-12-20 (all exit code `0`):

| Field | Value |
|---|---|
| Repository | `manicko/mkobi` |
| Workflow | `performance-qualification` (`.github/workflows/performance-qualification.yml`, workflow id `461592967`) |
| Event | `workflow_dispatch` |
| Ref / branch | `refs/heads/main` / `main` |
| Head / dispatched SHA | `f7cd7e583293a04670004c2811415e78daa29e3e` |
| Run ID | `50656923356` |
| Run attempt | `1` |
| Actor / triggering actor | `manicko` / `manicko` |
| Status / conclusion | `completed` / `success` |
| Created / started | `2026-12-20T17:29:29Z` / `2026-12-20T17:29:29Z` |
| Updated / completed | `2026-12-20T17:30:20Z` (job completed `2026-12-20T17:30:19Z`) |
| Run URL | https://github.com/manicko/mkobi/actions/runs/50656923356 |
| Job ID / name | `156310853758` / `performance-qualification` |
| Job labels / runner group | `ubuntu-24.04` / `GitHub Actions` |
| Runner name | `GitHub Actions 1000000791` |
| Job status / conclusion | `completed` / `success` |

Every step of the job concluded `success`: Set up job; Validate dispatch inputs;
Check out the workflow revision; Check out the disposable revision origin; Set
up uv; Verify the toolchain contract; Provision the local `.env` file; Install
the locked Python environment; Suitability and boot check; Run approved
qualification mode; Clean up qualification resources; Upload sanitized
qualification artifacts; Post Set up uv; Post Check out the disposable revision
origin; Post Check out the workflow revision; Complete job. There was no
failure step.

`gh run list --repo manicko/mkobi --workflow performance-qualification.yml
--event workflow_dispatch --commit f7cd7e583293a04670004c2811415e78daa29e3e
--limit 5` returned exactly this one run: ID `50656923356`, attempt `1`,
`headSha` `f7cd7e583293a04670004c2811415e78daa29e3e`, `status` `completed`,
`conclusion` `success`, `event` `workflow_dispatch`, `workflowName`
`performance-qualification`, started `2026-12-20T17:29:29Z`, updated
`2026-12-20T17:30:20Z`.

## Artifact evidence

From `repos/manicko/mkobi/actions/runs/50656923356/artifacts`:

| Field | Value |
|---|---|
| Artifact name | `performance-qualification-smoke-50656923356-1` |
| Artifact ID | `17378796211` |
| Size | `8227` bytes |
| API digest | `sha256:dd303d6d3c641b3d7d319b86d6d7bf65f43d15eb3335f2d482376d72ad1bb373` |
| Expired | `false` (`expires_at` `2026-12-27T17:30:14Z`) |
| Created | `2026-12-20T17:30:15Z` |

The sanitized artifact (`gh run download 50656923356 --repo manicko/mkobi -D
.ai/tmp/521/run-50656923356`) is present read-only as ignored scratch evidence
at `.ai/tmp/521/run-50656923356/performance-qualification-smoke-50656923356-1/`
and was hashed with `Get-FileHash -Algorithm SHA256`:

| Present file | Size (bytes) | SHA-256 |
|---|---:|---|
| `dispatch.json` | 502 | `caec3f671a06b02a7b61adedd98fabfec7374c7530516203f41bcdebb8b8cc35` |
| `result.json` | 31540 | `780f2937846027aa0a6a389e9f2093cf776fe57e5a32b0ae36803d506d288d62` |
| `suitability.json` | 9622 | `f22a2b23c2cc34a41cd9bf4e179f9a5428a251c1d7f9c0425c3353a1dda29251` |

The present file set is exactly `dispatch.json`, `suitability.json` and
`result.json`; smoke cleanup is recorded inside `result.json` in this run. The
run log was captured in scratch only as
`.ai/tmp/521/run-50656923356.log` (101667 bytes, SHA-256
`27c05fec259e63590fd19f6538eef55fa10ba4bc48c3936319357e501481ed65`). A fresh
`gh run view 50656923356 --repo manicko/mkobi --log` exited `0` and returned the
same 766 log lines, with per-line BOM/encoding differences from PowerShell
redirection only; the recheck scratch file was deleted.

## Evidence checks from the artifact

- `dispatch.json`: `status: valid`, `mode: smoke`, `dispatch_sha` and
  `revision_sha` both `f7cd7e583293a04670004c2811415e78daa29e3e`, `error_codes`
  `[]`, `errors` `[]`. The dispatch is valid and bound to the exact revision.
- `suitability.json`: `verdict: passed`, `passed: true`, `failures: []`; runner
  class `github-hosted`, policy `hosted`, OS Linux, image os `ubuntu24`, image
  version `20261129.29.1`, python `3.12.3`, `GITHUB_ACTIONS` true. All
  suitability checks passed, including workflow identity, repository identity,
  dispatch event/ref, revision binding, resource envelopes and production
  parity; 4 CPUs, ~15.6 GB available memory and ~86 GiB free scratch/Docker disk
  were measured.
- `result.json`: `status: passed`, `exit_code: 0`, `mode: smoke`,
  `capacity_claim: none`; revision `f7cd7e583293a04670004c2811415e78daa29e3e`;
  `run.status: passed`, `run.failures: []`.
  - Synthetic correctness oracle passed: `observed_count: 2000` (expected
    2000) and `observed_sum: 2001000` (expected 2001000).
  - Refusals passed: PostgreSQL division-by-zero refused as expected and Redis
    wrong-auth refused as expected.
  - Production parity recorded PostgreSQL `postgres_version_num: 180006`
    (`max_connections: 100`, `superuser_reserved_connections: 3`) and declared
    limits for db/redis/app/worker; the smoke starts only `db` and `redis` and
    records that deviation honestly.
  - Noise: `stable: true`, `status: stable`; 7 measured timing samples and 2
    warmups; A/A probe drift `0.011152` (~1.1%) below the 5% rule; host duty
    cycle drift `0.0`. Smoke timings are spaced suitability evidence and never
    capacity evidence.
  - Cleanup: `passed: true`, `failures: []`; compose removed with containers,
    networks and volumes absent; database dropped with absence verified; owned
    filesystem paths (`run_dir`, `staging_dir`, `secret_dir`) removed and
    verified; no kept paths or ownership conflicts.
- No GH token value or secret value appears in the artifact files or this report.
  A scan for `ghp_`, `github_pat_`, `GH_TOKEN` and `GH_READ_TOKEN` in the three
  JSON files found no matches.

## Negative sample and not-success rules

An absent run ID was used as a harmless negative sample:

```powershell
gh api repos/manicko/mkobi/actions/runs/999999999999
```

Observed: `gh: Not Found (HTTP 404)`, body
`{"message":"Not Found","documentation_url":"https://docs.github.com/rest/actions/workflow-runs#get-a-workflow-run","status":"404"}`,
exit code `1`. An absent or inaccessible run is reported as such and is never
success.

Queued, skipped, cancelled, absent, stale, mismatched-revision,
mismatched-attempt or inaccessible evidence is not success. A mismatch is
reported with the exact trigger/PO action or the exact missing read scope; the
credential is never used to dispatch, rerun or cancel, and no run is started or
modified with it.

## Commands actually run and exit codes

All `gh` commands used process-local `GH_TOKEN` set from `GH_READ_TOKEN` for the
explicit repository and removed the local variable afterwards. No command
printed the token value.

| Command (abbreviated) | Exit | Result |
|---|---:|---|
| `gh run list ... --json ...,runAttempt,...` | 1 | CLI rejected unknown JSON field `runAttempt` (no remote write; no data exposed) |
| `gh run list --repo manicko/mkobi --workflow performance-qualification.yml --event workflow_dispatch --commit f7cd7e58... --limit 5 --json databaseId,headSha,status,conclusion,event,workflowName,attempt,url,startedAt,updatedAt,displayTitle` | 0 | One matching run: `50656923356`, attempt `1`, completed/success |
| `gh api repos/manicko/mkobi/actions/runs/50656923356 --jq '{...}'` | 0 | Metadata matched dispatched SHA, ref, attempt, actor and success |
| `gh api repos/manicko/mkobi/actions/runs/50656923356/jobs --jq '...'` | 0 | Job `156310853758` on `ubuntu-24.04`; every step `success` |
| `gh api repos/manicko/mkobi/actions/runs/50656923356/artifacts --jq '...'` | 0 | Artifact `17378796211`, size 8227, digest above, not expired |
| `gh api repos/manicko/mkobi --jq '{full_name, default_branch, visibility}'` | 0 | `manicko/mkobi`, default branch `main` (Contents Read / repo metadata) |
| `gh api repos/manicko/mkobi/contents/.github/workflows/performance-qualification.yml --jq '{name, path, size, type}'` | 0 | File `performance-qualification.yml`, 16357 bytes (Contents Read) |
| `gh api repos/manicko/mkobi/contents/.github/workflows/performance-qualification.yml --jq '.content \| length'` | 0 | Base64 content length `22176` (Contents Read) |
| `gh run view 50656923356 --repo manicko/mkobi --log > .ai/tmp/521/run-50656923356.recheck.log` | 0 | 766 lines matching the scratch log; recheck file removed |
| `gh api repos/manicko/mkobi/actions/runs/999999999999` | 1 | Negative sample: HTTP 404 Not Found |
| `gh api repos/manicko/mkobi/actions/runs/999999999999 --jq '.message'` | 1 | Negative sample: HTTP 404 Not Found |
| `Get-FileHash` on each extracted artifact file and on the scratch log | 0 | SHA-256 values recorded above |
| JSON scan for `ghp_`, `github_pat_`, `GH_TOKEN`, `GH_READ_TOKEN` in artifacts | no matches | No credential material in artifacts |

After every command group, `Remove-Item Env:GH_TOKEN` ran and the process-local
`GH_TOKEN` was absent; no token value is retained in the shell, repository,
scratch or this report.

## Conclusion

Read-only access is validated and completed-run evidence retrieval is
demonstrated with `GH_READ_TOKEN`: the exact-revision run, its job/step
conclusions, sanitized artifact digest and file hashes, run log hash and a
known negative sample were all retrieved using harmless read requests only. No
read-only permission gap was found (Actions Read and Contents Read both
succeeded), no helper or collector was added, no token value was exposed or
retained, and the procedure is documented in Recipe 17 of the agent
verification playbook.
