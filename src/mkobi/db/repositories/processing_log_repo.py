"""Repository for processing log operations.

Provides methods for working with data processing logs.
Implements IProcessingLogRepository interface.
"""

import logging
from datetime import UTC, datetime, time
from typing import Any, cast
from uuid import UUID

from sqlalchemy import delete, select, update
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import raiseload

from mkobi.db.models import processing_logs as processing_log_model
from mkobi.db.models.dashboard import Dashboard
from mkobi.db.models.processing_logs import ProcessingLog
from mkobi.interfaces.repository_interfaces import IProcessingLogRepository
from mkobi.models.enums import ErrorCode, ProcessingStatus
from mkobi.models.processing_logs import ProcessingLogFilter, ProcessingLogRead
from mkobi.utils.exceptions import AppException

logger = logging.getLogger(__name__)

#: ProcessingLog relationships no read in this file traverses as an entity.
#:
#: ``dashboard`` is ``lazy="selectin"`` on the model, so an unadorned log read
#: materialises the owning ``Dashboard``, which is itself ``selectin`` on its
#: whole tree -- including the retained aggregate volume. ``ProcessingLogRead``
#: needs a single value from that entity, ``dashboard_name``, so the log reads
#: project it as a joined scalar and refuse the relationship. It is refused by
#: name, matching ``dashboard_repo._metadata_only``.
_UNUSED_RELATIONSHIPS = ("dashboard",)


def _metadata_only() -> list[Any]:
    """Loader options for a processing-log read.

    Refuses ``ProcessingLog.dashboard`` (see ``_UNUSED_RELATIONSHIPS``) so the
    read never instantiates the dashboard entity; ``dashboard_name`` comes from
    the joined scalar in ``_log_projection``.
    """
    return [raiseload(getattr(ProcessingLog, name)) for name in _UNUSED_RELATIONSHIPS]


def _log_projection():
    """Log entity plus the joined dashboard name, with the dashboard refused.

    ``ProcessingLogRead.dashboard_name`` is served from ``dashboards.name``
    through an outer join; the join projects the name column only, so no
    dashboard entity (and no aggregate row behind it) is materialised.
    """
    return (
        select(ProcessingLog, Dashboard.name)
        .outerjoin(Dashboard, ProcessingLog.dashboard_id == Dashboard.id)
        .options(*_metadata_only())
    )


def _to_read(log: ProcessingLog, dashboard_name: str | None) -> ProcessingLogRead:
    """Build the read DTO with the joined dashboard name."""
    log_read: ProcessingLogRead = ProcessingLogRead.model_validate(log)
    log_read.dashboard_name = dashboard_name
    return log_read


