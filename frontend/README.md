# Frontend

React + TypeScript single-page application. It is built with Vite and served by
the FastAPI host; all data and business logic come from the REST API, so the
frontend owns presentation and client-side state only.

Source layout follows Feature-Sliced Design: `src/app` composes providers and
routing, `src/features` holds business features, and `src/shared` holds the API
client, shared components and contract-derived types.

## Commands

Run these from `frontend/`, or with `npm --prefix frontend run <command>` from the
repository root.

| Command | Purpose |
| --- | --- |
| `npm install` | Install the dependencies pinned by `package-lock.json` |
| `npm run dev` | Vite development server on port 5173; proxies `/api` to the backend |
| `npm run build` | Typecheck (`tsc -b`) and produce the production bundle |
| `npm run lint` | ESLint over the frontend tree |
| `npm run test` | Vitest with the coverage thresholds in `vite.config.ts` |
| `npm run generate` | Regenerate the OpenAPI-derived client types and constraint projections from the committed schema |
| `npm run check` | Verify those generated modules are current; writes nothing and exits non-zero on drift |

`npm run generate` and `npm run check` read the committed OpenAPI document. They
do not contact a running server; the backend export is a separate, pinned step
described in [Configuration](../docs/06-backend/configuration.md).

## Documentation

Maintained frontend documentation lives under [`docs/07-frontend/`](../docs/07-frontend/):

- [Frontend Architecture](../docs/07-frontend/architecture.md) — layering, HTTP
  client, TanStack Query and the managed V2 surface.
- [FSD Structure](../docs/07-frontend/fsd-structure.md) — the folder tree and
  import boundaries.
- [Pages](../docs/07-frontend/pages.md) — routes and page composition.
- [Auth Flow](../docs/07-frontend/auth-flow.md) — token storage, refresh and
  role-based access.
- [Upload UI](../docs/07-frontend/upload-ui.md) — the legacy upload modal and the
  managed batch dialog.
- [Frontend Security](../docs/07-frontend/frontend-security.md) — CORS, upload
  validation and content security.

The project-wide documentation index is [`docs/README.md`](../docs/README.md).
