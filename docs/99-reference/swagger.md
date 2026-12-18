---
id: swagger-guide
domain: reference
tags:
  - swagger
  - api
  - documentation
  - authentication
  - testing
  - fastapi
related:
  - run-guide
  - system-overview
  - auth-api
  - dashboards-api
  - backend-architecture
  - api-capability-inventory
  - agent-verification-playbook
---

# Working with Swagger UI at http://localhost:8010/docs/

## Overview

FastAPI provides automatic interactive API documentation using Swagger UI. This allows you to test all API endpoints directly from your browser without needing external tools like curl or Postman.

Base URL: `http://localhost:8010/docs/`

**Tier scope.** This guide describes a development-tier workflow. When
`ENV=production` the application sets `docs_url`, `redoc_url` and
`openapi_url` to `None`, so `/docs`, `/redoc` and `/openapi.json` all return
`404` from the application. In the shipped production topology the real control
is nginx, which proxies only `/api` and the health paths and serves the SPA for
everything else — see
[Deployment](../10-deployment/deployment.md#where-the-api-documentation-surface-is-protected-in-production).

## Getting Started

### 1. Start the Application

Make sure your application is running:

```bash
# Using Docker
docker-compose up -d

# Or directly
uv run uvicorn src.mkobi.main:app --host 0.0.0.0 --port 8000 --reload
```

### 2. Open Swagger UI

Open your browser and navigate to:
```
http://localhost:8010/docs/
```

You should see the interactive API documentation with all available endpoints organized by tags.

## Authentication

Most endpoints require authentication. Here's how to authorize:

### Step 1: Login to Get Token

1. Find the **"auth"** section in Swagger UI
2. Expand **"POST /api/v1/auth/login"**
3. Click **"Try it out"**
4. Enter credentials in the request body:
   ```json
   {
     "email": "admin@example.com",
     "password": "your_password"
   }
   ```
5. Click **"Execute"**
6. Copy the `access_token` value from the response (without quotes)

### Step 2: Authorize Swagger UI

1. Click the **"Authorize"** button at the top of the page
2. In the `HTTPBearer` section, enter your token:
   ```
   Bearer YOUR_ACCESS_TOKEN_HERE
   ```
   (Note: Include the word "Bearer" followed by a space, then your token)
3. Click **"Authorize"** and then **"Close"**

Now you can access all protected endpoints!

## Testing Dashboard Template and Managed APIs

The generic layout, graph, filter, upload, aggregate-read, processing-config and
admin-log endpoints were retired and answer `404`. Use the kept endpoints below
in Swagger UI.

### Browse Dashboard Package Catalog (`GET /api/v1/dashboards/packages`)

1. Find the **"dashboards"** section and expand **"GET /api/v1/dashboards/packages"**.
2. Click **"Try it out"** (admin token required), optionally set `q`, `offset`, `limit`.
3. Click **"Execute"**.
4. Expected response: **200 OK** with `DashboardPackageCatalogPage` (manifest-only
   descriptors `key`, `title`, `version`).

### Preview and Apply a Trusted Template

1. Expand **"POST /api/v1/dashboards/packages/{package_key}/preview"** and execute
   with `{}` (or `{"dashboard_id": "<uuid>"}` for an existing instance). Expected:
   **200 OK** `DashboardPackagePreview`.
2. Expand **"POST /api/v1/dashboards/packages/{package_key}/apply"** and execute
   with `{"name": "My Dashboard", "description": "Optional"}` (no `dashboard_id`
   creates a new instance). Expected: **200 OK** `DashboardPackageApplyResult`.
3. Copy the returned `dashboard_id` for the next calls.

### Dashboard Metadata and Access

1. **GET /api/v1/dashboards/{dashboard_id}** -> `200 OK` `DashboardRead`; note
   `config.package_binding`.
2. **PUT /api/v1/dashboards/{dashboard_id}** with `{"name": "Updated Name"}` or
   `{"description": "..."}` -> `200 OK` `DashboardRead`. Metadata-only: `config`,
   `layout_id`, `template_release_id` and undeclared keys answer `422`.
3. **GET/POST /api/v1/dashboards/{dashboard_id}/access** and
   **DELETE /api/v1/dashboards/{dashboard_id}/access/{user_id}** manage grants.

### Managed Query and Ingestion

1. **POST /api/v1/dashboards/{dashboard_id}/package-query** with
   `{"chart_ids": [], "options": []}` -> `200 OK` `DashboardPackageQueryResponse`
   (options-only discovery); see [Managed Dashboard Query API](../02-dashboards/dashboards-managed-query-api.md).
2. **GET /api/v1/dashboards/{dashboard_id}/ingestion-batches/capabilities** ->
   `200 OK` `BatchCapabilities`.
3. **POST /api/v1/dashboards/{dashboard_id}/ingestion-batches** with
   `{"members": [{"filename": "a.csv", "extension": "csv"}]}` -> `201 Created`
   `BatchStatus`; then upload member files, finalize and load/cancel through the
   remaining ingestion-batch routes (see [Agent verification playbook → Recipe 8](agent-verification-playbook.md#recipe-8--managed-batch-ingestion-create--members--finalize--loadcancel--clear)).
4. **DELETE /api/v1/dashboards/{dashboard_id}/data** -> `200 OK`
   `BatchClearResult`.

Retired paths such as `/api/v1/layouts*`, `/api/v1/graphs*`, `/api/v1/filters*`,
`/api/v1/processing-configs/*`, `/api/v1/admin/logs/*`,
`/api/v1/upload/*` and `/api/v1/data/aggregated` answer `404`; do not use them
as examples.

## Other Useful Endpoints

### Health Check
- **GET /health** - Check application health (root-mounted)
- **GET /health/detailed** - Detailed health with database status (admin, root-mounted)

### Authentication
- **POST /api/v1/auth/login** - Login and get JWT token
- **POST /api/v1/auth/register-request** - Request registration
- **GET /api/v1/auth/me** - Get current user info

### Collection paths
The surviving collection paths are declared — and served — with a trailing
slash. A request without the slash is **not** redirected; it answers `404`, the
same as an undeclared path, so an unauthenticated caller cannot enumerate which
collection paths exist.
- **GET /api/v1/users/** - List all users (admin)
- **POST /api/v1/users/** - Create user (admin)
- **GET /api/v1/dashboards/** - List all dashboards (admin)

`/api/v1/graphs/` and `/api/v1/admin/logs/` were retired and answer `404`.

> **Both redirect directions are disabled.** Setting `redirect_slashes=False`
> removed the reverse redirect too: a declared non-slash path requested **with**
> a trailing slash (for example `GET /health/`, previously `307 → 200`) now
> answers `404`. The scope of the flag is wider than the collection paths
> above — no in-repo caller relies on that direction.

## Troubleshooting

### 405 Method Not Allowed
If you get `405` on `POST /api/v1/dashboards/`, that is expected: dashboard
creation moved to `POST /api/v1/dashboards/packages/{package_key}/apply` and the
surviving collection path serves only `GET`.

If a removed path such as `/api/v1/layouts*` returns `404`, it was retired with
the Generic dashboard configuration surface; no route module registers it.

### 422 / 500 on Dashboard Updates
1. `PUT /api/v1/dashboards/{id}` accepts only `name` and `description`; a
   `config`, `layout_id`, `template_release_id` or other undeclared key answers
   `422` naming the field.
2. Check the trusted template apply response for validation errors on package
   preview/apply; package structure is owned there, not by dashboard metadata update.
3. A removed route that appears to 500 is not a route — verify the path against
   the OpenAPI document and the current capability inventory.

### Authentication Issues
- **401 Unauthorized**: Token missing or invalid
- **403 Forbidden**: Token valid but insufficient permissions

## Tips

1. **Use "Try it out"** - Each endpoint has a "Try it out" button for interactive testing
2. **Check response codes** - Successful operations return:
   - 200: Success (GET, PUT)
   - 201: Created (POST)
   - 204: No Content (DELETE)
3. **View schemas** - Click on model names to see request/response schemas
4. **Export** - In the development tier you can export API definitions in OpenAPI format; in production the schema surface is closed (see the tier scope above)

## Project Structure

The API implementation follows Clean Architecture:
- `src/mkobi/api/routes/` — API route handlers per domain (auth, users, admin, dashboards, dashboard packages/queries, ingestion batches, client errors; `filters.py` is a route-less placeholder)
- `src/mkobi/services/` — Business logic services
- `src/mkobi/db/repositories/` — Data access layer
- `src/mkobi/models/` — Pydantic models for request/response validation
- `src/mkobi/db/models/` — SQLAlchemy ORM models

## Related Docs

- [API capability inventory](api-capability-inventory.md) — every mounted operation with its gate and twin test
- [Agent verification playbook](agent-verification-playbook.md) — browserless end-to-end recipes per capability
