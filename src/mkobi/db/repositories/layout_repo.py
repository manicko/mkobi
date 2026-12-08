"""Repository for layouts.

Provides CRUD methods for Layout model.
All methods use async session and handle errors.
"""

import logging
from collections.abc import Sequence
from typing import Any, cast
from uuid import UUID

from sqlalchemy import delete, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import raiseload

from mkobi.db.models import layout as layout_model
from mkobi.interfaces.repository_interfaces import ILayoutRepository

logger = logging.getLogger(__name__)

#: Layout relationships no caller of this repository reads.
#:
#: ``dashboards`` is ``lazy="selectin"`` on the model, so an unadorned entity
#: read fires a batched select for the owning dashboards. Each loaded
#: ``Dashboard`` is itself ``selectin`` on ``aggregated_data`` and ``graphs``, so
#: one layout read cascades into the whole retained aggregate volume. No caller
#: reads the back-reference: ``LayoutRead`` declares scalars only, and the
#: dashboard side of the link is queried through
#: ``get_dashboard_ids_for_layout`` (a scalar identifier select). It is refused
#: by name, matching ``dashboard_repo._metadata_only``, so an accidental access
#: raises ``InvalidRequestError`` instead of silently loading.
_UNUSED_RELATIONSHIPS = ("dashboards",)


def _metadata_only() -> list[Any]:
    """Loader options for a layout metadata read.

    Refuses ``Layout.dashboards`` (see ``_UNUSED_RELATIONSHIPS``), so the read
    stays at the layout statement and is independent of the stored aggregate
    volume. The option is scoped to the select it decorates; command methods
    keep their own refresh semantics.
    """
    return [
        raiseload(getattr(layout_model.Layout, name)) for name in _UNUSED_RELATIONSHIPS
    ]


