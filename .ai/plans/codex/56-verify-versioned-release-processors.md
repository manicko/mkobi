# Plan 56 — Bind the installed release check to the declared processor registration (task 135)

Status: proposed. Planner output; no source or test edits.
Owner: DeepSeek V4.1 Flash (implementor) · Codex (stage acceptance, reruns 129)
Created: 2026-11-16
Source task: [135](../../tasks/todo/135-verify-versioned-release-processors.yaml)
Source specification: [Codex review of 132–134 and installed qualification](55-managed-import-blank-cells.md#codex-review-of-132134-and-installed-qualification)
Source roadmap: [theiss-roadmap.md](theiss-roadmap.md) § B07
Depends on: 120, 122, 123 (done)
Blocks: [129](../../tasks/todo/129-requalify-null-aware-b07-candidate.yaml) → 047 → 098 → 028

---

## 0. Directory and numbering confirmation

- **Plans directory**: `.ai/plans/codex/` is correct. The source spec (`55-…`),
  the roadmap and the task `source_reference` all live here. Plans run `23 … 55`
  plus `theiss-roadmap.md`; `56` is free.
- **Working-tree state**: `135-verify-versioned-release-processors.yaml` is
  untracked (`??`); twelve `_DONE.yaml` files and the two plan/roadmap docs are
  modified but uncommitted. This plan is a **new** planning artefact and does not
  touch any of those. The implementor commits only the two graded files (§6).
- **Scope: exactly one task (135)**, two files. No other task pulled in. The YAML
  is not edited by this plan; description/AC discrepancies are attributed in §10.

---

## 1. Objective

Codex ran the offline release check on an exact Git archive of `19038507`. Wheel
build, offline install and source isolation passed, but the import stage returned
`passing: false` with an **empty identity**, even though MIME passed and the
installed manifest resolved `prepare_source_v2` (spec line 43; evidence:
`.ai/tmp/codex-129-19038507/installed/installed-release.json`,
sha256 `32eb98bb…`).

**Root cause (confirmed in code).** Task 123 introduced a versioned processor:
the Theiss manifest declares `processor: "theiss_v1"`, `processor_version: 2`
(`src/mkobi/dashboard_packages/theiss/manifest.json`), and the registry maps
`("theiss_v1", BLANK_NUMERIC_IS_NULL) → prepare_source_v2`
(`src/mkobi/dashboard_packages/registry.py`). The installed probe reports the
**resolved callable's `__name__`** (`PROBE_SCRIPT`, line 416:
`get_preprocessor(...).__name__` → `"prepare_source_v2"`), but the import stage
compares it against a hard-coded `PINNED_PROCESSOR = "prepare_source"`
(module line 99; comparison at `check_installed_release`, line 3527). v2 never
equals the v1 callable name, so `probe_ok` is false, the report verdict is not
`ok`, and `release_identity_document` refuses to emit an identity
(`passing` is false when `verdict != "ok"`). The same single-name pin is used a
second time by `parity_manifest` (line 4391) for the role-parity expectation,
so API and worker would be judged against the obsolete v1 callable.

**Required outcome.** Bind the evidence to the **declared registration**
(`processor` key + `processor_version`) taken from the pinned checkout's
validated manifest, plus the callable the installed code actually **resolves**
for that registration — never to one callable name. Carry the verified triple
into the passing installed evidence; derive the role-parity expectation from
that evidence, not from the pin. Then Codex can obtain attributable candidate
evidence in 129.

**Out of scope.** Production application and processor code, candidate rebuild,
real inputs, sizing approval (task YAML `out_of_scope`).

---

## 2. Current code facts (the starting point — no revert)

Single module: `tests/dashboard_packages/theiss_installed_release_check.py`
(5007 lines). Symbols that matter, by name:

- **Declared identity source.** The pinned checkout's manifest is validated by
  `load_dashboard_package("theiss")` (`src/mkobi/dashboard_packages/registry.py`),
  which returns `manifest.processor` + `manifest.processor_version`. The check
  module does **not** import this in-process today; it resolves it only inside the
  subprocess probe. `resource_digests(package_root)` + `PINNED_RESOURCES` already
  digest the checkout's pinned files, `manifest.json` included.
