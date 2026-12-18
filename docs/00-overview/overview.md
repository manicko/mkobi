---
id: system-overview
domain: overview
tags:
  - architecture
  - technology-stack
  - entities
  - roles
  - permissions
  - api-overview
related:
  - data-flow
  - auth-api
  - dashboards-api
  - backend-architecture
  - security-overview
---

# System Overview

## Purpose

A web application for:

* Uploading CSV and CSV.gz data files through managed ingestion batches into template-bound dashboards
* Processing the ingested data
* Storing aggregated results
* Displaying data in managed template dashboards
* Managing user access control

---

## Technology Stack

| Layer            | Technology                                |
| ---------------- | ----------------------------------------- |
| Backend          | **FastAPI**                               |
| Frontend         | **React 18+ (TypeScript) + Vite**        |
| UI Kit           | **Material UI v5** or **Ant Design**     |
| State Management | **TanStack Query** (React Query)          |
| Forms            | **React Hook Form + Zod**                |
| Charts           | **Plotly.js React**                       |
| File Upload      | **react-dropzone**                        |
| HTTP Client      | **Axios** (with JWT interceptors)         |
| Notifications    | **react-hot-toast**                       |
| Data Processing  | **Polars** (pandas is forbidden)          |
| Storage          | **PostgreSQL**                            |
| Validation       | **Pydantic v2**                           |
| Auth             | **JWT + bcrypt**                          |
| Testing          | **pytest**                                |
| Logging          | **Python logging**                        |
| Env/Deps         | **uv**                                    |
| Temp Files       | **Configured staging root** (`UPLOAD__TEMP_DIR`) with a per-user `users/<uuid>` tree |
| ORM              | **SQLAlchemy 2.0 (async)**               |
| Migrations       | **Alembic**                               |
| DB Driver        | **asyncpg**                               |
| Rate Limiting    | **Redis** (async operations)              |

---

## Core Entities

### User

| Field          | Type   | Description                    |
| -------------- | ------ | ------------------------------ |
| id             | UUID   | Primary key                    |
| email          | TEXT   | Unique, not null               |
| password_hash  | TEXT   | Bcrypt hash                    |
| role           | TEXT   | `admin` \| `editor` \| `viewer` |
| is_active      | BOOL   | Account activation flag        |
| force_password_change | BOOL | Forces password change on next login |

> The `UserRead` Pydantic model exposes a computed `display_name` field derived from the email prefix (text before `@`). This field is included in all API responses returning user data (login, profile, user management). The `force_password_change` field is also included in login responses; when `true`, the frontend redirects to the forced password change page.

### Dashboard

| Field       | Type   | Description                          |
| ----------- | ------ | ------------------------------------ |
| id          | UUID   | Primary key                          |
| name        | TEXT   | Unique, not null                     |
| config      | JSONB  | Package binding and template structure |
| template_release_id | UUID | References trusted template release |

### Access

| Field        | Type   | Description                     |
| ------------ | ------ | ------------------------------- |
| user_id      | UUID   | References users.id             |
| dashboard_id | UUID   | References dashboards.id        |

### Aggregated Data

| Field        | Type   | Description                                |
| ------------ | ------ | ------------------------------------------ |
| dashboard_id | UUID   | References dashboards.id                   |
| dims         | JSONB  | Dimension values (filter and axis data)    |
| metrics      | JSONB  | Metric values (display data)               |

### Access

| Field        | Type   | Description                     |
| ------------ | ------ | ------------------------------- |
| user_id      | UUID   | References users.id             |
| dashboard_id | UUID   | References dashboards.id        |
| permission   | TEXT   | `view` \| `edit` \| `admin`     |

### Registration Request

| Field           | Type   | Description                     |
| --------------- | ------ | ------------------------------- |
| id              | UUID   | Primary key                     |
| email           | TEXT   | Unique, not null                |
| status          | TEXT   | `pending` \| `approved` \| `rejected` |
| requested_by_ip | INET   | IP address of requester         |
| reviewed_by     | UUID   | Admin who reviewed              |
| reviewed_at     | TIMESTAMPTZ | Review timestamp           |

