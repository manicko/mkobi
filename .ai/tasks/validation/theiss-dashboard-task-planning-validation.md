# Theiss dashboard task planning handoff

The independent planning review passed for the sixteen tasks covering the six [numbered Theiss findings](../../problems/04_theiss_dashboard_followup_problems.md). This batch sits outside the current roadmap milestones. Tasks 301–310 were amended in place, and tasks 311–316 were added. The review found no duplicate, refused finding, or withdrawn task. Roadmap render confirmed the Now block was current. The final roadmap check exited successfully with zero failures and the same three warnings as the baseline check.

## Split rationale

- **THEISS-01** keeps action-row relocation and its inline verification in task 301. The existing panel slot, permission checks, and filter interfaces give a component-level test surface. The change stays inside UI composition.
- **THEISS-02** uses task 311 to establish series adjacency and choose a color treatment before task 302. Existing tests pin independent color assignment, and the figure is shared across screen and export. Task 314 independently compares the rendered result across these consumers.
- **THEISS-03** uses task 303 to reconcile source facts, persisted counts, query results, web coverage, and PDF capacity evidence before task 304. This crosses layer boundaries and may require publication recovery. Task 305 verifies the resulting contract against an independent source oracle.
- **THEISS-04** uses task 312 to trace draft, accepted, and structure-only request state before task 306 changes the published interaction. Existing tests pin deferred year selection, and request ordering, retry, and export consistency need independent verification in task 315. Task 216 covers the broader verification of task 215 and has a separate objective.
- **THEISS-05** uses task 307 to compare the daily baseline with a coarser candidate on exact date boundaries and measured performance. Task 308 requires a viable candidate for persistence and publication. Task 309 independently checks chart parity, published revisions, recovery, and measured benefit.
- **THEISS-06** uses task 313 to establish date-label density and geometry before task 310. Existing tests pin the weekly tick budget and angle, and the shared figure reaches exports. Task 316 checks the rendered dimensions and date alignment independently.

The dependency-free starting set is 301, 303, 307, 311, 312, and 313. Read-only analysis and isolated component checks can run independently. Use the reported dashboard first. Where a replacement fixture is needed, publish five to seven selected source archives into a disposable dashboard and run shared-stack publication and measurements sequentially. The original HTTP 200 confirmed the frontend route. The authenticated revision, observed chart data, and original symptoms still require runtime evidence.

Tasks 301 and 306 share the managed dashboard view. Tasks 306 and 304 share the frontend pages documentation. Tasks 302 and 310 share figure code and conversion tests. The graph records their write order. For 304 and 308, compare the actual approved backend edit sets as they become available. If both include the package batch processor or query repository, name the shared module in both tasks and add a dependency on the earlier writer before the later dispatch.

Research owners record `go`, `go-with-changes`, or `no-go` against the acceptance evidence. Before dispatch, incorporate any approved changes into the implementation task. A no-go withdraws the governed implementation and its verification and carries the unresolved finding forward. Release a write-order dependency when the preceding task is withdrawn or its approved scope is disjoint. Any proposed product change goes through the decision register before implementation.

## Task graph

```mermaid
flowchart LR
    T301["301 · DeepSeek V4.1 Flash · pending"] --> T306["306 · DeepSeek V4.1 Flash · blocked"]
    T311["311 · DeepSeek V4.1 Flash · pending"] --> T302["302 · DeepSeek V4.1 Flash · blocked"]
    T303["303 · DeepSeek V4.1 Flash · pending"] --> T304["304 · DeepSeek V4.1 Flash · blocked"]
    T306 --> T304
    T304 --> T305["305 · Codex · pending"]
    T312["312 · DeepSeek V4.1 Flash · pending"] --> T306
    T307["307 · DeepSeek V4.1 Flash · pending"] --> T308["308 · DeepSeek V4.1 Flash · blocked"]
    T308 --> T309["309 · Codex · pending"]
    T302 --> T310["310 · DeepSeek V4.1 Flash · blocked"]
    T313["313 · DeepSeek V4.1 Flash · pending"] --> T310
    T302 --> T314["314 · Codex · pending"]
    T306 --> T315["315 · Codex · pending"]
    T310 --> T316["316 · Codex · pending"]
    classDef task fill:#cfe8ff,stroke:#2f6f9f,stroke-width:1px,color:#000000
    class T301,T302,T303,T304,T305,T306,T307,T308,T309,T310,T311,T312,T313,T314,T315,T316 task
```

Light blue nodes are tasks. Solid arrows follow the task files' `depends_on` fields. A pending task with an incoming arrow is eligible for dispatch after its prerequisite is complete.