- **Installed probe.** `PROBE_SCRIPT` (line 396) is run by `guard_command` via
  `_probe`/`_probe_facts`; it already calls `load_dashboard_package("theiss")`
  and `get_preprocessor(manifest.processor, manifest.processor_version)`. It
  reports `package_key`, `package_version`, `processor` (**name only**),
  `resource_sha256` (declared resources + `manifest.json`), and identity facts.
- **Import verdict.** `check_installed_release` stage 4 builds `probe_ok` from
  `mime_verdict == "ok"`, `distribution_version`, `package_key`, resource counts,
  and `facts["processor"] == PINNED_PROCESSOR`; `_probe_detail` renders the
  refusal text; `stage_evidence(..., processor=..., ...)` records the raw name.
- **Identity document.** `release_identity_document(report)` emits `identity`
  (artifact id, wheel sha256, version, distribution, `resource_sha256`) only when
  `verdict == "ok"`. It does **not** carry a processor identity today.
- **Parity manifest.** `parity_manifest(request)` reads the accepted installed
  evidence (`request.evidence["identity"]`) for `wheel_sha256` and
  `resource_sha256`, but takes `processor` from `PINNED_PROCESSOR`. `role_manifest`
  validates and emits the manifest; `_check_artefact` compares
  `report["processor"] == manifest["processor"]` with
  `RoleParityFailure.PROCESSOR_MISMATCH`; `compare_role_reports` also compares the
  two roles' `processor` views against each other.
- **Role probe.** The API/worker probe script (inside `role_run_command`, line
  ~1577) resolves the same registration and reports `processor` as the callable
  name and `package_key`/`package_version` from the image's own manifest.
- **Pins.** `PINNED_PACKAGE_KEY = "theiss"`, `PINNED_PROCESSOR = "prepare_source"`,
  `PINNED_DISTRIBUTION_VERSION`, `PINNED_CHARTS/CONTROLS/MEASURES`. `__all__`
  exports `PINNED_PROCESSOR` (line 4109) and the other pins.
- **Historical evidence.** Tasks 045 (`045-verify-candidate-offline-wheel_DONE.yaml`)
  and 046 (`046-verify-b07-api-worker-parity_DONE.yaml`) produced the earlier
  candidate's records. The schema marker is
  `RELEASE_EVIDENCE_SCHEMA_VERSION = "mkobi.installed-release-evidence/v1"`.

**Two probe boundaries, one shared expectation.** The AC asks to "reuse the
existing probe and comparison boundaries": report the verified processor triple
from each existing probe (installed probe and both role probes) and let the
existing comparators (`check_installed_release` stage 4, `_check_artefact`,
`compare_role_reports`) do the judging. Do **not** add a second probe.

---

## 3. Resolved decisions

### D1. What "declared registration" means, and where it is read

The expectation is the pair **(`manifest.processor`, `manifest.processor_version`)**
from the **pinned checkout's validated** manifest — i.e. the same object
`load_dashboard_package("theiss")` validates (it also asserts the registration
resolves, `registry.py` line 70). It is not a new pin and not a callable name.

- **Read path.** Add one small helper in the check module that reads the pinned
  checkout manifest via the *same* validated loader and returns the expected
  key+version. Reuse `load_dashboard_package` (import
  `from mkobi.dashboard_packages.registry import load_dashboard_package`) rather
  than hand-parsing `manifest.json`, so the check inherits the model's validation
  and the registration-resolves assertion. Name proposal:
  `declared_registration(repository_root) -> tuple[str, int]`. It takes
  `repository_root` because the check is a module of the repo it verifies.
- **Installed manifest bytes.** The AC requires checking the installed manifest
  bytes against the pinned manifest. The pinned expected bytes are already
  available: `resource_digests(package_root)["manifest.json"]`. The installed side
  already reports `resource_sha256["manifest.json"]` (`PROBE_SCRIPT` line 423
  includes the manifest file). Stage 4 must therefore compare the installed
  `resource_sha256["manifest.json"]` to the pinned checkout's
  `resource_digests(...)["manifest.json"]` — this is the "installed manifest bytes
  against the pinned manifest" check, and it also proves the **installed manifest
  declares the same registration** the probe resolved.

### D2. What the probe reports (the verified triple)