### Dashboard Filter Value

| Field        | Type   | Description                                   |
| ------------ | ------ | --------------------------------------------- |
| id           | BIGINT | Auto-incrementing primary key                 |
| dashboard_id | UUID   | References dashboards.id (CASCADE on delete)  |
| filter_name  | TEXT   | Filter/dimension name (e.g., "category")      |
| filter_value | TEXT   | Distinct value for the filter (e.g., "Food")  |

> The `dashboard_filter_values` table remains shared infrastructure and retained
> history for the worker's filter-vocabulary rebuild. The standalone
> `filter-values` route was retired; managed option pages are served by the
> package-query operation. See [Processing Schema](../09-database/schema-processing.md)
> for the full table definition.

### Dashboard-Filter Binding

| Field        | Type   | Description                     |
| ------------ | ------ | ------------------------------- |
| dashboard_id | UUID   | References dashboards.id        |
| filter_id    | UUID   | References filters.id           |

> Filter binding rows are retained infrastructure; the generic dashboard filter
> binding routes were retired and managed filters are declared by the trusted
> template package. See [Database Schema](../09-database/) for full table
> definitions and indexes.

---

## Roles & Permissions

### Admin

* Creates dashboards from trusted template packages; edits metadata and deletes
* Manages users
* Grants access permissions

### Editor

* Uploads CSV files through managed ingestion batches
* Reads managed dashboards through package-query

### Viewer

* Read-only access

> See [Auth & Access Control](../01-auth/) for detailed authentication and authorization flows.

---

## API Overview

The FastAPI backend exposes the following endpoint groups:

| Group               | Description                                    | Access        |
| ------------------- | ---------------------------------------------- | ------------- |
| Auth                | Login, register-request, change-password, refresh (cookie-based), logout, me | Public/Any    |
| Users               | CRUD operations                                | Admin         |
| Dashboards          | List/detail, metadata-only update, delete, access management, package catalog/preview/apply | Admin+ |
| Managed Query       | `POST /dashboards/{dashboard_id}/package-query` chart/option read | Any authenticated with access |
| Managed Ingestion   | Ingestion-batch create/upload/finalize/load/cancel, capabilities and data clear | Dashboard write access |
| Admin               | User management, registration requests, temp password retrieval | Admin |
| Health              | Health checks                                  | Public        |

The Generic layout, graph, filter, processing-config, upload-status, aggregate-read
and admin-log routes were retired and answer `404`; `POST /api/v1/dashboards/`
answers `405` on the surviving collection path. `/api/v1/filters` is a
route-less placeholder module.

> See [API Capability Inventory](../99-reference/api-capability-inventory.md) for the complete endpoint listing with its authorization gates.

---

## Internationalization Support

The system fully supports both Cyrillic and Latin character sets across all layers:

- **Database:** PostgreSQL with UTF-8 encoding stores all text data without character set restrictions
- **Backend:** Polars and SQLAlchemy handle Unicode strings natively; all string fields accept Cyrillic and Latin characters
- **Frontend:** React renders Cyrillic and Latin text correctly in all UI components (graphs, tables, filters)
- **Date format:** The standard date format for user-facing displays is `dd/mm/yyyy`. The package processing configuration supports flexible date parsing (`date_format` setting) for various input formats.

This enables Russian and English language content to be displayed side-by-side in dashboard data, chart labels, and filter values.

---

## Related Docs

* [Data Flow](data-flow.md) — End-to-end managed ingestion-to-display pipeline
* [Authentication API](../01-auth/auth-api.md) — JWT auth and role definitions
* [Backend Architecture](../06-backend/architecture.md) — Clean Architecture and layer design
* [Security Overview](../08-security/security-overview.md) — Security constraints and measures
* [Deployment](../10-deployment/deployment.md) — Production deployment options
