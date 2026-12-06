"""Repository for processing configuration operations.

Provides CRUD methods for ProcessingConfig model.
All methods use contextual session management and handle errors.
"""

import logging
from typing import Any, cast
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import raiseload

from mkobi.db.models import processing_configs as processing_config_model
from mkobi.interfaces.repository_interfaces import IProcessingConfigRepository

logger = logging.getLogger(__name__)

#: ProcessingConfig relationships no caller of this repository reads.
#:
#: ``dashboard`` is ``lazy="selectin"`` on the model, so an unadorned entity
#: read materialises the owning ``Dashboard``, which is itself ``selectin`` on
#: ``aggregated_data`` and ``graphs`` -- one settings read cascades into the
#: retained aggregate volume. No caller reads it: ``ProcessingConfigRead``
#: declares scalars only and the dashboard identifier is the primary key of
#: this table. It is refused by name, matching
#: ``dashboard_repo._metadata_only``.
_UNUSED_RELATIONSHIPS = ("dashboard",)


def _metadata_only() -> list[Any]:
    """Loader options for a processing-settings metadata read.

    Refuses ``ProcessingConfig.dashboard`` (see ``_UNUSED_RELATIONSHIPS``), so
    the read stays at the settings statement and is independent of the stored
    aggregate volume. The option is scoped to the select it decorates.
    """
    return [
        raiseload(getattr(processing_config_model.ProcessingConfig, name))
        for name in _UNUSED_RELATIONSHIPS
    ]


class ProcessingConfigRepository(IProcessingConfigRepository):
    """Repository for processing configuration operations.

    Provides methods for creating, reading, updating and deleting
    processing configurations in the database. All operations are performed within a
    separate database session with automatic transaction management.
    Implements IProcessingConfigRepository interface.
    """
    async def get(
        self, id: UUID, db: AsyncSession
    ) -> processing_config_model.ProcessingConfig | None:
        """Get processing config by dashboard ID, refusing the dashboard entity.

        ``ProcessingConfigRead`` declares scalars only, so the owning dashboard
        -- and, through it, the retained aggregate volume -- is refused (see
        ``_metadata_only``).

        Args:
            id: Dashboard identifier (UUID).
            db: Async database session.

        Returns:
            Processing config model or None if not found.
        """
        try:
            result = await db.execute(
                select(processing_config_model.ProcessingConfig)
                .where(
                    processing_config_model.ProcessingConfig.dashboard_id
                    == id
                )
                .options(*_metadata_only())
            )
            config = result.scalar_one_or_none()
            if config:
                logger.info(
                    "Processing config retrieved: dashboard_id=%s", id
                )
            else:
                logger.warning(
                    "Processing config not found: dashboard_id=%s", id
                )
            return cast(processing_config_model.ProcessingConfig | None, config)
        except SQLAlchemyError as e:
            logger.error(
                "Error getting config dashboard_id=%s: %s", id, e
            )
            raise
    async def create(
        self, db: AsyncSession, **kwargs: Any
    ) -> processing_config_model.ProcessingConfig | None:
        """Create new processing config.

        Args:
            db: Async database session.
            **kwargs: Config parameters (dashboard_id, settings).

        Returns:
            Created config model with ID or None on error.
        """
        try:
            config_obj = processing_config_model.ProcessingConfig(**kwargs)
            db.add(config_obj)
            await db.flush()
            await db.refresh(config_obj)
            logger.info(
                "Processing config created: dashboard_id=%s", config_obj.dashboard_id
            )
            return cast(processing_config_model.ProcessingConfig | None, config_obj)
        except SQLAlchemyError as e:
            logger.error("Error creating processing config: %s", e)
            raise
    async def update(
        self, id: UUID, db: AsyncSession, **kwargs: Any
    ) -> processing_config_model.ProcessingConfig | None:
        """Update processing config.

        Args:
            id: Dashboard identifier (UUID).
            db: Async database session.
            **kwargs: Fields to update.

        Returns:
            Updated config model or None if not found.
        """
        try:
            result = await db.execute(
                select(processing_config_model.ProcessingConfig)
                .where(
                    processing_config_model.ProcessingConfig.dashboard_id
                    == id
                )
                .options(*_metadata_only())
            )
            config_obj = result.scalar_one_or_none()
            if not config_obj:
                logger.warning(
                    "Config not found for update: dashboard_id=%s", id
                )
                return None
            for key, value in kwargs.items():
                if hasattr(config_obj, key):
                    setattr(config_obj, key, value)
            await db.flush()
            await db.refresh(config_obj)
            logger.info("Processing config updated: dashboard_id=%s", id)
            return cast(processing_config_model.ProcessingConfig | None, config_obj)
        except SQLAlchemyError as e:
            logger.error(
                "Error updating config dashboard_id=%s: %s", id, e
            )
            raise
    async def delete(self, id: UUID, db: AsyncSession) -> bool:
        """Delete processing config.

        Args:
            id: Dashboard identifier (UUID).
            db: Async database session.

        Returns:
            True if deletion successful, False if config not found.
        """
        try:
            result = await db.execute(
                select(processing_config_model.ProcessingConfig)
                .where(
                    processing_config_model.ProcessingConfig.dashboard_id
                    == id
                )
                .options(*_metadata_only())
            )
            config_obj = result.scalar_one_or_none()
            if not config_obj:
                logger.warning(
                    "Config not found for deletion: dashboard_id=%s", id
                )
                return False
            await db.delete(config_obj)
            await db.flush()
            logger.info("Processing config deleted: dashboard_id=%s", id)
            return True
        except SQLAlchemyError as e:
            logger.error(
                "Error deleting config dashboard_id=%s: %s", id, e
            )
            raise
    async def get_all(
        self, db: AsyncSession, limit: int | None = None, skip: int = 0
    ) -> list[processing_config_model.ProcessingConfig]:
        """Get processing configs, optionally bounded.

        Args:
            db: Async database session.
            limit: Optional maximum number of rows; ``None`` returns all.
            skip: Number of rows to skip (offset).

        Returns:
            List of processing configs.
        """
        try:
            query = select(processing_config_model.ProcessingConfig).options(
                *_metadata_only()
            )
            if limit is not None:
                query = query.offset(skip).limit(limit)
            result = await db.execute(query)
            configs = list(result.scalars().all())
            logger.info("Processing configs list retrieved, count: %s", len(configs))
            return configs
        except SQLAlchemyError as e:
            logger.error("Error getting processing configs list: %s", e)
            raise
