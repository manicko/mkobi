"""API routes package."""

from mkobi.api.routes import (
    admin,
    auth,
    client_errors,
    dashboard_queries,
    dashboards,
    dashboards_access,
    dashboards_crud,
    ingestion_batches,
    users,
)

__all__ = [
    "ingestion_batches",
    "admin",
    "auth",
    "client_errors",
    "dashboards",
    "dashboards_access",
    "dashboards_crud",
    "dashboard_queries",
    "users",
]
