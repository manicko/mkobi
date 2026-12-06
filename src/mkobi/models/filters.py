from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from mkobi.models.enums import FilterType
from mkobi.models.types import FilterConfigDict


class FilterBase(BaseModel):
    """Base model for filters."""

    name: str
    type: FilterType
    config: FilterConfigDict

    model_config = ConfigDict(
        from_attributes=True,
        json_schema_extra={
            "example": {
                "name": "Year Filter",
                "type": "select",
                "config": {"field": "year", "source": "dims", "multi": False},
            }
        },
    )


class FilterCreate(FilterBase):
    """Model for creating filter."""

    pass


class FilterUpdate(BaseModel):
    """Model for updating filter."""

    name: str | None = None
    type: FilterType | None = None
    config: FilterConfigDict | None = None

    model_config = ConfigDict(
        from_attributes=True,
        json_schema_extra={
            "example": {
                "name": "Updated Year Filter",
                "type": "multiselect",
                "config": {"field": "year", "source": "dims", "multi": True},
            }
        },
    )


class FilterRead(FilterBase):
    """Model for reading filter data."""

    id: UUID
    created_at: datetime | None = None

    model_config = ConfigDict(
        from_attributes=True,
        json_schema_extra={
            "example": {
                "id": "550e8400-e29b-41d4-a716-446655440000",
                "name": "Year Filter",
                "type": "select",
                "config": {"field": "year", "source": "dims", "multi": False},
                "created_at": "2026-04-24T16:02:46+03:00",
            }
        },
    )


class DashboardFilterBindResponse(BaseModel):
    """Response returned after binding a filter to a dashboard.

    ``bound`` distinguishes a fresh binding (``True``) from one that already
    existed (``False``); the bind itself is idempotent, so the caller reads the
    flag rather than the status code to tell the two apart.
    """

    message: str
    bound: bool

    model_config = ConfigDict(
        from_attributes=True,
        json_schema_extra={
            "example": {
                "message": "Filter bound to dashboard",
                "bound": True,
            }
        },
    )
