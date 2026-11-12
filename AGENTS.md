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

10. **StrEnum for All Constants**  
   All fixed values and settings must use `Enum` or `StrEnum` instead of dicts and lists. Keep them separately in models. 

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

19. **Roadmap Alignment and Batch Validation**
    Before dispatch, link each new roadmap task to an existing milestone with `roadmap_milestone` in its YAML and list the task under that milestone. The task's acceptance criteria must identify the evidence it contributes. Update the roadmap first when the task changes its scope. After validating each batch, Codex updates the affected milestones, blockers, next actions and evidence before dispatching more work. Count a milestone toward progress once its outcome passes acceptance. The [Theiss roadmap](.ai/plans/codex/theiss-roadmap.md) owns current milestone status.
