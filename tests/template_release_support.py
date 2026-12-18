"""Release-backed dashboard fixture helper for the test suite.

The production schema requires ``dashboards.template_release_id`` on every row.
Tests that seed ordinary dashboard fixtures bind them to the installed release
projection id of a registered package (Theiss by default), computed from the
same registry admission used by the migration.
"""

from __future__ import annotations

from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from mkobi.dashboard_packages.registry import load_package_release
from mkobi.dashboard_packages.release import validated_release_identifier
from mkobi.db.models.dashboard import Dashboard
from mkobi.db.repositories.access_repo import AccessRepository
from mkobi.db.repositories.dashboard_repo import DashboardRepository
from mkobi.models.dashboard import DashboardRead
from mkobi.models.enums import DashboardPermission
from mkobi.services.dashboard_service import DashboardService


def release_id_for_key(key: str) -> UUID:
    """Return the deterministic installed release id for one registered key."""
    return validated_release_identifier(load_package_release(key))


THEISS_RELEASE_ID = release_id_for_key("theiss")
DEMO_RELEASE_ID = release_id_for_key("demo")


async def create_dashboard_row(
    db: AsyncSession,
    *,
    name: str,
    release_key: str = "theiss",
    template_release_id: UUID | None = None,
    grant_user_id: UUID | None = None,
    **kwargs: Any,
) -> Dashboard:
    """Create one release-backed dashboard row for test fixtures."""
    release_id = (
        template_release_id
        if template_release_id is not None
        else release_id_for_key(release_key)
    )
    dashboard = await DashboardRepository().create(
        db,
        template_release_id=release_id,
        name=name,
        **kwargs,
    )
    assert dashboard is not None
    if grant_user_id is not None:
        await AccessRepository().grant_access(
            db=db,
            user_id=grant_user_id,
            dashboard_id=dashboard.id,
            permission=DashboardPermission.ADMIN,
        )
    return dashboard


async def create_dashboard_fixture(
    *,
    name: str,
    config: dict[str, Any],
    owner_id: UUID,
    db: AsyncSession,
    description: str | None = None,
    layout_id: UUID | None = None,
) -> DashboardRead:
    """Release-backed replacement for fixture writers of ``create_dashboard``.

    Preserves the former service fixture semantics (trusted release reference,
    owner admin grant and the read projection) without using the retired blank
    creation path.
    """
    dashboard = await create_dashboard_row(
        db,
        name=name,
        config=config,
        created_by=owner_id,
        description=description,
        layout_id=layout_id,
        grant_user_id=owner_id,
    )
    service = DashboardService(DashboardRepository(), AccessRepository())
    fresh = await service.dashboard_repo.get(dashboard.id, db)
    assert fresh is not None
    return await service._dashboard_to_read(fresh, db, DashboardPermission.ADMIN)
