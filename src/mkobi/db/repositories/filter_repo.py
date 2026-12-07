"""Repository for filter operations.

Provides CRUD methods for Filter model.
All methods use contextual session management and handle errors.
"""

import logging
from uuid import UUID
from typing import Any, cast

from sqlalchemy import delete, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import raiseload

from mkobi.db.models import filters as filter_model
from mkobi.interfaces.repository_interfaces import IFilterRepository

logger = logging.getLogger(__name__)

#: Filter relationships no caller of this repository reads.
#:
#: ``dashboards`` is a ``lazy="selectin"`` many-to-many, so an unadorned entity
#: read fires a batched select for every dashboard the filter is bound to, and
#: each loaded ``Dashboard`` is itself ``selectin`` on ``aggregated_data`` and
#: ``graphs`` -- one filter read cascades into the retained aggregate volume. No
#: caller reads it: ``FilterRead`` declares scalars only, and the dashboard side
#: of the binding is queried through ``DashboardFilterRepository`` (scalar id
#: selects). It is refused by name, matching ``dashboard_repo._metadata_only``.
_UNUSED_RELATIONSHIPS = ("dashboards",)


def _metadata_only() -> list[Any]:
    """Loader options for a filter metadata read.

    Refuses ``Filter.dashboards`` (see ``_UNUSED_RELATIONSHIPS``), so the read
    stays at the filter statement and is independent of the stored aggregate
    volume. The option is scoped to the select it decorates.
    """
    return [
        raiseload(getattr(filter_model.Filter, name))
        for name in _UNUSED_RELATIONSHIPS
    ]


