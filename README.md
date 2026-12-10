# mkobi - BI Dashboard System

A web application for uploading, processing and visualizing data with an access control system.

## Features

- Uploading CSV and CSV.gz files with automatic processing via Polars
- Creating interactive dashboards with charts (bar, line, pie, table)
- Flexible data filtering system (year, category, brand)
- User management with roles (admin, editor, viewer)
- Configurable dashboards through configuration
- JWT authentication with bcrypt hashing
- Asynchronous data processing using SQLAlchemy and asyncpg

## Technology Stack

### Backend
- **FastAPI** - web framework
- **Polars** - data processing (pandas is not used)
- **SQLAlchemy** (async) + **asyncpg** - PostgreSQL access
- **Pydantic** - data validation
- **JWT + bcrypt** - authentication
- **Alembic** - database migrations
- **uv** - dependency management
- **pytest** - testing

### Frontend
- **React 18+** (TypeScript) + **Vite**
- **Material UI v5** / **Ant Design**
- **TanStack Query** - state management
- **React Hook Form + Zod** - forms
- **Plotly.js React** - charts
- **Axios** - HTTP client

## Project Structure

```
mkobi/
├── alembic/              # Database migrations
├── frontend/             # React SPA application
│   ├── src/
│   │   ├── app/         # Providers and routes
│   │   ├── features/    # Features (auth, dashboards, upload, users, admin)
│   │   └── shared/      # Shared components and API
│   └── package.json
├── src/mkobi/           # Python backend
│   ├── api/             # FastAPI routes
│   ├── core/            # Core components (security, permissions, logging)
│   ├── dashboards/      # Dashboards and components
│   ├── data/            # Upload, processing, data storage
│   ├── db/              # Database models, repositories, sessions
│   ├── models/          # Pydantic models
│   ├── services/        # Business logic
│   ├── settings/        # Configuration (app.yaml, .env)
│   ├── utils/           # Utilities
│   └── workers/         # Background tasks
├── tests/               # Tests
├── nginx/               # Nginx configuration
├── docker-compose.yml   # Docker Compose config
├── Dockerfile           # Docker image
└── pyproject.toml      # Python dependencies
```

## Quick Start

### Prerequisites
- Python 3.12+
- uv (Python package manager)
- Docker and Docker Compose
- Node.js 18+ (for the frontend)

### Local Development

1. Clone the repository:
```bash
git clone <repository-url>
cd mkobi
```

2. Install dependencies:
```bash
uv sync
```

3. Configure the environment variables:
```bash
cp .env.example .env
# Edit .env to match your settings
```

4. Start PostgreSQL and Redis (via Docker):
```bash
docker-compose up -d postgres redis
```

5. Apply migrations:
```bash
uv run alembic upgrade head
```

6. Start the backend:
```bash
uv run uvicorn src.mkobi.app:app --reload --host 0.0.0.0 --port 8010
```

7. Start the frontend (in another terminal):
```bash
cd frontend
npm install
npm run dev
```

### Running via Docker

```bash
docker-compose up -d --build
```

The application will be available at: http://localhost:8010

## Configuration

Configuration is loaded from several sources (in priority order):
1. Environment variables (`DATABASE__HOST`, `DATABASE__PORT`)
2. Docker secrets (`DATABASE__PASSWORD_FILE`)
3. `.env` file
4. `app.yaml` (non-sensitive settings)
5. Default values

Sensitive data (passwords, JWT keys) is stored only in environment variables.

## Roles and Access

- **Admin**: full access - dashboard CRUD, user management, granting access
- **Editor**: uploading CSV files, triggering data recalculation
- **Viewer**: dashboard viewing only

## Managed dashboards (current data contract)

- **Reduced stored grain.** A managed package stores one aggregate row per retained grain:
  `date`, `audience`, `category`, `advertiser`, `brand`, plus the one segment dimension of a
  profile chart. The raw `source_channel` is a preprocessing input and is never stored; the G10
  `channel` is derived from `tvCompanyName`.
- **Eight stored graphs for eleven charts.** The Theiss package resolves its G01-G04 BAR charts onto
  one shared base graph and keeps G11 (`weekly-weight-scatter`) on its own copy of the same grain.
- **APPEND adds; RESET + LOAD replaces.** On a managed dashboard APPEND inserts a new key and merges
  an existing key additively from its stored components. Legacy and generic dashboards keep
  replace-by-key APPEND. Reset data followed by a fresh import replaces, and a correction that
  changes a dimension is routed there.
- **Three-level overlap.** Overlap is classified at the segment-graph grain: `none` publishes,
  `date_overlap` publishes with a notice, and `key_overlap` (Level 3) stops in
  `AWAITING_CONFIRMATION` until the operator chooses **Append anyway**. The confirmation is bound to
  the digest of the report the operator saw, so a moved revision re-confirms and a stale digest is
  refused. Partial batches are valid; there is no channel-completeness rule.

Decisions: [ADR-008](docs/90-adr/adr-008-theiss-row-reduction-grain-and-collapse.md), with the ruling
rows `TRR-R1`-`TRR-R6` in the [decision register](docs/00-overview/decision-register.md). Current
milestones: [roadmap](docs/ROADMAP.md). Behaviour detail: [processing API](docs/03-processing/processing-api.md#processing-modes).

## API Endpoints

### Auth
- `POST /api/v1/auth/login` - log in to the system
- `POST /api/v1/auth/register-request` - registration request
- `GET /api/v1/auth/me` - current user profile

### Dashboards
- `GET /api/v1/dashboards/my` - list of available dashboards
- `GET /api/v1/dashboards/:id` - dashboard details
- `POST /api/v1/dashboards` - create (admin)
- `PUT /api/v1/dashboards/:id` - update (admin)
- `DELETE /api/v1/dashboards/:id` - delete (admin)

### Data
- `GET /api/v1/data/aggregated` - aggregated data for charts
- `POST /api/v1/upload/:dashboard_id` - data file upload

### Admin
- `GET /api/v1/admin/users` - user management
- `GET /api/v1/admin/registration-requests` - registration requests
- `GET /api/v1/admin/logs` - processing logs

## Testing

```powershell
.\Makefile.ps1 uv-sync
.\Makefile.ps1 fe-install
.\Makefile.ps1 test-fast
.\Makefile.ps1 fe-test-fast
```

The fast commands run host-native smoke checks without coverage or services.
Use `fe-test-fast <file-filter>` for a frontend change and
`test-up` followed by `test-select <pytest-args>` for backend integration checks.

Before handing off a candidate, run `test-all` for the full backend coverage gate,
`check` for lint, typecheck, frontend coverage and migration drift, and
`npm --prefix frontend run build` for the production build. See the
[testing guide](docs/06-backend/testing.md#running-tests) for prerequisites and scope.

## License

MIT License