Extend `PROBE_SCRIPT`'s evidence object so the probe reports the **declared**
registration **and** the **resolved** callable, as three separate fields, without
removing the existing `processor` key:

- `processor` — keep the resolved callable name (`get_preprocessor(...).__name__`),
  so existing readers and the diff stay minimal.
- `processor_key` — `package.manifest.processor` (e.g. `"theiss_v1"`).
- `processor_version` — `package.manifest.processor_version` (e.g. `2`).

The same three fields are added to the **role probe** inside `role_run_command`
(same resolve call already present at line 1616). Rationale: the role mechanism
must agree with the installed mechanism on the *declared registration* and the
*resolved callable*, so a role that silently resolved a different callable for
the same registration is caught (AC: "require API and worker to agree on the
verified registration and callable").

### D3. Stage-4 verdict — bind to the triple, refuse precisely

`check_installed_release` stage 4 (`IMPORT_PROBE`) must:

1. Derive expected `(expected_key, expected_version)` from
   `declared_registration(repository_root)` (D1).
2. Require the **declared** triple to match: `facts["processor_key"] ==
   expected_key` **and** `facts["processor_version"] == expected_version`.
3. Require the **resolved** callable to be non-empty and to be the callable the
   installed registry actually returns for that registration. Because the probe
   already calls `get_preprocessor(manifest.processor, manifest.processor_version)`,
   the resolved `processor` name is the witness; require it matches the same
   resolution the checkout performs. Concretely: resolve
   `get_preprocessor(expected_key, expected_version).__name__` in-process and
   require `facts["processor"] == <that name>`. (This is the "resolved callable
   name" the AC asks to carry, and it replaces the `PINNED_PROCESSOR` equality.)
4. Require the **installed manifest bytes** to equal the pinned manifest bytes
   (D1): `facts["resource_sha256"]["manifest.json"] ==
   resource_digests(PACKAGE_ROOT)["manifest.json"]`. Keep the existing exact
   resource-count and MIME checks unchanged.
5. `_probe_detail` gains a precise branch for each mismatch class instead of the
   current single "MIME verdict" fallback, so a refusal names whether the
   **key**, the **version** or the **callable** disagreed, or the manifest bytes
   diverged. The refusal must distinguish an **absent** registration field, an
   **unsupported** registration (the registry raises), and a **mismatched**
   registration (probe and expectation disagree).

`stage_evidence` records the verified fields: add `processor_key` and
`processor_version` to the recorded `IMPORT_PROBE` evidence alongside the existing
`processor`. Keep `package_key`, `package_version`, counts and `resource_sha256`.

### D4. Identity document — carry the verified triple into passing evidence

`release_identity_document(report)` must include the verified processor identity
in the `identity` block, sourced from the **completed** `IMPORT_PROBE` stage
evidence (not a pin), only when the run passes:

- `identity["processor"]` — the resolved callable name,
- `identity["processor_key"]` — the verified declared key,
- `identity["processor_version"]` — the verified declared version.

`passing` continues to require `verdict == "ok"` **and** a non-empty artifact
identity **and** non-empty `resource_sha256`; extend the passing predicate to also
require the processor triple is present, so a passing identity can never be
emitted without verified processor evidence (AC: "Carry the verified processor
key, version and resolved callable name in new passing installed evidence"). The
schema marker `RELEASE_EVIDENCE_SCHEMA_VERSION` is bumped only if the
identity-block shape change is judged a schema change; see D6.

### D5. Parity — derive the expectation from evidence, not the pin

`parity_manifest(request)` must take the processor expectation from the accepted
installed **evidence**, not `PINNED_PROCESSOR`:

- Read `identity = request.evidence["identity"]` (already read for `wheel_sha256`
  and `resource_sha256`).
- Require the evidence identity to carry the processor triple; if absent, that is
  an incomplete processor identity and `_evidence_refusal`/`parity_preflight`
  must **reject** it before Docker (AC: "Reject incomplete processor identity for
  a new live parity verdict"). Add a `ParityPreflight` code for this (e.g.
  `PROCESSOR_EVIDENCE_MISSING`).
- Pass the evidence's `processor` key/version into `role_manifest`, which now
  records the declared registration (key+version) in addition to the resolved
  callable, so `_check_artefact` compares **both** the declared triple and the
  resolved callable. `_check_artefact` today compares only the callable name;
  extend it to compare `processor_key`/`processor_version` too, and emit
  `PROCESSOR_MISMATCH` for any disagreement (this is where a role resolving a
  stale callable for the same registration is caught). `compare_role_reports`
  already compares the two roles' `processor` views; add `processor_key` and
  `processor_version` to `_parity_view` so cross-role agreement covers the whole
  triple.
- Keep every existing parity safeguard intact: offline command, source-isolation
  checks, role staging handshakes, deadlines, ownership-scoped cleanup. This task
  changes only **what the processor expectation is derived from**, never the
  checks themselves.

### D6. Historical 045/046 records and schema versioning

- The 045/046 records remain the earlier candidate's evidence; nothing in this
  task rewrites or invalidates them (AC: "Preserve earlier 045 and 046 records as
  historical evidence"). The refusal path for a pre-triple identity is "not a new
  live parity verdict", which is exactly right for an old document.
- **Schema decision.** The identity block gains three fields. If those fields are
  optional-on-read and only required for a **new** passing parity verdict, the
  existing `…/v1` marker can stay and old documents remain readable but
  non-qualifying (they lack the triple → parity refuses with
  `PROCESSOR_EVIDENCE_MISSING`). This is the lower-risk choice and preserves the
  045/046 documents as readable history. Bump to `/v2` **only** if the identity
  shape is treated as breaking. Record whichever is chosen in the plan log and
  keep `_evidence_refusal`'s `schema_version` check consistent. Recommended:
  **keep `/v1`**, add the triple, require it for a new parity verdict.

---

## 4. Execution DAG (semantic units)

Units are named by symbol, never line. Each is independently reviewable. The work
is one module plus its test module; U1→U2→U3 are strictly sequential (shared
module), U4 is the test stratum, U5 gates, U6 commit.

```
U1 declared_registration + probe triple        (module)
        │
U2 stage-4 verdict binds to the triple         (module)   depends U1
        │
U3 identity + parity expectation from evidence (module)   depends U1, U2
        │
U4 focused verifier suite                      (test)     depends U1–U3
        │
U5 gates (lint, typecheck, focused pytest)                 depends U4
        │
U6 commit + task move + roadmap/spec note                   depends U5
```

No safe parallelism: U1–U3 all edit one module, and U4 asserts their combined
shape. A single implementor runs them sequentially.

### U1 — `declared_registration` and the probe triple

Anchors: new helper `declared_registration(repository_root)`; `PROBE_SCRIPT`
evidence dict; the role probe dict inside `role_run_command`.

- Add `declared_registration(repository_root) -> tuple[str, int]` that returns
  `(manifest.processor, manifest.processor_version)` via `load_dashboard_package`.
  Add the import.
- Add `processor_key` and `processor_version` to `PROBE_SCRIPT`'s `evidence`
  (keeping `processor`).
- Add the same `processor_key`/`processor_version` to the role probe's `emit(...)`.

Verify: unit tests in the existing module can call `declared_registration` and
assert it equals `("theiss_v1", 2)` for the checkout; the probe-script text
contains the new keys.

### U2 — Stage-4 verdict binds to the triple

Anchors: `check_installed_release` stage 4; `_probe_detail`; `stage_evidence`
import-probe call.

- Replace `facts.get("processor") == PINNED_PROCESSOR` with: declared-triple
  equality (D3.2), resolved-callable equality against
  `get_preprocessor(expected_key, expected_version).__name__` (D3.3), and the
  installed-vs-pinned manifest-byte equality (D3.4).
- Extend `_probe_detail` with distinct refusal text for absent / unsupported /
  mismatched key, version, callable, and manifest bytes.
- Record `processor_key`/`processor_version` in the `IMPORT_PROBE` evidence.

Verify: focused tests that stage 4 passes for the declared v2 registration and
refuses a wrong key, wrong version and wrong callable (AC 4).

### U3 — Identity document and parity expectation from evidence

Anchors: `release_identity_document`; `parity_manifest`; `role_manifest`;
`_check_artefact`; `_parity_view`; `_evidence_refusal`/`parity_preflight`;
`ParityPreflight`.

- `release_identity_document`: add `processor`/`processor_key`/`processor_version`
  to `identity`, read from the completed `IMPORT_PROBE` stage evidence; extend the
  `passing` predicate to require the triple (D4).
- `parity_manifest`: derive `processor` key/version from
  `request.evidence["identity"]`; pass through to `role_manifest` (D5).
- `role_manifest`: record the declared registration (key+version) plus the
  resolved callable; validate the version is a positive int and the key is a
  `LocalId`-shaped token, consistent with existing manifest validation.
- `_check_artefact`: compare the declared triple **and** the resolved callable;
  `PROCESSOR_MISMATCH` on any disagreement.
- `_parity_view`: include `processor_key`/`processor_version` so cross-role
  agreement covers the whole triple.
- `_evidence_refusal`/`parity_preflight`: add `ParityPreflight.PROCESSOR_EVIDENCE_MISSING`
  and refuse an accepted-evidence document whose identity lacks the triple, before
  Docker.

Verify: focused tests that a passing identity carries the triple; that parity
refuses old/no-triple evidence; and that a role reporting a wrong key, version or
callable across probes fails with `PROCESSOR_MISMATCH` and a diagnostic naming
the processor mismatch (AC 4). Assert the legacy declaration (`theiss_v1` v1 →
`prepare_source`) and the current one (`theiss_v1` v2 → `prepare_source_v2`) both
resolve and pass when consistent.

### U4 — Focused verifier suite

Anchors: `tests/dashboard_packages/test_theiss_installed_release_check.py`.

- Update the two probe/role fixtures that hard-code `processor` as
  `PINNED_PROCESSOR` (`_synthetic_probe`, `_role_evidence`/`_candidate_manifest`,
  and the `_with_processor` helper) to carry the triple.
- Add the wrong-key, wrong-version, wrong-callable cases **across both probe
  boundaries** (installed probe and role probe) — AC 4 "a wrong key, version or
  callable across probes".
- Add: a new passing report's identity carries the verified triple (AC 2); a
  parity request whose evidence lacks the triple is refused before Docker (AC 3);
  the 045/046-era evidence (no triple) still reads but cannot yield a live parity
  verdict (AC 3); every existing safeguard test (offline, source-isolation, role
  staging, deadlines, ownership-scoped cleanup) still passes (AC 3).
- Assert `PINNED_PROCESSOR` is no longer the sole authority: a run whose probe
  reports the v2 registration passes even though the v1 callable name differs
  (this is the regression that reproduces the Codex refusal).

Verify: the focused suite below is green.

### U5 — Gates

- `.\Makefile.ps1 test-select -k test_theiss_installed_release_check -v`
  (container path; the module imports `mkobi` and Docker-adjacent machinery).
- `uv run ruff check tests/dashboard_packages/theiss_installed_release_check.py tests/dashboard_packages/test_theiss_installed_release_check.py`
- `uv run mypy tests/dashboard_packages/theiss_installed_release_check.py`

### U6 — Commit, task move, doc note

- Stage only the two graded files (§6) and the `todo/` → `done/` task move
  (`135-…yaml` → `135-…_DONE.yaml`).
- Update the roadmap row and plan/spec text only if a doc-update is warranted;
  the roadmap already points at 135, so a status flip on completion is the only
  doc change (§10).
- **Do not stage** `.ai/plans/codex/55-…md` or `theiss-roadmap.md` unless the
  implementor explicitly owns that edit; they are currently modified in the tree
  by other work.

---

## 5. Risk assessment and gates

| Risk | Severity | Containment |
|---|---|---|
| Schema-marker change strands 045/046 documents | medium | D6: keep `…/v1`; require the triple only for a **new** parity verdict |
| Role probe and installed probe drift on the triple | medium | Both probes report key+version+callable; `_check_artefact` and `compare_role_reports` judge all three |
| Weakening the manifest-bytes check | high | Keep the existing exact `resource_sha256` set comparison; **add** the manifest-byte equality, never replace it |
| Leftover `PINNED_PROCESSOR` authority | medium | Remove its use in stage 4 and `parity_manifest`; leave the constant (or mark it historical) only if `__all__` consumers need it — confirm no other module imports it |
| Fixture blast radius in the test module | low | U4 lists the fixtures; the focused suite is the compile-level guard |
| Docker-dependent tests can't run on the Windows host | low | Use `test-select` (container); the module reaches `mkobi`, so the host run is out (see `AGENTS.md` test notes) |

**Decision gates.** No new research gate is required: the root cause, the two
boundaries and the fixes are all confirmed in code. The only open decision is the
schema-marker choice (D6); it is resolved to **keep `/v1`** and recorded here.

---

## 6. Commit scope

Stage only:

- `tests/dashboard_packages/theiss_installed_release_check.py`
- `tests/dashboard_packages/test_theiss_installed_release_check.py`
- the task move `todo/135-…yaml` → `done/135-…_DONE.yaml`

**Never stage** `.ai/plans/codex/55-…md`, `theiss-roadmap.md`, the twelve
`_DONE.yaml` files already modified in the tree, or any `.codex/**` path.

---

## 7. Verification commands

```powershell
# focused verifier suite (container: the module imports mkobi and Docker machinery)
.\Makefile.ps1 test-select -k test_theiss_installed_release_check -v

# static gates
uv run ruff check tests/dashboard_packages/theiss_installed_release_check.py tests/dashboard_packages/test_theiss_installed_release_check.py
uv run mypy tests/dashboard_packages/theiss_installed_release_check.py
```

End-to-end release evidence (Codex-owned, not the implementor's): Codex reruns
the offline wheel and API/worker parity checks on the exact candidate after 135
(spec line 43), using the documented bootstrap invocation
(`python -m tests.dashboard_packages.theiss_installed_release_check`) with the
operator wheelhouse. That run is 129's evidence, not this task's.

---

## 8. Acceptance-criteria traceability

| Task AC | Plan unit |
|---|---|
| Keys/version from the pinned checkout manifest; installed manifest bytes vs pinned; probe resolves the declared key+version; precise refusal for absent/unsupported/mismatched registration | D1, D3; U1, U2 |
| Carry verified key, version and resolved callable in passing evidence; derive role expectation from evidence; require API/worker agreement on registration and callable; keep wheel/resource/image checks; reuse existing boundaries | D4, D5; U1, U3 |
| Preserve 045/046 as historical; reject incomplete processor identity for a new live verdict; retain offline, source-isolation, role staging, deadlines, ownership cleanup | D5, D6; U3, U4 |
| Cover legacy and current declarations, the real resolver call with the manifest version, wrong key/version/callable across probes; no fallback to the old callable; diagnostic names the mismatch; run the focused suite | D2, D3, D5; U2, U3, U4, U5 |

---

## 9. Agent notes

- Read-only planner: this file only; no source/test/config edits.
- The check module is the **only** production file touched; no `src/mkobi` change
  is in scope (the registry/manifest already carry the registration).
- "Reuse the existing probe and comparison boundaries" is a hard constraint: add
  fields to the two existing probe scripts and let the existing comparators judge;
  do not add a third probe or a second comparison path.
- The manifest-byte check is **additive**: keep the exact resource-set equality.
- Confirmed at plan time: `PINNED_PROCESSOR` is referenced only in
  `theiss_installed_release_check.py` and its test module (via `check.PINNED_PROCESSOR`),
  so demoting it does not break other modules — verify again at U2.

---

## 10. Attributed discrepancies (not in scope of the code fix)

- Task YAML `files:` gives `theiss_installed_release_check.py` targets
  `[installed probe, import-stage verifier, installed identity document, parity
  request validation, parity_manifest]` — all five are the D1–D5 anchors; no
  discrepancy, recorded for traceability.
- Task YAML `executor: DeepSeek V4.1 Flash` and `handoff: Codex reruns 129`
  match the roadmap release sequence; no change. `[DOC-UPDATE]` only.
- The twelve uncommitted `_DONE.yaml` files, `55-…md` and `theiss-roadmap.md`
  in the working tree are **other tasks'** bookkeeping; this plan does not touch
  them. If the implementor's commit cannot be cleanly isolated from them, stop
  and report — do not fold unrelated edits into the 135 commit.

---

## 11. Appendable progress log

- 2026-11-16 — Plan 56 created. Root cause confirmed in code (name-vs-registration
  pin at stage 4 and `parity_manifest`); D1–D6 resolved. Implementor to start at U1.
