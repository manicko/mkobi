# Theiss residual quality recovery

Reviewed the implementor's report against `dd933a87`, the active task queue and the production call sites. The remediation batch delivered 030–041. Candidate verification and deployment still follow the existing gates. [Residual report](../problems/03_f11_remediation_residual_problems.md), [batch ledger](28-f11-remediation-batch-execution.md).

| Report item | Decision | Work |
| --- | --- | --- |
| P-01 · Baseline mypy failures | Reproduced 12 errors in Linux with nonincremental mypy. Windows reproduced the eight common errors. The four native lock diagnostics are Linux-specific. | 048–052, one scoped type repair per module, followed by 059. |
| P-02 · Engine wiring and aggregate SQL | The recording engine lacks `sync_engine`. Separately, `DataService` calls `ManagedDashboardGuard.readable`, which selects a full `Dashboard` whose relationships use `selectin`. A connection-scoped listener controls test noise. The production fix is a scalar compatibility projection that preserves the guard and its refusal. | 053, then 054 after 049. |
| P-03 · Frontend suite flake | The confirmed >200-candidate case uses positional mock call assertions across async option and chart reads. Bind the test to request shapes and settled UI state. The report does not name the second filter test. Capture its exact ID and symptom if it recurs. | 055, then two full frontend runs in 059. |
| P-04 · Missing installed proof | Existing 045 verifies the approved wheel and 046 compares the pinned image roles. The wheel build and synthetic role tests establish implementation delivery. | 045–046 under the existing `G-B07` and `G-INSTALLED` prerequisites. |
| P-05 · HTTPX adapter proof | The concrete catch clause and the protocol fallback have distinct boundaries. Preserve both and test the concrete adapter directly. | 056. |
| P-06 · ZIP member name | Managed admission supports `.csv` and `.csv.gz` per the closed `BatchInput` model and the existing product contract. A ZIP member name is refused with `422 VALIDATION_ERROR`. Verify the API and isolated probe paths under this contract. | 057 after 056 to avoid shared test-file edits. `G-PRESENTATION` runs the actual probe. |
| P-07 · Release marker concern | The explicit installed test is marked, default collection excludes it, and its tool refuses missing wheelhouse inputs before building. The reported concern is about a future test. Existing opt-in coverage and gate evidence are sufficient at this point. | Retain the current selection contract and check observed deselections in 059. |
| P-08–P-11 · Linux proof and docs | The native dependencies and POSIX shell are part of the supported proof environment. Document that boundary and repair the current stale task and frontend links. | 058. |
| P-12 · Operational gates | Candidate and environment authorization, installed proof, and approved sizing remain gate inputs. | Existing 028 and 042–047 in [the sizing plan](29-theiss-b07-sizing-gate.md). |

Source anchors. [Managed guard](../../src/mkobi/services/managed_dashboard_guard.py), [aggregate service](../../src/mkobi/services/data_service.py), [pool tests](../../tests/test_db_pool.py), [managed input contract](../../src/mkobi/models/ingestion_batch.py), [public problem response](../../src/mkobi/utils/exceptions.py), [live probe](../../tests/dashboard_packages/theiss_v2_live_checks.py).

Run 048–053, 055, 056 and 058 as independent coding sessions. Task 054 waits for 049 and 053. Task 057 waits for 056. Codex owns independent 059 and acceptance of the operational gates. Use the [numbered queue](26-theiss-dashboard-design-v2-execution.md#numbered-implementation-queue) for exact task links and statuses. The previous full Python run took 978 seconds. Schedule the two independent repetitions once the repairs land. The roadmap acceptance percentage stays at 9 of 16 until a product milestone passes.

Tasks 048–058 have landed. The Linux typecheck and focused backend tests passed. The current frontend results require follow-up 068 before the two full-suite repetitions in 059. [Runtime gate decisions](32-theiss-runtime-gate-followups.md).
