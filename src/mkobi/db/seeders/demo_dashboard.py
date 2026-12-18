"""Managed development/test Demo dashboard provisioner.

Provisions the registered Demo package through the same package apply lifecycle
as any other template and queues its deterministic synthetic fixture through the
managed ingestion lifecycle. Re-running is idempotent and never overwrites
published or uploaded data; an occupied non-Demo name is refused instead of
being replaced.
"""

from __future__ import annotations

import gzip
from typing import Any, cast
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from mkobi.config import get_config
from mkobi.dashboard_packages.demo.fixture import fixture_csv
from mkobi.dashboard_packages.registry import package_available
from mkobi.db.models.dashboard import Dashboard
from mkobi.db.models.dashboard_template_release import DashboardTemplateRelease
from mkobi.db.models.ingestion_batch import IngestionBatch
from mkobi.db.models.user import User
from mkobi.db.session import get_async_sessionlocal
from mkobi.models.dashboard_package import DashboardPackageApplyRequest
from mkobi.models.enums import (
    FileExtensionEnum,
    IngestionBatchStatus,
    UserRole,
)
from mkobi.models.ingestion_batch import BatchCreateRequest, BatchInput
from mkobi.services.dashboard_package_service import DashboardPackageService
from mkobi.services.managed_dashboard_guard import (
    ManagedDashboardGuard,
    package_binding,
    package_data_state,
)
from mkobi.utils.validators import canonical_email

DEMO_NAME = "Demo"
DEMO_FIXTURE_FILENAME = "demo.csv.gz"

_ACTIVE_BATCH_STATUSES = (
    IngestionBatchStatus.ADMITTING,
    IngestionBatchStatus.QUEUED,
    IngestionBatchStatus.PREPARING,
    IngestionBatchStatus.AWAITING_CONFIRMATION,
    IngestionBatchStatus.PUBLISHING,
)


async def _resolve_admin_actor(db: AsyncSession, actor_user_id: UUID | None) -> User:
    """Resolve the active admin that owns the seeded Demo instance."""
    if actor_user_id is not None:
        user = await db.get(User, actor_user_id)
    else:
        email = canonical_email(get_config().admin_username)
        user = await db.scalar(select(User).where(User.email == email))
    if user is None or user.role != UserRole.ADMIN or not user.is_active:
        raise ValueError(
            "The Demo seeder requires an active configured administrator; "
            "seed the admin user first or pass an active admin actor id"
        )
    return cast(User, user)


async def _verify_demo_instance(dashboard: Dashboard, db: AsyncSession) -> None:
    """Refuse an occupied Demo name unless its authoritative release is Demo."""
    release_key = await db.scalar(
        select(DashboardTemplateRelease.package_key).where(
            DashboardTemplateRelease.id == dashboard.template_release_id
        )
    )
    binding = package_binding(dashboard.config)
    if release_key != "demo" or binding is None or binding.package_key != "demo":
        raise ValueError(
            f"Dashboard name {DEMO_NAME!r} is occupied by a non-Demo dashboard "
            f"(id={dashboard.id}); refusing to overwrite it"
        )


async def _publish_fixture(
    db: AsyncSession,
    actor: User,
    dashboard: Dashboard,
) -> tuple[str | None, str]:
    """Queue the deterministic fixture once unless data or a batch exists."""
    state = package_data_state(dashboard.config)
    if state.published_revision is not None:
        return None, "existing"
    active = await db.scalar(
        select(IngestionBatch)
        .where(
            IngestionBatch.dashboard_id == dashboard.id,
            IngestionBatch.status.in_(_ACTIVE_BATCH_STATUSES),
        )
        .order_by(IngestionBatch.created_at.desc())
        .limit(1)
    )
    if active is not None:
        return str(active.id), "queued"
    from mkobi.services.ingestion_batch_service import IngestionBatchService

    config = get_config()
    batch_service = IngestionBatchService(
        ManagedDashboardGuard(actor_user_id=actor.id), config=config
    )
    created = await batch_service.create(
        dashboard.id,
        BatchCreateRequest(
            members=(
                BatchInput(
                    filename=DEMO_FIXTURE_FILENAME,
                    extension=FileExtensionEnum.CSV_GZ,
                ),
            )
        ),
        db,
    )
    member = created.members[0]
    payload = gzip.compress(fixture_csv())

    async def chunks():
        for offset in range(0, len(payload), 8192):
            yield payload[offset : offset + 8192]

    await batch_service.upload_member(
        dashboard.id,
        created.id,
        member.id,
        chunks(),
        "application/gzip",
        db,
    )
    finalized = await batch_service.finalize(dashboard.id, created.id, db)
    return str(finalized.id), "queued"


async def ensure_demo_dashboard(
    db: AsyncSession | None = None,
    actor_user_id: UUID | None = None,
) -> dict[str, Any]:
    """Provision or synchronize the managed Demo dashboard and its fixture.

    Args:
        db: Optional session; when omitted the function owns and commits its
            session. A supplied session keeps the caller's transaction
            ownership for the dashboard apply, while the managed batch service
            owns its own commit boundaries as deployed.
        actor_user_id: Optional active admin actor; otherwise the configured
            administrator is resolved.

    Returns:
        ``dashboard_id``, ``release_id``, ``action``, ``batch_id`` and
        ``data`` (``published`` is represented by the queued batch; a rerun
        reports ``existing``).
    """
    config = get_config()
    if not package_available("demo", config.environment):
        raise ValueError(
            "Dashboard package 'demo' is not available in the "
            f"{config.environment.value!r} environment"
        )
    own_session = db is None
    session: AsyncSession
    if db is None:
        session_factory = await get_async_sessionlocal()
        session = session_factory()
    else:
        session = db
    try:
        actor = await _resolve_admin_actor(session, actor_user_id)
        existing = await session.scalar(
            select(Dashboard).where(Dashboard.name == DEMO_NAME)
        )
        service = DashboardPackageService(ManagedDashboardGuard(actor_user_id=actor.id))
        if existing is None:
            applied = await service.apply(
                "demo",
                DashboardPackageApplyRequest(name=DEMO_NAME),
                session,
            )
            action = "created"
        else:
            await _verify_demo_instance(existing, session)
            applied = await service.apply(
                "demo",
                DashboardPackageApplyRequest(dashboard_id=existing.id),
                session,
            )
            action = "updated"
        if own_session:
            await session.commit()
        dashboard = await session.scalar(
            select(Dashboard)
            .where(Dashboard.id == applied.dashboard_id)
            .execution_options(populate_existing=True)
        )
        assert dashboard is not None
        batch_id, data = await _publish_fixture(session, actor, dashboard)
        if own_session:
            await session.commit()
        return {
            "dashboard_id": str(dashboard.id),
            "release_id": str(dashboard.template_release_id),
            "action": action,
            "batch_id": batch_id,
            "data": data,
        }
    finally:
        if own_session:
            await session.close()
