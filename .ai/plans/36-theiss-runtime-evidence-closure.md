# Theiss runtime evidence closure

Historical readiness review for batch 069–074. Use the [Theiss roadmap](theiss-roadmap.md) for current gates and the [2026-11-10 review](37-theiss-parallel-acceptance-preparation.md) for 075–080 and later 059 evidence.

Reviewed 069–074 and the follow-up commits through `37994b84` on 2026-11-09. The batch validator reported 357 focused passes, one skip and one deselection. Its Docker role and presentation evidence was simulated or configuration-only. The sizing envelope was also exercised with recorded synthetic Linux commands. The archived implementations are delivered. The following checks separate accepted source behavior from the evidence needed for live gates. [Batch implementation ledger](35-theiss-harness-hardening-069-074.md).

## Gate decisions

| Item | Status | Evidence and remaining work |
| --- | --- | --- |
| 059 | In progress | The first full backend run passed. The second backend run is active on `37994b84`. The frontend pair remains pending. |
| `G-PRESENTATION` and `G-B05` | Live verification outstanding | 074 stages the files. Correct the role and budget handoff in 077–078 and run 079 on owned synthetic services before the browser matrix. |
| 045 and `G-B07` | Blocked | Pinned candidate, authorized environment and lock-verified offline wheelhouse. The installed-wheel report command is delivered. |
| 046 and `G-INSTALLED` | Blocked | Passing 045 evidence, 075–076 and the actual paired role run. |
| 047 and `G-SIZING` | Blocked | `G-INSTALLED`, 080 and a complete bounded preparation run over the authorized 35 inputs. |
| 028 and `G-FINAL` | Blocked | Approved sizing, real-data checks, release docs and independent quality acceptance. |

The product milestone count remains 9 of 16. The 35-file candidate inventory is present. Real sizing still requires candidate approval and the installed gate.

## Next batch

| Task | Status | Decision and evidence |
| --- | --- | --- |
| [075](../tasks/todo/075-own-role-probe-container-lifecycle.yaml) | Ready | A disposable offline Docker test independently reproduced a still-running container after Python timed out the Docker client. The harness currently supplies no role container identity to stop or inspect. The disposable test container was removed by its own name. |
| [076](../tasks/todo/076-clean-named-role-staging-volume.yaml) | After 075 | `_remove_current_handshake` returns immediately for a named volume. A failed run therefore has no verified artifact cleanup on the staging configuration supported by 066. |
| [077](../tasks/todo/077-calibrate-presentation-scoped-row-budget.yaml) | Ready | Independent handoff staging reported defaults 20,000 and 2,000 with scenario counts 7, 201 and 2. Those are entity, paging and geometry counts. They do not prove an interval for the full market and structure row sets. Use observed counts from the actual request pair. |
| [078](../tasks/todo/078-bind-presentation-role-generations.yaml) | After 077 | The generated `v1_retained` role is empty and has the V2 fingerprint. The probe accepts any V1-shaped `charts` value, and secondary budget requests use the primary generation. Bind each role to its actual generation and verify the V1 snapshot and usable rows. |
| [079](../tasks/todo/079-verify-live-presentation-fixture-handoff.yaml) | After 078 | Run the real headless two-origin synthetic handoff. The earlier Compose render could verify structure but could not prove seeding or successful live requests. |
| [080](../tasks/todo/080-record-sizing-cgroup-high-water.yaml) | Ready | The real runner uses tmpfs scratch, and its evidence currently records process RSS and configured cgroup limits. Record observed cgroup memory high-water separately so the sizing decision can account for memory charged by scratch. |

The 075–076 role work and 077–079 presentation work are separate dependency chains. 080 can proceed independently. Codex owns 059, browser acceptance, candidate approval and all real-data release decisions.

[Role verifier](../../tests/dashboard_packages/theiss_installed_release_check.py), [presentation fixture](../../tests/dashboard_packages/theiss_v2_live_fixture.py), [live probe](../../tests/dashboard_packages/theiss_v2_live_checks.py), [sizing CLI](../../tests/dashboard_packages/theiss_sizing_cli.py).

## 059 execution record

- Linux nonincremental mypy passed all 144 source files, and Ruff passed the source, tests and migration files at `37994b84`.
- Started the first of two full backend runs in the dedicated test stack at candidate `37994b84`. Test collection selected 2,886 tests and deselected the explicit installed release check. The source, test, frontend, Compose and lock paths matched the candidate before launch.
- Backend run 1 completed with **2,875 passed, 11 skipped and one deselected** in 1,000.27 seconds. One skip requires the Docker CLI and ten require PowerShell inside the test image. Backend run 2 started on the same commit after the first passed and collected the same selection. The two independent full frontend runs remain pending.
