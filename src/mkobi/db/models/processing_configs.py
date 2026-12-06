"""Processing configuration model for dashboards."""

from datetime import datetime
from typing import TYPE_CHECKING, Any
from uuid import UUID

from sqlalchemy import (
    DateTime,
    ForeignKey,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from mkobi.db.base import Base

if TYPE_CHECKING:
    from mkobi.db.models.dashboard import Dashboard


class ProcessingConfig(Base):
    """Processing configuration model for dashboard data.

    Stores data processing configuration specific to each dashboard.
    Related to dashboard with one-to-one relationship.
    """

    __tablename__ = "processing_configs"

    dashboard_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("dashboards.id", ondelete="CASCADE"),
        primary_key=True,
    )

    settings: Mapped[dict[str, Any]] = mapped_column(
        JSONB,
        nullable=False,
        default=dict,
    )

    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=text("now()"),
    )

    # Relationship with dashboard
    dashboard: Mapped["Dashboard"] = relationship(
        "Dashboard",
        back_populates="processing_config",
        lazy="selectin",
    )

    def __repr__(self) -> str:
        return f"<ProcessingConfig dashboard_id={self.dashboard_id}>"

    def __str__(self) -> str:
        return f"ProcessingConfig for dashboard {self.dashboard_id}"
