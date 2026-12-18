"""Repository for working with dashboards.

Provides CRUD methods for Dashboard model.
All methods use contextual session management and handle errors.
"""

from typing import Any, cast
from uuid import UUID

from sqlalchemy import delete, select, update
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import raiseload, selectinload

from mkobi.core.logging_config import get_logger
from mkobi.db.models import access as access_model, dashboard as dashboard_model
from mkobi.db.models.processing_logs import ProcessingLog
from mkobi.interfaces.repository_interfaces import IDashboardRepository
from mkobi.models.enums import ErrorCode
from mkobi.utils.exceptions import AppException

logger = get_logger(__name__)

#: Dashboard relationships no metadata read consumes.
#:
#: Every one is ``lazy="selectin"`` on the model, so an unadorned entity read
#: fires a batched select for each. Two of them reach ``aggregated_data`` -- the
#: dashboard's own, and ``Graph.aggregated_data`` transitively, because loading
#: ``graphs`` loads ``Graph`` instances whose relationship is also eager -- which
#: is why a metadata read scaled with stored aggregate volume. They are refused
#: because no caller reads them. ``layout`` is deliberately not in the list: the
#: detail and update responses serialise it, and a named ``selectinload`` would
#: override a wildcard anyway; naming the refusals keeps that one allowed load
#: visible.
_UNUSED_RELATIONSHIPS = (
    "accesses",
    "users",
    "graphs",
    "aggregated_data",
    "filters",
    "processing_config",
    "processing_logs",
    "filter_values",
)


def _metadata_only(*, with_layout: bool = False):
    """Loader options for a dashboard metadata read.

    Refuses the eight relationships no caller reads, so the read is bounded and
    independent of the aggregate volume, and an accidental access to one raises
    an ``InvalidRequestError`` instead of silently loading. ``layout`` is not
    refused: it is ``lazy="selectin"`` on the mapper, so every metadata read
    loads it through the mapper default whether or not ``with_layout`` is set.
    ``with_layout=True`` adds the explicit ``selectinload`` for the callers whose
    response serialises it; that documents the dependency and keeps the read
    independent of a future mapper-default change. ``with_layout=False`` does
    not suppress the load, so a caller that truly must not read ``layout`` needs
    a different helper.
    """
    options = [
        raiseload(getattr(dashboard_model.Dashboard, name))
        for name in _UNUSED_RELATIONSHIPS
    ]
    if with_layout:
        options.append(selectinload(dashboard_model.Dashboard.layout))
    return options


