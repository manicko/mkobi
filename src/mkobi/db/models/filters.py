"""Global filters model."""

from datetime import datetime
from typing import TYPE_CHECKING, Any
from uuid import UUID, uuid4

from sqlalchemy import (
    Column,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    String,
    Table,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from mkobi.db.base import Base
from mkobi.models.enums import FilterType

if TYPE_CHECKING:
    from mkobi.db.models.dashboard import Dashboard


class Filter(Base):
    """Global filters model for dashboards.

    Filters don't belong to a specific dashboard, they are reusable
    across dashboards via many-to-many relationships.
    """

    __tablename__ = "filters"
    __table_args__ = (Index("idx_filters_name", "name", unique=True),)

    id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        primary_key=True,
        default=uuid4,
        server_default=text("gen_random_uuid()"),
    )

    name: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
    )

    type: Mapped[FilterType] = mapped_column(
        Enum(
            FilterType,
            name="filter_type",
            values_callable=lambda enum: [e.value for e in enum],
        ),
        nullable=False,
    )

    config: Mapped[dict[str, Any]] = mapped_column(
        JSONB,
        nullable=False,
        default=dict,
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=text("now()"),
    )

    # Relationship with dashboards through intermediate table
    dashboards: Mapped[list["Dashboard"]] = relationship(
        "Dashboard",
        secondary="dashboard_filters",
        back_populates="filters",
        lazy="selectin",
    )

    def __repr__(self) -> str:
        return f"<Filter id={self.id} name={self.name} type={self.type.value}>"

    def __str__(self) -> str:
        return str(self.name)


# Intermediate table for many-to-many relationship between dashboards and filters
# Primary key on (dashboard_id, filter_id) creates index dashboard_filters_pkey
dashboard_filters = Table(
    "dashboard_filters",
    Base.metadata,
    Column(
        "dashboard_id",
        PG_UUID(as_uuid=True),
        ForeignKey("dashboards.id", ondelete="CASCADE"),
        primary_key=True,
    ),
    Column(
        "filter_id",
        PG_UUID(as_uuid=True),
        ForeignKey("filters.id", ondelete="CASCADE"),
        primary_key=True,
    ),
)