class FilterRepository(IFilterRepository):
    """Repository for filter operations.

    Provides methods for creating, reading, updating and deleting
    filters in the database. All operations are performed within a
    separate database session with automatic transaction management.
    Implements IFilterRepository interface.
    """
    async def get(self, id: UUID, db: AsyncSession) -> filter_model.Filter | None:
        """Get filter by ID, refusing the ``dashboards`` back-reference.

        ``FilterRead`` declares scalars only, so the bound dashboards -- and,
        through them, the retained aggregate volume -- are refused (see
        ``_metadata_only``).

        Args:
            id: Filter identifier (UUID).
            db: Async database session.

        Returns:
            Filter model or None if not found.
        """
        try:
            result = await db.execute(
                select(filter_model.Filter).where(
                    filter_model.Filter.id == id
                ).options(*_metadata_only())
            )
            filter_obj = result.scalar_one_or_none()
            if filter_obj:
                logger.info("Filter retrieved: id=%s", id)
            else:
                logger.warning("Filter not found: id=%s", id)
            return cast(filter_model.Filter | None, filter_obj)
        except SQLAlchemyError as e:
            logger.error("Error getting filter id=%s: %s", id, e)
            raise
    async def get_by_name(
        self, name: str, db: AsyncSession
    ) -> filter_model.Filter | None:
        """Get filter by name.

        Args:
            name: Filter name.
            db: Async database session.

        Returns:
            Filter model or None if not found.
        """
        try:
            result = await db.execute(
                select(filter_model.Filter).where(
                    filter_model.Filter.name == name
                ).options(*_metadata_only())
            )
            filter_obj = result.scalar_one_or_none()
            if filter_obj:
                logger.info("Filter retrieved by name: %s", name)
            else:
                logger.warning("Filter not found by name: %s", name)
            return cast(filter_model.Filter | None, filter_obj)
        except SQLAlchemyError as e:
            logger.error("Error getting filter name=%s: %s", name, e)
            raise
    async def create(self, db: AsyncSession, **kwargs: Any) -> filter_model.Filter | None:
        """Create new filter.

        Args:
            db: Async database session.
            **kwargs: Filter parameters (name, type, config).

        Returns:
            Created filter model with ID or None on error.
        """
        try:
            filter_obj = filter_model.Filter(**kwargs)
            db.add(filter_obj)
            await db.flush()
            await db.refresh(filter_obj)
            logger.info(
                "Filter created: id=%s, name=%s", filter_obj.id, filter_obj.name
            )
            return cast(filter_model.Filter | None, filter_obj)
        except SQLAlchemyError as e:
            logger.error("Error creating filter: %s", e)
            raise
    async def update(
        self, id: UUID, db: AsyncSession, **kwargs: Any
    ) -> filter_model.Filter | None:
        """Update filter data.

        The lookup refuses ``Filter.dashboards`` and the ``refresh`` after the
        flush re-applies the loader options recorded on the instance, so this
        update path keeps the back-reference refused (see ``_metadata_only``).
        The refusal is an attribute-load strategy and does not extend to delete:
        the unit of work loads the collection at flush regardless of it, which is
        why ``delete`` is a Core statement and not an entity delete.

        Args:
            id: Filter identifier (UUID).
            db: Async database session.
            **kwargs: Fields to update.

        Returns:
            Updated filter model or None if not found.
        """
        try:
            result = await db.execute(
                select(filter_model.Filter).where(
                    filter_model.Filter.id == id
                ).options(*_metadata_only())
            )
            filter_obj = result.scalar_one_or_none()
            if not filter_obj:
                logger.warning("Filter not found for update: id=%s", id)
                return None
            for key, value in kwargs.items():
                if hasattr(filter_obj, key):
                    setattr(filter_obj, key, value)
            await db.flush()
            await db.refresh(filter_obj)
            logger.info("Filter updated: id=%s", id)
            return cast(filter_model.Filter | None, filter_obj)
        except SQLAlchemyError as e:
            logger.error("Error updating filter id=%s: %s", id, e)
            raise
    async def delete(self, id: UUID, db: AsyncSession) -> bool:
        """Delete filter through the deployed foreign key, without a cascade load.

        The bound ``dashboard_filters`` rows are removed by the deployed
        ``dashboard_filters.filter_id -> filters.id ON DELETE CASCADE`` rule, so
        one set-based statement is the whole write.

        An ORM entity delete cannot be used here, and ``_metadata_only()``
        cannot make it bounded: ``raiseload`` is an attribute-load strategy, and
        the unit of work ignores it when it clears the secondary table at flush.
        The entity delete therefore loads ``Filter.dashboards`` through its own
        flush-time path and, with it, every bound ``Dashboard`` and its retained
        aggregate volume.

        ``synchronize_session=False`` keeps the delete purely set-based. The
        default ``auto`` strategy can fall back to ``fetch``, which would add a
        ``SELECT`` and reintroduce the load this method exists to avoid.

        Args:
            id: Filter identifier (UUID).
            db: Async database session.

        Returns:
            True if deletion successful, False if filter not found.
        """
        try:
            result = await db.execute(
                delete(filter_model.Filter)
                .where(filter_model.Filter.id == id)
                .execution_options(synchronize_session=False)
            )
            await db.flush()
            if not result.rowcount:
                logger.warning("Filter not found for deletion: id=%s", id)
                return False
            logger.info("Filter deleted: id=%s", id)
            return True
        except SQLAlchemyError as e:
            logger.error("Error deleting filter id=%s: %s", id, e)
            raise
    async def get_all(
        self, db: AsyncSession, limit: int | None = None, skip: int = 0
    ) -> list[filter_model.Filter]:
        """Get filters, optionally bounded.

        The bound dashboards are refused (see ``_metadata_only``); callers
        serialise filter scalars only.

        Args:
            db: Async database session.
            limit: Optional maximum number of rows; ``None`` returns all.
            skip: Number of rows to skip (offset).

        Returns:
            List of filters.
        """
        try:
            query = select(filter_model.Filter).options(*_metadata_only())
            if limit is not None:
                query = query.offset(skip).limit(limit)
            result = await db.execute(query)
            filters = list(result.scalars().all())
            logger.info("Filters list retrieved, count: %s", len(filters))
            return filters
        except SQLAlchemyError as e:
            logger.error("Error getting filters list: %s", e)
            raise
