"""Read-only access to the immutable dashboard template release projection."""

from typing import cast
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from mkobi.db.models.dashboard_template_release import DashboardTemplateRelease


class DashboardTemplateReleaseRepository:
    """Read installed release rows; admission is owned by the migration."""

    async def get(
        self, release_id: UUID, db: AsyncSession
    ) -> DashboardTemplateRelease | None:
        """Return the installed release row with ``release_id`` or ``None``."""
        result = await db.execute(
            select(DashboardTemplateRelease).where(
                DashboardTemplateRelease.id == release_id
            )
        )
        return cast(DashboardTemplateRelease | None, result.scalar_one_or_none())

    async def get_by_digest(
        self, release_digest: str, db: AsyncSession
    ) -> DashboardTemplateRelease | None:
        """Return the installed release row with the complete release digest."""
        result = await db.execute(
            select(DashboardTemplateRelease).where(
                DashboardTemplateRelease.release_digest == release_digest
            )
        )
        return cast(DashboardTemplateRelease | None, result.scalar_one_or_none())

    async def get_by_release(
        self, package_key: str, version: str, db: AsyncSession
    ) -> DashboardTemplateRelease | None:
        """Return the installed release row for one package version."""
        result = await db.execute(
            select(DashboardTemplateRelease).where(
                DashboardTemplateRelease.package_key == package_key,
                DashboardTemplateRelease.version == version,
            )
        )
        return cast(DashboardTemplateRelease | None, result.scalar_one_or_none())