class ProcessingLogRepository(IProcessingLogRepository):
    """Repository for processing log operations.

    Provides methods for creating, reading and updating
    processing logs in the database.
    Implements IProcessingLogRepository interface.
    """

    async def create_log(
        self,
        dashboard_id: UUID | None,
        status: ProcessingStatus,
        message: str | None,
        db: AsyncSession,
    ) -> ProcessingLog:
        """Create new processing log.

        Args:
            dashboard_id: Dashboard identifier (optional).
            status: Processing status.
            message: Error or success message (optional).
            db: Async database session.

        Returns:
            Created processing log model.
        """
        try:
            log_data = {
                "dashboard_id": dashboard_id,
                "status": status,
                "message": message,
                "started_at": datetime.now(UTC),
            }
            log_obj = processing_log_model.ProcessingLog(**log_data)
            db.add(log_obj)
            await db.flush()
            await db.refresh(log_obj)
            logger.info(
                "Processing log created: id=%s, dashboard_id=%s, status=%s",
                log_obj.id,
                dashboard_id,
                status,
            )
            return log_obj
        except SQLAlchemyError as e:
            logger.error("Error creating log: %s", e)
            raise

    async def update_status(
        self,
        log_id: UUID,
        status: ProcessingStatus,
        message: str | None,
        db: AsyncSession,
        finished_at: datetime | None = None,
        error_code: str | None = None,
    ) -> None:
        """Update processing log status.

        Args:
            log_id: Log identifier.
            status: New status.
            message: Message (optional).
            db: Async database session.
            finished_at: Explicit finished_at timestamp (optional).
            error_code: Error code for RFC 7807 error reporting (optional).
        """
        try:
            result = await db.execute(
                select(processing_log_model.ProcessingLog).where(
                    processing_log_model.ProcessingLog.id == log_id
                )
            )
            log_obj = result.scalar_one_or_none()
            if not log_obj:
                logger.warning("Log not found for update: id=%s", log_id)
                return

            log_obj.status = status
            if message is not None:
                log_obj.message = message
            if error_code is not None:
                log_obj.error_code = error_code

            # Set finished_at on completed or failed status, or use explicit value
            if finished_at is not None:
                log_obj.finished_at = finished_at
            elif status in (ProcessingStatus.COMPLETED, ProcessingStatus.FAILED):
                log_obj.finished_at = datetime.now(UTC)

            await db.flush()
            logger.info("Log status updated: id=%s, status=%s", log_id, status)
        except SQLAlchemyError as e:
            logger.error("Error updating log status id=%s: %s", log_id, e)
            raise

    async def lock_row_status(
        self,
        log_id: UUID,
        db: AsyncSession,
    ) -> ProcessingStatus | None:
        """Take this row's exclusive lock without waiting and return its status.

        ``NOWAIT`` keeps the caller's post-commit window finite: a row another
        transaction holds raises immediately instead of waiting, which a plain
        ``FOR UPDATE`` would do. The transaction-wide ``lock_timeout`` setting is
        deliberately not used here -- its zero means unbounded -- so the bound is
        a property of this statement rather than of deployment configuration.

        Args:
            log_id: Log identifier.
            db: Async database session. The lock lives in this session's
                transaction, so the caller must hold it open for as long as the
                locked row must stay claimed.

        Returns:
            The status the locked row carries, or None when the row does not
            exist.

        Raises:
            DBAPIError: If another transaction holds this row's lock (SQLSTATE
                ``55P03``) or the statement fails.
        """
        result = await db.execute(
            select(processing_log_model.ProcessingLog.status)
            .where(processing_log_model.ProcessingLog.id == log_id)
            .with_for_update(nowait=True)
        )
        return cast(ProcessingStatus | None, result.scalar_one_or_none())

    async def update_status_if_current(
        self,
        log_id: UUID,
        *,
        current: ProcessingStatus,
        status: ProcessingStatus,
        message: str | None,
        db: AsyncSession,
        error_code: str | None = None,
        finished_at: datetime | None = None,
    ) -> bool:
        """Transition a row only while it still carries ``current``.

        This is a compare-and-set, not a state-machine step: it deliberately does
        not consult ``ProcessingStatus.valid_transitions()``. The accepted
        transition is read from
        :meth:`ProcessingStatus.compare_and_set_transitions`, the one declaration
        of the deliberate bypass its caller relies on (a still-``QUEUED`` row it
        has itself just committed is settled to ``FAILED``). An edge outside that
        declaration is refused rather than reaching the table.

        Args:
            log_id: Log identifier.
            current: The status the row must still carry for the update to apply.
            status: The status to write.
            message: Message (optional).
            db: Async database session.
            error_code: Error code for RFC 7807 error reporting (optional).
            finished_at: Explicit finished_at timestamp (optional).

        Returns:
            bool: True when exactly one row was transitioned; False when the row
                is gone or already carries another status.

        Raises:
            AppException: ``INVALID_TRANSITION`` when ``(current, status)`` is not
                a declared compare-and-set edge.
            SQLAlchemyError: If the statement fails.
        """
        if (current, status) not in ProcessingStatus.compare_and_set_transitions():
            raise AppException(
                code=ErrorCode.INVALID_TRANSITION,
                detail=(
                    "Undeclared compare-and-set transition: "
                    f"{current.value} -> {status.value}"
                ),
            )
        values: dict[str, Any] = {"status": status}
        if message is not None:
            values["message"] = message
        if error_code is not None:
            values["error_code"] = error_code
        if finished_at is not None:
            values["finished_at"] = finished_at
        elif status in (ProcessingStatus.COMPLETED, ProcessingStatus.FAILED):
            values["finished_at"] = datetime.now(UTC)
        try:
            result = await db.execute(
                update(processing_log_model.ProcessingLog)
                .where(
                    processing_log_model.ProcessingLog.id == log_id,
                    processing_log_model.ProcessingLog.status == current,
                )
                .values(**values)
            )
            await db.flush()
            rowcount = result.rowcount if result.rowcount is not None else 0
            logger.info(
                "Conditional status transition: id=%s, %s -> %s, rows=%s",
                log_id,
                current,
                status,
                rowcount,
            )
            return rowcount == 1
        except SQLAlchemyError as e:
            logger.error("Error in conditional status transition id=%s: %s", log_id, e)
            raise

    async def get_by_dashboard(
        self,
        dashboard_id: UUID | None,
        db: AsyncSession,
    ) -> list[ProcessingLogRead]:
        """Get all processing logs for dashboard.

        The dashboard name is served from a joined scalar; the dashboard entity
        is refused (see ``_log_projection``).

        The list is a **total order**: ``started_at`` descending, then ``id``
        descending. ``started_at`` is the user-visible key and the primary key
        breaks a tie, so offset paging over logs written in the same instant can
        neither repeat nor skip a row.

        Args:
            dashboard_id: Dashboard identifier (can be None).
            db: Async database session.

        Returns:
            List of processing logs for dashboard as Pydantic models.
        """
        try:
            query = _log_projection()
            if dashboard_id is not None:
                query = query.where(
                    processing_log_model.ProcessingLog.dashboard_id == dashboard_id
                )
            else:
                query = query.where(
                    processing_log_model.ProcessingLog.dashboard_id.is_(None)
                )
            query = query.order_by(
                processing_log_model.ProcessingLog.started_at.desc(),
                processing_log_model.ProcessingLog.id.desc(),
            )
            result = await db.execute(query)
            rows = result.all()
            logger.info(
                "Logs retrieved for dashboard_id=%s, count: %s",
                dashboard_id,
                len(rows),
            )
            return [_to_read(log, dashboard_name) for log, dashboard_name in rows]
        except SQLAlchemyError as e:
            logger.error("Error getting logs dashboard_id=%s: %s", dashboard_id, e)
            raise

    async def get_filtered(
        self,
        filters: ProcessingLogFilter,
        db: AsyncSession,
    ) -> list[ProcessingLogRead]:
        """Get processing logs with filtering.

        The dashboard name is served from a joined scalar; the dashboard entity
        is refused (see ``_log_projection``).

        The page is a **total order**: ``started_at`` descending, then ``id``
        descending, so ``skip``/``limit`` paging over logs written in the same
        instant can neither repeat nor skip a row. ``get_latest_by_dashboard``
        uses the same order, so "latest" means the row written last among the
        newest timestamp ties.

        Args:
            filters: Filter parameters.
            db: Async database session.

        Returns:
            List of processing logs as Pydantic models.
        """
        try:
            query = _log_projection()

            if filters.dashboard_id is not None:
                query = query.where(
                    processing_log_model.ProcessingLog.dashboard_id
                    == filters.dashboard_id
                )

            if filters.status is not None:
                query = query.where(
                    processing_log_model.ProcessingLog.status == filters.status
                )

            if filters.date_from is not None:
                query = query.where(
                    processing_log_model.ProcessingLog.started_at >= filters.date_from
                )

            if filters.date_to is not None:
                # Convert datetime to end of day for inclusive filtering
                end_of_day = datetime.combine(
                    filters.date_to.date(), time(23, 59, 59, 999999)
                )
                query = query.where(
                    processing_log_model.ProcessingLog.started_at <= end_of_day
                )

            query = query.order_by(
                processing_log_model.ProcessingLog.started_at.desc(),
                processing_log_model.ProcessingLog.id.desc(),
            )

            if filters.skip > 0:
                query = query.offset(filters.skip)

            if filters.limit > 0:
                query = query.limit(filters.limit)

            result = await db.execute(query)
            rows = result.all()
            logger.info(
                "Filtered logs retrieved, count: %s",
                len(rows),
            )
            return [_to_read(log, dashboard_name) for log, dashboard_name in rows]
        except SQLAlchemyError as e:
            logger.error("Error getting filtered logs: %s", e)
            raise

    async def get_latest_by_dashboard(
        self,
        dashboard_id: UUID,
        db: AsyncSession,
    ) -> ProcessingLogRead | None:
        """Get latest processing log for dashboard.

        The dashboard name is served from a joined scalar; the dashboard entity
        is refused (see ``_log_projection``).

        "Latest" is a total order -- ``started_at`` descending, then ``id``
        descending -- so the answer is deterministic when several logs share a
        timestamp: the row written last among them wins.

        Args:
            dashboard_id: Dashboard identifier.
            db: Async database session.

        Returns:
            Latest processing log or None if not found.
        """
        try:
            result = await db.execute(
                _log_projection()
                .where(processing_log_model.ProcessingLog.dashboard_id == dashboard_id)
                .order_by(
                    processing_log_model.ProcessingLog.started_at.desc(),
                    processing_log_model.ProcessingLog.id.desc(),
                )
                .limit(1)
            )
            row = result.one_or_none()
            if row is not None:
                log, dashboard_name = row
                logger.info(
                    "Latest log retrieved for dashboard_id=%s: id=%s",
                    dashboard_id,
                    log.id,
                )
                return _to_read(log, dashboard_name)
            else:
                logger.info("No logs found for dashboard_id=%s", dashboard_id)
                return None
        except SQLAlchemyError as e:
            logger.error(
                "Error getting latest log dashboard_id=%s: %s",
                dashboard_id,
                e,
            )
            raise

    async def get_by_id(
        self,
        log_id: UUID,
        db: AsyncSession,
    ) -> ProcessingLogRead | None:
        """Get log by ID.

        The dashboard name is served from a joined scalar; the dashboard entity
        is refused (see ``_log_projection``).

        Args:
            log_id: Log identifier.
            db: Async database session.

        Returns:
            Log model or None if not found.
        """
        try:
            result = await db.execute(
                _log_projection().where(processing_log_model.ProcessingLog.id == log_id)
            )
            row = result.one_or_none()
            if row is not None:
                log, dashboard_name = row
                logger.info("Log retrieved: id=%s", log_id)
                return _to_read(log, dashboard_name)
            else:
                logger.info("Log not found: id=%s", log_id)
                return None
        except SQLAlchemyError as e:
            logger.error("Error getting log id=%s: %s", log_id, e)
            raise

    async def delete(
        self,
        dashboard_id: UUID,
        db: AsyncSession,
    ) -> bool:
        """Delete processing logs by dashboard ID.

        Args:
            dashboard_id: Dashboard identifier.
            db: Async database session.

        Returns:
            True if logs were deleted, False if none found.
        """
        try:
            stmt = delete(processing_log_model.ProcessingLog).where(
                processing_log_model.ProcessingLog.dashboard_id == dashboard_id
            )
            result = await db.execute(stmt)
            rowcount: int = cast(int, result.rowcount)
            deleted = rowcount > 0
            await db.flush()
            if deleted:
                logger.info("Logs deleted for dashboard_id=%s", dashboard_id)
            else:
                logger.warning(
                    "No logs found to delete for dashboard_id=%s", dashboard_id
                )
            return deleted
        except SQLAlchemyError as e:
            logger.error("Error deleting logs dashboard_id=%s: %s", dashboard_id, e)
            raise
