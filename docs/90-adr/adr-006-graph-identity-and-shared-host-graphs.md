---
id: adr-006-graph-identity-and-shared-host-graphs
domain: adr
tags:
  - dashboard-packages
  - graph-identity
  - runtime-identity
  - fingerprints
  - ingestion
related:
  - decision-register
  - processing-api
  - data-flow
---

# ADR-006: Graph Identity and Shared Host Graphs

## Status

Accepted

## Date

2026-12-09

## Context

Every managed package chart materialised its own host `Graph` row: the graph projection was keyed by the chart id, the
apply diff refused any two runtime identities that coincided ("Duplicate runtime identities"), the read path refused a
chart set whose graph ids were not distinct ("Runtime graph mapping is inconsistent"), and the upload verifier compared
every chart against the single row at its runtime id. Several charts that retain the same daily base grain therefore
could not share one stored graph even when they project the identical graph, which multiplies the retained aggregate
rows by the number of charts in the family.

The host row's identity is small: the graph type (bar or scatter), the retained dimensions, the measured fields and the
orientation. The chart's own identity — title, code, period, denominator, segment labels — lives in the frozen package
snapshot and never reaches the row. Display name and title are presentation, not data identity.

## Decision

A chart may declare `stored_graph`, the local key of the stored graph it publishes into. The declaration defaults to the
chart id, so a chart that declares nothing keeps today's identity and today's runtime id byte-for-byte.

### The stored-graph key drives the runtime identity

`stored_graph` — or the chart id when it is absent — is the local key used by the graph projection, the runtime-id
derivation (`uuid5(namespace, "<dashboard>:<package>:graph:<key>")`), the duplicate detection and the stored bindings.
FILTER and LAYOUT identities stay strictly unique. GRAPH identities may repeat, and two charts may resolve to one row
only while they project the same graph type, dimensions, metrics and orientation; a share whose identity disagrees is
refused with the existing validation error, never a new vocabulary.

### The declaration is runtime identity, not contract

`definition_fingerprints` hashes the dumped document with `stored_graph` removed from every chart entry, exactly as the
graph runtime ids are already excluded from the retained-data contract. Declaring or changing the key therefore produces
the same complete-definition hash and the same data-contract hash as before: no diff, no `definition_revision` bump, no
acknowledgement requirement and no invalidation of retained data. The frozen V1 fixture and its recorded fingerprint
constants are unaffected, and the data contract already projects only each chart's id, dimensions and measures.

### The read and upload checks verify identity

The read path resolves every chart through its stored-graph key, still requires an owned row of the dashboard, and now
compares the row's type, dimensions, metrics and orientation with the chart's declaration. The upload verifier keeps its
full-field comparison against the projected row. A row changed out of band is refused by identity on both paths, so the
removed chart-count duplicate detector is replaced rather than deleted.

## Consequences

- **Positive:** charts with one graph identity share one stored aggregate row without changing any existing package's
  fingerprint, revision or diff, so a collapse can land as a data-only delete.
- **Positive:** a row changed out of band is refused on read and on upload by comparing what the chart declares with what
  the row carries.
- **Neutral:** display name and title are not identity. The first declaring chart names the shared row; a later chart's
  title neither renames it nor changes the identity, and a title change remains a presentation update.
- **Neutral:** a conflicting share is refused at definition validation and again, defensively, at the service
  projection, so neither a loaded package nor a stored binding can describe two identities under one row.
- **Negative:** the shared row's name and title describe one chart, so an operator inspecting the row sees the first
  declaring chart rather than the whole family. Dashboard chart titles are unaffected because they are served from the
  frozen snapshot.
- **Unchanged:** filter and layout identity, the data contract a package publishes, runtime-id derivation for
  undeclared charts, and the upload verifier's full-field comparison.

## Rejected alternatives

1. **A serialized contract field.** Persisting the stored-graph identity inside the hashed definition document would
   change the complete-definition fingerprint of every package, including the frozen V1 fixture, and would force a
   spurious `definition_revision` bump and a data-invalidation requirement for a routing-only change.
2. **Dropping the uniqueness guard outright.** Removing the duplicate check without an identity comparison would let a
   package map two charts with different dimensions, metrics or orientation onto one row and would stop detecting
   out-of-band drift; the read and upload paths would then serve or publish under a mapping the package no longer
   describes.

## Acceptance check

`tests/dashboard_packages/test_package_lifecycle.py::test_stored_graph_declaration_is_outside_the_definition_fingerprints`
proves the boundary: the frozen V1 definition and the pre-change design-v2 definition return their recorded fingerprint
tuples byte-for-byte, both before and after one chart explicitly sets `stored_graph`. The same module's
`test_shared_stored_graph_refuses_a_conflicting_identity` proves each of the four identity fields refuses a conflicting
share, and `tests/dashboard_packages/test_dashboard_query_snapshot.py::test_shared_graph_rows_are_verified_by_identity`
proves the read path still refuses a drifted shared row.

## Related

- [Decision Register](../00-overview/decision-register.md)
- [Processing API](../03-processing/processing-api.md)
- [Data Flow](../00-overview/data-flow.md)
