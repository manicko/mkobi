---
name: Agent Guidelines
description: Обязательные правила и контекст для работы над проектом
alwaysApply: true
---
1. **English Only**  
   All comments, logs, docstrings, error messages, and documentation must be in clear English.

2. **Production Code is King**  
   If tests conflict with architecture or business logic — fix or remove the tests. Never distort production code for tests.

3. **Strict Separation of Concerns**  
   Enforce clear boundaries between UI, API, business logic, and data layers.

4. **Single Responsibility**  
   Modules, services, components, and functions must be small and focused on one thing.

5. **Avoid Overengineering**  
   Prefer simple, obvious, and maintainable solutions over complex abstractions.

6. **Composition Over Inheritance**  
   Prefer composition in both backend and frontend.

7. **Follow Existing Patterns**  
    Respect and follow established patterns and conventions in the codebase. Do not introduce new abstractions without strong justification.   

8. **Meaningful & Consistent Naming**  
    Use clear, concise, and consistent names for files, functions, components, and variables.

9. **Type Safety Everywhere**  
   Use strict TypeScript on frontend and Pydantic v2 + type hints on backend. Share types via OpenAPI. Avoid `any` completely.

10. **Typed Constants and Vocabulary**
   Use Enum/StrEnum for closed vocabulary and appropriate numeric types for numeric constants. Name meaningful internal constants in their owning modules; do not extract every literal or turn deployment policy into a fixed enum.

11. **Pydantic**  
    All models and validation use Pydantic v2 (DTO/validation layer at system boundaries: bot input, settings schemas, future API). Django ORM remains the persistence layer for standard CRUD operations. 

12. **No `print()` Statements**  
    Use proper logging: `logger = logging.getLogger(__name__)`.

13. Use database migrations for all schema changes
    Database structure must be versioned and reproducible.

14. Keep documentation updated continuously
    Architecture decisions, setup instructions, and API usage must always stay current.
15. **Small Modules and Functions**
    Short, focused files and functions give higher ROI in maintenance — they are
    easier to edit, review, and less prone to corruption.

16. **RFC 9457 for API Errors**  
    All API errors must follow RFC 9457 (`application/problem+json`). Use standard HTTP status codes, consistent error structures, and stable error types. Centralize error handling on both backend and frontend.

17. **Workspace Cleanliness**  
    Before creating any file, ask: 1) Is there an exact place for this in the task or module architecture? 2) Is it needed for project operation and future maintenance? If both are no — write only to `.ai/tmp`.

18. **Agent-First / API Parity Rule**
    Every user-facing action must be accessible programmatically via an API, CLI, or callable function, sharing the same business logic as the UI. All filters, sorting, pagination, and search must be testable without browser automation. 
    - Browser automation (agent-browser, Playwright) is available for rendered evidence only — never as a substitute for the parity tests: [browser evidence guide](docs/99-reference/browser-evidence-guide.md).

19. **Dashboard Interaction Standard**
    Every dashboard template that renders charts inherits the platform-wide interaction standard: a draft edit never reaches chart data or chart rendering, chart inputs stay referentially stable, filter dependencies come only from the backend's declared `context_slots`, and Apply follows established per-control evidence rather than a pending request. Never reintroduce a draft-driven chart read or plot render, client-inferred dependencies or a whole-store Apply gate. The owning document is [Dashboard interaction standard](docs/07-frontend/architecture.md#dashboard-interaction-standard-normative); its rulings are `DIA-1`–`DIA-4` in the [decision register](docs/00-overview/decision-register.md#dashboard-interaction-and-rendering).

20. **Objectives Close by Outcome**  
    An objective is closed by evidence, a rejection, or a bounded deferral — never by a moved file; task completion is not an objective transition (see [the objective lifecycle](docs/00-overview/development-process.md#objective-lifecycle)).

21. **Decision Cycles Are Batches**  
    A decision cycle is one execution batch, never a set of sibling tasks: a batch's acceptance is integrated and independent, and a member's completion is not it (see [Execution batches](docs/00-overview/development-process.md#execution-batches)).





