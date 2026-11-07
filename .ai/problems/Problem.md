## Core Rule: Agent-First / API Parity

Every user-facing action must be accessible programmatically, not only through the UI.

1. Every meaningful UI action must have an equivalent API endpoint, CLI command, or callable function.
2. UI and programmatic interfaces must share the same business logic.
3. All filters, sorting, pagination, and search must be testable without a browser.
4. Agents must be able to inspect application state and verify operation results programmatically.
5. Prefer API, CLI, service-level, and integration tests over browser automation for functional verification.
6. Use browser E2E tests primarily for visual behavior, accessibility, and UI integration.
7. Never implement business logic exclusively inside UI event handlers.
8. Programmatic operations must respect the same authorization, validation, and security rules as UI operations.
9. State-changing operations must expose clear, structured results and errors.
10. Do not create duplicate business logic or unnecessary API endpoints simply to satisfy architectural parity.

**Important:** API Parity does not mean creating a REST endpoint for every visual button. Purely presentational interactions may use callable, independently testable functions. Business operations and observable application state must have appropriate programmatic interfaces.

## Existing Project Context

The application is a BI Dashboard system using:

- Backend: FastAPI, Python, Pydantic v2
- Frontend: React, TypeScript, Vite
- State management: TanStack Query
- Forms: React Hook Form, Zod
- Charts: Plotly.js
- Data processing: Polars
- Database: PostgreSQL, SQLAlchemy 2.0 async, JSONB
- Background jobs: Redis and RQ
- Authentication: JWT, HTTP-only refresh cookies
- Authorization: RBAC and resource-level permissions
- Testing: pytest
- Architecture: Clean Architecture on the backend and Feature-Sliced Design on the frontend

The application already follows several API-first principles.

**Preserve the existing architecture. Do not introduce new frameworks, infrastructure, or abstractions without demonstrated necessity.**

Read `SPEC.md`, relevant documentation, actual source code, API schemas, and existing tests before making architectural decisions.

Treat documentation as a starting point, not as proof of implementation. Verify findings against the current repository.

## Phase 1 — Repository Architecture Audit

Perform a thorough read-only audit of the existing implementation.

Identify:

- Existing REST API capabilities.
- Frontend interactions and their underlying operations.
- Business logic located in React components, hooks, or event handlers.
- Client-side state that cannot be inspected programmatically.
- Existing service-layer operations that lack appropriate programmatic access.
- Gaps between frontend functionality and backend API capabilities.
- Existing testing mechanisms that already support browserless verification.

Pay particular attention to:

1. Dashboard creation, editing, deletion, and configuration.
2. Dashboard filters, dynamic filter values, and filter combinations.
3. DataGrid sorting, pagination, searching, and quick filters.
4. Graph configuration, chart data, sorting, and aggregation.
5. Dashboard layouts and JSONB configuration.
6. CSV upload, validation, and processing.
7. Background RQ tasks, processing status, and failure reporting.
8. User administration and access management.
9. Authentication, authorization, and session lifecycle.
10. Error handling and structured API responses.

For each finding, cite actual source files, classes, functions, or endpoints.

Distinguish confirmed findings from assumptions.

## Phase 2 — UI-to-API Parity Matrix

Create an exhaustive inventory of meaningful user-facing operations.

For each operation, document:

| Field | Description |
|---|---|
| Feature | Functional area |
| UI Action | What the user can do |
| Existing Implementation | Current source code |
| Programmatic Interface | API, CLI, or callable function |
| Parity Status | Complete / Partial / Missing |
| Required Changes | Minimal necessary modification |
| Verification | How to test without a browser |
| Priority | Critical / High / Medium / Low |

Classify each interaction as:

- **Business Operation:** Must be executable programmatically.
- **Data Query:** Must expose structured, queryable results.
- **State Inspection:** Must be observable programmatically.
- **Presentation Interaction:** May remain UI-specific, but underlying logic should be independently testable where applicable.

Do not classify functionality as missing merely because it lacks a dedicated REST endpoint.

## Phase 3 — Target Architecture

Design a target architecture in which both the UI and AI coding agents use the same underlying application capabilities.

Preferred structure:

```text
                 React UI
                    |
                    v
             FastAPI REST API
                    |
                    v
           Application Services
                    |
                    v
            Repository Layer
                    |
                    v
             PostgreSQL

   Coding Agents / CLI / API Tests
                    |
                    v
          Supported Programmatic
               Interfaces
                    |
                    v
          Same Application Services
```

The diagram is conceptual. Reuse existing interfaces where possible rather than introducing unnecessary layers.

Architecture requirements:

- Preserve Clean Architecture boundaries.
- Keep business logic in application services.
- Avoid duplicate implementations between UI and agent-facing interfaces.
- Reuse existing FastAPI endpoints and OpenAPI contracts.
- Prefer machine-readable schemas and structured error responses.
- Keep authentication and authorization consistent across interfaces.
- Support deterministic, programmatic state inspection.
- Keep frontend presentation logic separate from domain operations.
- Avoid unnecessary infrastructure changes.
- Treat WebMCP or MCP integration as optional future extensions, not migration prerequisites.

