# Product Owner decisions for APPEND and read audits

These decisions were confirmed on 2026-12-17. Tasks 451, 365 and 452 remain open as independent audits. Findings can support a later change proposal. Allocation, implementation and any full benchmark campaign require a separate decision.

## 451 APPEND overlap stages

1. Compare the stored and incoming minimum and maximum period values. Disjoint ranges finish at this stage.
2. For intersecting ranges, compare identities only inside the intersection. Theiss checks exact shared represented dates. A full-key template compares the complete declared identity if and when that capability ships. Bounds alone do not prove a hit. A hit under the template policy carries a possible-duplication warning and allows **Cancel upload** or **Append anyway**.

Trace the current first attempt and the confirmed attempt through code and SQL. Attribute work to range lookup, identity comparison and revision, digest or lock checks. Explain where the historical segment probe charged roughly 192 s per execution and how it relates to the 385 s and 956 s runs. Mark unavailable measurements as gaps. Preserve the existing confirmation fences and distinguish the computation stages from the result classifications.

## 365 Managed read architecture

Trace the current read against Single Pass and the delivered PERF-01 work. Use short tests, stubs or inspection to count scans, calls and SQL shapes. Preserve semantics, result correctness and existing limits. The 30 s server ceiling is not a benchmark target for this audit. Historical 10x runs reported 70.36 s best and 90.76 s median with an extended deadline, and 503 in three of three runs under the 30 s ceiling.

Identify a simple structural regression proof that works on a shared host without a full Docker, application or database stack. If none is sound, document the gap and stop the load-testing programme pending a decision on the objective. The 10x outcome remains unverified. A new dependency or a 7 GB index requires separate approval.

## 452 APPEND probe and merge

Trace probe, validation, transformation and merge separately. Identify set-based work, per-row operations, query amplification, materialization, repeated scans and copies. Compare grounded SQL, Polars or existing-code options, including the tests and integrity guarantees they must preserve. The historical 449 probe delta of approximately 247 s motivates inspection. Overlapping reported shares are not additive attribution. Use code and lightweight tests. The audit does not start Docker, PostgreSQL, the app or a timing campaign.