class LayoutRepository(ILayoutRepository):
    """Repository for layout operations.

    Provides methods for creating, reading, updating and deleting
    layouts in the database. All operations are performed within an
    async session with error handling.
    """

    async def get(
        self, layout_id: UUID, db: AsyncSession
    ) -> layout_model.Layout | None:
        """Get layout by ID, refusing the ``dashboards`` back-reference.

        ``LayoutRead`` declares scalars only, so the owning dashboards -- and,
        through them, the retained aggregate volume -- are refused (see
        ``_metadata_only``).

        Args:
            layout_id: Layout identifier (UUID).
            db: Async database session.

        Returns:
            Layout model or None if not found.

        Raises:
            SQLAlchemyError: On database error.
        """
        try:
            result = await db.execute(
                select(layout_model.Layout)
                .where(layout_model.Layout.id == layout_id)
                .options(*_metadata_only())
            )
            layout = result.scalar_one_or_none()
            if layout:
                logger.info("Layout retrieved: id=%s", layout_id)
            else:
                logger.warning("Layout not found: id=%s", layout_id)
            return cast(layout_model.Layout | None, layout)
        except SQLAlchemyError as e:
            logger.error("Error getting layout id=%s: %s", layout_id, e)
            raise

    async def get_by_name(
        self, name: str, db: AsyncSession
    ) -> layout_model.Layout | None:
        """Get layout by name.

        Args:
            name: Layout name.
            db: Async database session.

        Returns:
            Layout model or None if not found.

        Raises:
            SQLAlchemyError: On database error.
        """
        try:
            result = await db.execute(
                select(layout_model.Layout)
                .where(layout_model.Layout.name == name)
                .options(*_metadata_only())
            )
            layout = result.scalar_one_or_none()
            if layout:
                logger.info("Layout found by name: name=%s", name)
            else:
                logger.warning("Layout not found by name: name=%s", name)
            return cast(layout_model.Layout | None, layout)
        except SQLAlchemyError as e:
            logger.error("Error getting layout by name %s: %s", name, e)
            raise

    async def get_all(
        self, db: AsyncSession, limit: int | None = None, skip: int = 0
    ) -> list[layout_model.Layout]:
        """Get layouts, optionally bounded.

        The owning dashboards are refused (see ``_metadata_only``); callers
        serialise layout scalars only.

        Args:
            db: Async database session.
            limit: Optional maximum number of rows; ``None`` returns all.
            skip: Number of rows to skip (offset).

        Returns:
            List of layouts.

        Raises:
            SQLAlchemyError: On database error.
        """
        try:
            query = select(layout_model.Layout).options(*_metadata_only())
            if limit is not None:
                query = query.offset(skip).limit(limit)
            result = await db.execute(query)
            layouts = list(result.scalars().all())
            logger.info("Layouts list retrieved, count: %s", len(layouts))
            return layouts
        except SQLAlchemyError as e:
            logger.error("Error getting layouts list: %s", e)
            raise

    async def create(
        self, db: AsyncSession, **kwargs: Any
    ) -> layout_model.Layout | None:
        """Create new layout.

        Args:
            db: Async database session.
            **kwargs: Layout parameters (name, definition).

        Returns:
            Created layout model with ID or None on error.

        Raises:
            SQLAlchemyError: On database error.
        """
        try:
            layout_obj = layout_model.Layout(**kwargs)
            db.add(layout_obj)
            await db.flush()
            await db.refresh(layout_obj)
            logger.info(
                "Layout created: id=%s, name=%s", layout_obj.id, layout_obj.name
            )
            return cast(layout_model.Layout | None, layout_obj)
        except SQLAlchemyError as e:
            logger.error("Error creating layout: %s", e)
            raise

    async def update(
        self, id: UUID, db: AsyncSession, **kwargs: Any
    ) -> layout_model.Layout | None:
        """Update layout data.

        The lookup refuses ``Layout.dashboards`` and the ``refresh`` after the
        flush re-applies the loader options recorded on the instance, so this
        update path keeps the back-reference refused (see ``_metadata_only``).
        The refusal is an attribute-load strategy and does not extend to delete:
        the unit of work loads the collection at flush regardless of it, which is
        why ``delete`` is a Core statement and not an entity delete.

        Args:
            id: Layout identifier (UUID).
            db: Async database session.
            **kwargs: Fields to update.

        Returns:
            Updated layout model or None if not found.

        Raises:
            SQLAlchemyError: On database error.
        """
        try:
            result = await db.execute(
                select(layout_model.Layout)
                .where(layout_model.Layout.id == id)
                .options(*_metadata_only())
            )
            layout_obj = result.scalar_one_or_none()
            if not layout_obj:
                logger.warning("Layout not found for update: id=%s", id)
                return None
            for key, value in kwargs.items():
                if hasattr(layout_obj, key):
                    setattr(layout_obj, key, value)
            await db.flush()
            await db.refresh(layout_obj)
            logger.info("Layout updated: id=%s", id)
            return cast(layout_model.Layout | None, layout_obj)
        except SQLAlchemyError as e:
            logger.error("Error updating layout id=%s: %s", id, e)
            raise

    async def delete(self, id: UUID, db: AsyncSession) -> bool:
        """Delete layout through the deployed foreign key, without a cascade load.

        Referencing dashboards keep their row and lose ``layout_id`` through the
        deployed ``dashboards.layout_id -> layouts.id ON DELETE SET NULL`` rule,
        so one set-based statement reproduces the current outcome.

        An ORM entity delete cannot be used here, and ``_metadata_only()``
        cannot make it bounded: ``raiseload`` is an attribute-load strategy, and
        the unit of work ignores it when it clears the child foreign key at
        flush. The entity delete therefore loads ``Layout.dashboards`` through
        its own flush-time path and, with it, every referencing ``Dashboard``
        and its retained aggregate volume.

        ``synchronize_session=False`` keeps the delete purely set-based. The
        default ``auto`` strategy can fall back to ``fetch``, which would add a
        ``SELECT`` and reintroduce the load this method exists to avoid.

        Args:
            id: Layout identifier (UUID).
            db: Async database session.

        Returns:
            True if deletion successful, False if layout not found.

        Raises:
            SQLAlchemyError: On database error.
        """
        try:
            result = await db.execute(
                delete(layout_model.Layout)
                .where(layout_model.Layout.id == id)
                .execution_options(synchronize_session=False)
            )
            await db.flush()
            if not result.rowcount:
                logger.warning("Layout not found for deletion: id=%s", id)
                return False
            logger.info("Layout deleted: id=%s", id)
            return True
        except SQLAlchemyError as e:
            logger.error("Error deleting layout id=%s: %s", id, e)
            raise

    async def get_dashboard_id_for_layout(
        self, layout_id: UUID, db: AsyncSession
    ) -> UUID | None:
        """Get first dashboard ID associated with layout.

        Args:
            layout_id: Layout identifier (UUID).
            db: Async database session.

        Returns:
            Dashboard ID if layout has associated dashboard, None otherwise.

        Raises:
            SQLAlchemyError: On database error.
        """
        try:
            from mkobi.db.models.dashboard import Dashboard

            result = await db.execute(
                select(Dashboard.id).where(Dashboard.layout_id == layout_id).limit(1)
            )
            dashboard_id_raw = result.scalar_one_or_none()
            if dashboard_id_raw:
                logger.info(
                    "Dashboard found for layout: layout_id=%s, dashboard_id=%s",
                    layout_id,
                    dashboard_id_raw,
                )
                return cast(UUID | None, dashboard_id_raw)
            logger.debug("No dashboard found for layout: id=%s", layout_id)
            return None
        except SQLAlchemyError as e:
            logger.error("Error getting dashboard for layout id=%s: %s", layout_id, e)
            raise

    async def get_dashboard_ids_for_layout(
        self, layout_id: UUID, db: AsyncSession
    ) -> list[UUID]:
        """Enumerate all references; the singular legacy helper is insufficient for writes."""
        from mkobi.db.models.dashboard import Dashboard

        result = await db.execute(
            select(Dashboard.id).where(Dashboard.layout_id == layout_id)
        )
        return list(result.scalars().all())

    async def get_dashboard_ids_by_layout_ids(
        self, layout_ids: Sequence[UUID], db: AsyncSession
    ) -> dict[UUID, list[UUID]]:
        """Map a candidate layout set to every referencing dashboard in one query.

        A layout with no referencing dashboard is absent from the mapping. The
        caller reads the whole referencing set once and intersects it with the
        principal's accessible dashboards, so a layout bound to many dashboards
        never costs a query per dashboard.

        Args:
            layout_ids: Candidate layouts to resolve.
            db: Async database session.

        Returns:
            ``{layout_id: [dashboard_id, ...]}`` for every layout with at least
            one referencing dashboard.

        Raises:
            SQLAlchemyError: On database error.
        """
        if not layout_ids:
            return {}
        from mkobi.db.models.dashboard import Dashboard

        try:
            result = await db.execute(
                select(Dashboard.layout_id, Dashboard.id).where(
                    Dashboard.layout_id.in_(list(layout_ids))
                )
            )
        except SQLAlchemyError as e:
            logger.error("Error getting layout references: %s", e)
            raise
        references: dict[UUID, list[UUID]] = {}
        for layout_id, dashboard_id in result.all():
            references.setdefault(cast(UUID, layout_id), []).append(
                cast(UUID, dashboard_id)
            )
        return references

    async def get_layouts_by_dashboard_ids(
        self,
        dashboard_ids: list[UUID],
        db: AsyncSession,
        limit: int | None = None,
        skip: int = 0,
    ) -> list[layout_model.Layout]:
        """Get layouts by dashboard IDs, optionally bounded.

        The join selects the layout rows only; the ``Layout.dashboards``
        back-reference is refused (see ``_metadata_only``), so the read does not
        load the dashboards or their retained aggregates.

        Args:
            dashboard_ids: List of dashboard IDs.
            db: Async database session.
            limit: Optional maximum number of rows; ``None`` returns all.
            skip: Number of rows to skip (offset).

        Returns:
            List of layout models.

        Raises:
            SQLAlchemyError: On database error.
        """
        try:
            from mkobi.db.models.dashboard import Dashboard

            query = (
                select(layout_model.Layout)
                .join(Dashboard, layout_model.Layout.id == Dashboard.layout_id)
                .where(Dashboard.id.in_(dashboard_ids))
                .options(*_metadata_only())
            )
            if limit is not None:
                query = query.offset(skip).limit(limit)
            result = await db.execute(query)
            layouts = list(result.scalars().all())
            logger.info("Layouts retrieved for dashboards: count=%s", len(layouts))
            return layouts
        except SQLAlchemyError as e:
            logger.error("Error getting layouts by dashboard ids: %s", e)
            raise