class DashboardRepository(IDashboardRepository):
    """Repository for operations with dashboards.

    Provides methods for creating, reading, updating and deleting
    dashboards in the database. All operations are performed within a
    separate database session with automatic transaction management.
    Implements IDashboardRepository interface.
    """

    async def get(self, id: UUID, db: AsyncSession) -> dashboard_model.Dashboard | None:
        """Get dashboard by ID with its layout and no other relationship.

        The detail DTO reads scalars plus ``layout``; every other relationship is
        refused, so the read never touches the dashboard's aggregate volume.

        Args:
            id: Dashboard identifier (UUID).

        Returns:
            Dashboard model or None if not found.
        """
        try:
            result = await db.execute(
                select(dashboard_model.Dashboard)
                .where(dashboard_model.Dashboard.id == id)
                .options(*_metadata_only(with_layout=True))
            )
            dashboard = result.scalar_one_or_none()
            if dashboard:
                logger.info("Dashboard retrieved", extra={"id": str(id)})
            else:
                logger.warning("Dashboard not found", extra={"id": str(id)})
            return cast(dashboard_model.Dashboard | None, dashboard)
        except SQLAlchemyError as e:
            logger.error(
                "Error getting dashboard", extra={"id": str(id), "error": str(e)}
            )
            raise

    async def get_by_user(
        self,
        user_id: UUID,
        db: AsyncSession,
        is_admin: bool = False,
        limit: int | None = None,
        skip: int = 0,
    ) -> list[tuple[dashboard_model.Dashboard, str | None]]:
        """Get dashboards available to user with their access permission.

        The page is a **total order**: ``created_at`` ascending, then ``id``.
        ``created_at`` is the user-visible column both list DTOs publish, and
        the primary key breaks a tie, so offset paging over dashboards created
        in the same instant can neither repeat nor skip a row.

        Args:
            user_id: User identifier (UUID).
            db: Async database session.
            is_admin: If True, returns all dashboards (admin bypass).
            limit: Optional maximum number of rows; ``None`` returns all.
            skip: Number of rows to skip (offset).

        Returns:
            List of tuples (dashboard, permission) where permission is the user's
            access level or None for admin bypass.
        """
        try:
            if is_admin:
                # Admin bypass: return all dashboards without access check
                query = (
                    select(dashboard_model.Dashboard)
                    .options(*_metadata_only())
                    .order_by(
                        dashboard_model.Dashboard.created_at,
                        dashboard_model.Dashboard.id,
                    )
                )
                if limit is not None:
                    query = query.offset(skip).limit(limit)
                result = await db.execute(query)
                dashboards = list(result.scalars().all())
                logger.info(
                    "All dashboards retrieved for admin user",
                    extra={"user_id": str(user_id), "count": len(dashboards)},
                )
                # For admin, permission is None (admin bypass)
                return [(d, None) for d in dashboards]

            query = (
                select(
                    dashboard_model.Dashboard, access_model.DashboardAccess.permission
                )
                .join(access_model.DashboardAccess)
                .where(access_model.DashboardAccess.user_id == user_id)
                .options(*_metadata_only())
                .order_by(
                    dashboard_model.Dashboard.created_at,
                    dashboard_model.Dashboard.id,
                )
            )
            if limit is not None:
                query = query.offset(skip).limit(limit)
            result = await db.execute(query)
            results = result.all()
            dashboards = [(row[0], row[1]) for row in results]
            logger.info(
                "Dashboards retrieved for user",
                extra={"user_id": str(user_id), "count": len(dashboards)},
            )
            return dashboards
        except SQLAlchemyError as e:
            logger.error(
                "Error getting dashboards for user",
                extra={"user_id": str(user_id), "error": str(e)},
            )
            raise

    async def create(
        self,
        db: AsyncSession,
        *,
        template_release_id: UUID | None = None,
        **kwargs: Any,
    ) -> dashboard_model.Dashboard | None:
        """Create new dashboard with a required trusted template release.

        Every dashboard row carries the authoritative release reference from its
        first INSERT. The caller (package apply) resolves the admitted release;
        this repository never chooses or defaults one.

        Args:
            db: Async database session.
            template_release_id: Installed release row the dashboard binds to.
            **kwargs: Dashboard parameters (name, config).

        Returns:
            Created dashboard model with ID or None on error.
        """
        if template_release_id is None:
            raise AppException(
                code=ErrorCode.VALIDATION_ERROR,
                detail="Dashboard creation requires a trusted template release",
            )
        try:
            dashboard_obj = dashboard_model.Dashboard(
                template_release_id=template_release_id, **kwargs
            )
            db.add(dashboard_obj)
            await db.flush()
            await db.refresh(dashboard_obj)
            logger.info(
                "Dashboard created",
                extra={
                    "id": str(dashboard_obj.id),
                    "dashboard_name": dashboard_obj.name,
                },
            )
            return cast(dashboard_model.Dashboard | None, dashboard_obj)
        except SQLAlchemyError as e:
            logger.error("Error creating dashboard", extra={"error": str(e)})
            raise

    async def update(
        self, id: UUID, db: AsyncSession, **kwargs: Any
    ) -> dashboard_model.Dashboard | None:
        """Update dashboard data with bounded metadata reads.

        The lookup and the post-write reload refuse the eight relationships no
        caller reads -- including ``graphs`` and the dashboard's own
        ``aggregated_data`` -- so neither touches the retained aggregate volume.
        Both do load ``layout``: it is ``lazy="selectin"`` on the mapper, and the
        read-back names it explicitly because the response serialises it.

        A read-back is still required: a database trigger owns ``updated_at``,
        so the flushed instance is stale until the row is fetched again.

        The read-back re-selects the metadata with ``populate_existing`` rather
        than refreshing the instance. The public PUT path loads the dashboard
        through ``ManagedDashboardGuard.mutation`` first, so the identity map
        already holds a scalar-only instance; a plain select would return it
        without re-reading the trigger's timestamp, while ``refresh`` would
        re-apply the mapper's eager defaults. ``populate_existing`` re-reads the
        stored columns, and the metadata policy reloads ``layout``.

        ``populate_existing`` reloads the instance under that policy: previously
        loaded collections are expired and their ``raiseload`` raises on access.
        A previously loaded to-one is not expired that way and can keep a stale
        value. The returned instance is therefore safe for the scalar columns
        (``id``, ``name``, ``description``, ``config``, ``layout_id``,
        ``created_by``, ``created_at``, ``updated_at``) and for ``layout``; do
        not read any other relationship from it. ``processing_config`` is the
        only other to-one, and it can be stale on the package-create arm, where
        ``create``'s refresh loaded it earlier in the same session.

        Args:
            id: Dashboard identifier (UUID).
            db: Async database session.
            **kwargs: Fields to update.

        Returns:
            Updated dashboard model or None if not found.
        """
        if "template_release_id" in kwargs:
            raise AppException(
                code=ErrorCode.VALIDATION_ERROR,
                detail="Dashboard template release can only be changed by package apply",
            )
        try:
            result = await db.execute(
                select(dashboard_model.Dashboard)
                .where(dashboard_model.Dashboard.id == id)
                .options(*_metadata_only())
            )
            dashboard_obj = result.scalar_one_or_none()
            if not dashboard_obj:
                logger.warning(
                    "Dashboard not found for update",
                    extra={"id": str(id)},
                )
                return None
            for key, value in kwargs.items():
                if hasattr(dashboard_obj, key):
                    setattr(dashboard_obj, key, value)
            await db.flush()
            reloaded = (
                await db.execute(
                    select(dashboard_model.Dashboard)
                    .where(dashboard_model.Dashboard.id == id)
                    .options(*_metadata_only(with_layout=True))
                    .execution_options(populate_existing=True)
                )
            ).scalar_one()
            logger.info("Dashboard updated", extra={"id": str(id)})
            return cast(dashboard_model.Dashboard | None, reloaded)
        except SQLAlchemyError as e:
            logger.error(
                "Error updating dashboard",
                extra={"id": str(id), "error": str(e)},
            )
            raise

    async def update_template_release(
        self, id: UUID, template_release_id: UUID, db: AsyncSession
    ) -> bool:
        """Write the trusted release reference from the package apply lifecycle.

        Generic metadata updates refuse this column; only package apply may move
        an existing instance to the currently admitted release after its
        compatibility and acknowledgement fences pass.
        """
        try:
            result = await db.execute(
                update(dashboard_model.Dashboard)
                .where(dashboard_model.Dashboard.id == id)
                .values(template_release_id=template_release_id)
            )
            await db.flush()
            if result.rowcount != 1:
                return False
            logger.info(
                "Dashboard template release updated",
                extra={
                    "id": str(id),
                    "template_release_id": str(template_release_id),
                },
            )
            return True
        except SQLAlchemyError as e:
            logger.error(
                "Error updating dashboard template release",
                extra={"id": str(id), "error": str(e)},
            )
            raise

    async def delete(self, id: UUID, db: AsyncSession) -> bool:
        """Delete a dashboard through the deployed foreign keys, row-by-row-free.

        The dashboard's graphs, retained aggregates, access rows, filter values,
        processing config and M2M filter links are removed by the deployed
        ``ON DELETE CASCADE`` rules; the ORM's ``delete-orphan`` cascades are
        deliberately not used here because they would load the whole retained
        volume first.

        ``processing_logs`` is also deleted explicitly, and *before* the
        dashboard row. The deployed rule is now ``ON DELETE CASCADE``, so the
        foreign key enforces the same disposition for every other delete path;
        keeping this statement makes the delete explicit and ordered inside this
        transaction, independent of the FK action, and keeps the ordering fence
        meaningful. ``SET NULL`` on ``ingestion_batches`` is the intended
        disposition: the batches detach and survive with their members and
        cleanup state.

        ``synchronize_session=False`` keeps the delete purely set-based; nothing
        in this path needs in-session synchronisation and the service owns the
        commit.

        Args:
            id: Dashboard identifier (UUID).
            db: Async database session.

        Returns:
            True if deletion successful, False if dashboard not found.
        """
        try:
            await db.execute(
                delete(ProcessingLog)
                .where(ProcessingLog.dashboard_id == id)
                .execution_options(synchronize_session=False)
            )
            deleted = await db.execute(
                delete(dashboard_model.Dashboard)
                .where(dashboard_model.Dashboard.id == id)
                .execution_options(synchronize_session=False)
            )
            await db.flush()
            if deleted.rowcount != 1:
                logger.warning(
                    "Dashboard not found for deletion",
                    extra={"id": str(id)},
                )
                return False
            logger.info("Dashboard deleted", extra={"id": str(id)})
            return True
        except SQLAlchemyError as e:
            logger.error(
                "Error deleting dashboard",
                extra={"id": str(id), "error": str(e)},
            )
            raise

    async def get_all(
        self, db: AsyncSession, limit: int | None = None, skip: int = 0
    ) -> list[dashboard_model.Dashboard]:
        """Get dashboards, optionally bounded.

        The page is a **total order**: ``created_at`` ascending, then ``id``,
        matching :meth:`get_by_user`, so offset paging never repeats or skips a
        dashboard that shares a creation instant with another.

        Args:
            db: Async database session.
            limit: Optional maximum number of rows; ``None`` returns all.
            skip: Number of rows to skip (offset).

        Returns:
            List of dashboards.
        """
        try:
            query = (
                select(dashboard_model.Dashboard)
                .options(*_metadata_only())
                .order_by(
                    dashboard_model.Dashboard.created_at,
                    dashboard_model.Dashboard.id,
                )
            )
            if limit is not None:
                query = query.offset(skip).limit(limit)
            result = await db.execute(query)
            dashboards = list(result.scalars().all())
            logger.info(
                "Dashboards list retrieved",
                extra={"count": len(dashboards)},
            )
            return dashboards
        except SQLAlchemyError as e:
            logger.error(
                "Error getting dashboards list",
                extra={"error": str(e)},
            )
            raise

    async def get_by_name(
        self, name: str, db: AsyncSession
    ) -> dashboard_model.Dashboard | None:
        """Get dashboard by name.

        Args:
            name: Dashboard name.

        Returns:
            Dashboard model or None if not found.
        """
        try:
            result = await db.execute(
                select(dashboard_model.Dashboard)
                .where(dashboard_model.Dashboard.name == name)
                .options(*_metadata_only(with_layout=True))
            )
            dashboard = result.scalar_one_or_none()
            if dashboard:
                logger.info("Dashboard found by name", extra={"dashboard_name": name})
            else:
                logger.warning(
                    "Dashboard not found by name", extra={"dashboard_name": name}
                )
            return cast(dashboard_model.Dashboard | None, dashboard)
        except SQLAlchemyError as e:
            logger.error(
                "Error getting dashboard by name",
                extra={"dashboard_name": name, "error": str(e)},
            )
            raise