## Phase 4 — Browserless Verification Strategy

Design a testing strategy enabling AI coding agents to validate application functionality without launching a browser.

Agents should be able to:

- Execute dashboard operations.
- Apply and combine filters.
- Verify filtered datasets.
- Test sorting and pagination.
- Inspect graph data and aggregation results.
- Create and modify configurations.
- Upload test datasets.
- Trigger authorized processing workflows.
- Inspect processing status and errors.
- Verify user permissions.
- Validate response schemas and error contracts.

Prefer:

1. Service-level unit tests.
2. FastAPI integration tests.
3. Direct API calls with structured responses.
4. CLI-based verification when useful.
5. Pure-function tests for frontend-only transformations.
6. Minimal browser E2E tests for genuinely browser-dependent behavior.

Do not eliminate browser testing entirely. Retain it for visual rendering, accessibility, keyboard interactions, and UI integration.

Ensure test data and test environments are isolated from production.

## Phase 5 — Security and Reliability

Programmatic access must never bypass existing security boundaries.

Preserve:

- JWT authentication.
- Refresh-token security.
- RBAC permissions.
- Dashboard-level access control.
- Resource ownership checks.
- Rate limiting.
- Input validation.
- RFC 7807 structured errors.
- Auditability of sensitive operations.

Agents must not receive privileged access simply because they are automated clients.

Destructive operations must remain explicitly authorized. Avoid exposing credentials, secrets, or unrestricted database operations to agents.

Consider idempotency, asynchronous task completion, error handling, and concurrent operations where relevant.

## Phase 6 — Incremental Migration Plan

Produce a detailed implementation roadmap.

For each migration stage, provide:

1. Objective.
2. Verified problems being solved.
3. Existing files and modules affected.
4. Exact architectural changes.
5. New or modified API contracts, if required.
6. Tests to add or update.
7. Dependencies on previous stages.
8. Risks and compatibility concerns.
9. Rollback strategy.
10. Measurable acceptance criteria.

Prioritize small, independently verifiable changes.

**Do not propose a complete rewrite.**

Prefer extracting shared functionality, reusing existing services, formalizing contracts, and filling verified capability gaps.

Do not change public API behavior or database schemas without explicit justification.

## Phase 7 — Agent Developer Experience

Recommend minimal improvements that make the repository easier for coding agents to understand and operate.

Evaluate whether the project would benefit from:

- An `AGENTS.md` development guide.
- A machine-readable API capability inventory.
- OpenAPI-driven client generation.
- Reusable CLI commands.
- Stable development/test fixtures.
- Standard commands for API and integration tests.
- Structured inspection of application and task state.
- Documented examples of browserless verification.

Do not introduce all of these automatically. Recommend only those with clear value.

## Expected Deliverables

Produce the following artifacts:

### 1. Current Architecture Assessment

Explain what already satisfies Agent-First principles and what does not.

### 2. API Parity Gap Analysis

Provide the UI-to-API parity matrix, referencing real implementation details.

### 3. Proposed Target Architecture

Explain the intended architecture, key design decisions, and alternatives considered.

### 4. Migration Roadmap

Provide an ordered, incremental implementation plan with priorities and dependencies.

### 5. Implementation Task Breakdown

Break each stage into concrete tasks suitable for coding agents.

Each task should include:

- Scope.
- Relevant files.
- Required changes.
- Acceptance criteria.
- Verification commands or tests where known.

### 6. Testing Strategy

Explain how agents will validate business functionality without browser automation.

### 7. Risks and Non-Goals

Explicitly identify compatibility risks, security concerns, unnecessary changes, and functionality that should remain UI-specific.

### 8. Definition of Done

Define measurable conditions for considering the project Agent-First compliant.

These must include programmatic operation coverage, state observability, authorization parity, and browserless functional test coverage.

## Critical Constraints

- Analyze before proposing modifications.
- Do not assume an endpoint or capability is missing without checking the source code.
- Do not invent filenames, functions, endpoints, or test results.
- Distinguish confirmed facts from recommendations.
- Preserve existing architectural boundaries.
- Do not introduce redundant API abstractions.
- Do not expose direct database access to agents as a shortcut.
- Do not weaken security or authorization.
- Do not migrate to MCP or WebMCP unless a concrete requirement justifies it.
- Do not perform unrelated refactoring.
- Do not modify production code during the planning stage.

## Execution Instructions

**Your first task is planning, not implementation.**

1. Read the repository and documentation.
2. Audit the current implementation.
3. Identify verified API Parity gaps.
4. Design the minimal target architecture.
5. Write a complete, actionable migration plan.
6. Save the plan as `docs/plans/agent-first-api-parity-migration.md` (create the directory if needed).
7. Include a prioritized implementation checklist.

Stop after completing the plan. Do not begin code changes until the plan has been reviewed and explicitly approved.

## Final Objective

Transform the existing application into a system where:

**Anything a user can meaningfully accomplish through the interface can also be accomplished and verified programmatically by an appropriately authorized AI agent, without depending on browser automation for business logic.**

Achieve this with the smallest reasonable set of architectural changes, maximum reuse of existing functionality, and no regression in security, reliability, or user experience.