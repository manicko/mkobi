from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from mkobi.models.enums import ProcessingStatus
from mkobi.models.list_pagination import DEFAULT_LIST_LIMIT, DEFAULT_LIST_SKIP


class ProcessingLogFilter(BaseModel):
    """Model for filtering processing logs."""

    dashboard_id: UUID | None = None
    status: ProcessingStatus | None = None
    date_from: datetime | None = None
    date_to: datetime | None = None
    skip: int = DEFAULT_LIST_SKIP
    limit: int = DEFAULT_LIST_LIMIT

    model_config = ConfigDict(
        from_attributes=True,
        json_schema_extra={
            "example": {
                "dashboard_id": "550e8400-e29b-41d4-a716-446655440000",
                "status": "failed",
                "date_from": "2026-04-01",
                "date_to": "2026-04-30",
                "skip": 0,
                "limit": 100,
            }
        },
    )


class ProcessingLogCreate(BaseModel):
    """Model for creating processing log."""

    dashboard_id: UUID | None = None
    status: ProcessingStatus
    message: str | None = None

    model_config = ConfigDict(
        from_attributes=True,
        json_schema_extra={
            "example": {
                "dashboard_id": "550e8400-e29b-41d4-a716-446655440000",
                "status": "started",
                "message": "Processing started",
            }
        },
    )


class ProcessingLogUpdate(BaseModel):
    """Model for updating processing log."""

    status: ProcessingStatus | None = None
    message: str | None = None
    started_at: datetime | None = None
    finished_at: datetime | None = None
    # Error code for RFC 7807 compliant error reporting when processing fails
    error_code: str | None = None
    # Structured, client-facing detail for a failure (e.g. skipped chart names).
    # None when there is nothing beyond `message`; never raw exception text.
    detail: str | None = None

    model_config = ConfigDict(
        from_attributes=True,
        json_schema_extra={
            "example": {
                "status": "failed",
                "message": "Processing failed due to error",
                "finished_at": "2026-04-24T16:03:15+03:00",
            }
        },
    )


class ProcessingLogRead(BaseModel):
    """Model for reading processing log data."""

    id: UUID
    dashboard_id: UUID | None = None
    # Served from a joined ``dashboards.name`` scalar on every log read (see
    # ``ProcessingLogRepository._log_projection``); the ``ProcessingLog.dashboard``
    # entity is refused, so this is a projection, not a relationship load.
    dashboard_name: str | None = None
    status: ProcessingStatus
    message: str | None = None
    started_at: datetime | None = None
    finished_at: datetime | None = None
    # Error code for RFC 7807 compliant error reporting when processing fails
    error_code: str | None = None
    # Structured, client-facing detail for a failure (e.g. skipped chart names).
    # None when there is nothing beyond `message`; never raw exception text.
    detail: str | None = None

    model_config = ConfigDict(
        from_attributes=True,
        json_schema_extra={
            "example": {
                "id": "550e8400-e29b-41d4-a716-446655440000",
                "dashboard_id": "550e8400-e29b-41d4-a716-446655440001",
                "dashboard_name": "Sales Dashboard",
                "status": ProcessingStatus.COMPLETED,
                "message": "Processing completed successfully",
                "started_at": "2026-04-24T16:02:46+03:00",
                "finished_at": "2026-04-24T16:03:15+03:00",
            }
        },
    )
