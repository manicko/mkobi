"""Immutable projection of one validated dashboard package release."""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import (
    DateTime,
    Integer,
    String,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column

from mkobi.db.base import Base


class DashboardTemplateRelease(Base):
    """Catalog release installed by the versioned migration authority only.

    The row is a projection of the validated repository registry. ``id`` is the
    deterministic UUIDv5 from :func:`mkobi.dashboard_packages.release.release_identifier`;
    PostgreSQL triggers refuse every ordinary INSERT, UPDATE, DELETE and TRUNCATE,
    and the package apply lifecycle merely references an installed row.
    """

    __tablename__ = "dashboard_template_releases"
    __table_args__ = (
        UniqueConstraint(
            "release_digest", name="uq_dashboard_template_releases_digest"
        ),
        UniqueConstraint(
            "package_key",
            "version",
            name="uq_dashboard_template_releases_package_version",
        ),
    )

    id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        primary_key=True,
    )
    package_key: Mapped[str] = mapped_column(String(255), nullable=False)
    schema_version: Mapped[int] = mapped_column(Integer, nullable=False)
    version: Mapped[str] = mapped_column(String(64), nullable=False)
    processor_key: Mapped[str] = mapped_column(String(255), nullable=False)
    processor_version: Mapped[int] = mapped_column(Integer, nullable=False)
    release_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    definition: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=text("now()"),
    )

    def __repr__(self) -> str:
        return (
            f"<DashboardTemplateRelease id={self.id} "
            f"key={self.package_key} version={self.version}>"
        )
