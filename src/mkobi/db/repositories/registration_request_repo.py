"""Repository for registration request operations.

Provides methods for creating, reading, updating and deleting
registration requests in the database.
"""

from dataclasses import dataclass
from enum import StrEnum
from uuid import UUID
from typing import cast

from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from mkobi.core.logging_config import get_logger
from mkobi.db.models.registration_request import RegistrationRequest
from mkobi.interfaces.repository_interfaces import IRegistrationRequestRepository
from mkobi.models.enums import RegistrationStatus

logger = get_logger(__name__)


class RegistrationTransitionOutcome(StrEnum):
    """Result of a pending-only registration status transition.

    Three-valued on purpose: a zero-row ``UPDATE`` cannot tell a missing row
    from a row that is present but no longer pending, and the two must reach
    different refusals (``NOT_FOUND`` versus ``DUPLICATE_RESOURCE``). A
    boolean return would collapse them.
    """

    CLAIMED = "claimed"
    ABSENT = "absent"
    NOT_PENDING = "not_pending"


@dataclass(frozen=True, slots=True)
class RegistrationTransition:
    """Outcome of claiming a pending registration request transition.

    ``email`` is populated only when ``outcome`` is ``CLAIMED``: the claim
    statement returns it so the caller can provision the user from the same
    decision that won the race, without a second read.
    """

    outcome: RegistrationTransitionOutcome
    email: str | None = None

    @property
    def is_claimed(self) -> bool:
        """True when this attempt won the pending transition."""
        return self.outcome is RegistrationTransitionOutcome.CLAIMED


class RegistrationRequestRepository(IRegistrationRequestRepository):
    """Repository for registration request operations.

    Provides methods for creating, reading, updating and deleting
    registration requests in the database.
    """

    async def create(
        self, email: str, ip: str | None, db: AsyncSession
    ) -> RegistrationRequest | None:
        """Create new registration request, conflict-tolerantly.

        The insert is the authority for the email uniqueness decision: it uses
        PostgreSQL ``ON CONFLICT DO NOTHING`` on the ``email`` unique key, so a
        concurrent insert of the same address (which the caller's pre-check
        cannot see) is a no-op instead of an integrity error.

        Args:
            email: Requester email.
            ip: Requester IP address.
            db: Async database session.

        Returns:
            The created registration request, or ``None`` when a request with
            this email already exists. ``None`` is the duplicate signal, not an
            error.

        Raises:
            SQLAlchemyError: On any database error other than the email conflict.
        """
        try:
            statement = (
                pg_insert(RegistrationRequest)
                .values(email=email, requested_by_ip=ip)
                .on_conflict_do_nothing(index_elements=[RegistrationRequest.email])
                .returning(
                    RegistrationRequest.id,
                    RegistrationRequest.email,
                    RegistrationRequest.status,
                    RegistrationRequest.requested_by_ip,
                )
            )
            result = await db.execute(statement)
            row = result.first()
            if row is None:
                logger.info(
                    "Registration request already exists",
                    extra={"email": email},
                )
                return None
            created = RegistrationRequest(
                id=row.id,
                email=row.email,
                status=row.status,
                requested_by_ip=row.requested_by_ip,
            )
            logger.info(
                "Registration request created",
                extra={"id": str(created.id), "email": email},
            )
            return created
        except SQLAlchemyError as e:
            logger.error(
                "Error creating registration request",
                extra={"email": email, "error": str(e)},
            )
            raise

    async def get_by_email(
        self, email: str, db: AsyncSession
    ) -> RegistrationRequest | None:
        """Get registration request by email.

        Args:
            email: Email to search.
            db: Async database session.

        Returns:
            Registration request model or None if not found.
        """
        try:
            result = await db.execute(
                select(RegistrationRequest).where(RegistrationRequest.email == email)
            )
            req = result.scalar_one_or_none()
            if req:
                logger.info(
                    "Registration request found",
                    extra={"email": email, "status": req.status},
                )
            else:
                logger.info(
                    "Registration request not found",
                    extra={"email": email},
                )
            return cast(RegistrationRequest | None, req)
        except SQLAlchemyError as e:
            logger.error(
                "Error getting registration request",
                extra={"email": email, "error": str(e)},
            )
            raise

    async def get_by_id(
        self, request_id: UUID, db: AsyncSession
    ) -> RegistrationRequest | None:
        """Get registration request by ID.

        Args:
            request_id: Request identifier (UUID).
            db: Async database session.

        Returns:
            Registration request model or None if not found.
        """
        try:
            result = await db.execute(
                select(RegistrationRequest).where(RegistrationRequest.id == request_id)
            )
            req = result.scalar_one_or_none()
            if req:
                logger.info(
                    "Registration request found",
                    extra={"id": str(request_id), "status": req.status},
                )
            else:
                logger.info(
                    "Registration request not found",
                    extra={"id": str(request_id)},
                )
            return cast(RegistrationRequest | None, req)
        except SQLAlchemyError as e:
            logger.error(
                "Error getting registration request",
                extra={"id": str(request_id), "error": str(e)},
            )
            raise

    async def delete(self, request_id: UUID, db: AsyncSession) -> bool:
        """Delete registration request by ID.

        Args:
            request_id: Request identifier (UUID).
            db: Async database session.

        Returns:
            True if deletion successful, False if request not found.

        Raises:
            SQLAlchemyError: On database error.
        """
        try:
            result = await db.execute(
                select(RegistrationRequest).where(RegistrationRequest.id == request_id)
            )
            req = result.scalar_one_or_none()
            if not req:
                logger.warning(
                    "Registration request not found for deletion",
                    extra={"id": str(request_id)},
                )
                return False
            await db.delete(req)
            await db.flush()
            logger.info(
                "Registration request deleted",
                extra={"id": str(request_id)},
            )
            return True
        except SQLAlchemyError as e:
            logger.error(
                "Error deleting registration request",
                extra={"id": str(request_id), "error": str(e)},
            )
            raise

    async def get_all(
        self, db: AsyncSession, limit: int | None = None, skip: int = 0
    ) -> list[RegistrationRequest]:
        """Get registration requests, optionally bounded.

        Args:
            db: Async database session.
            limit: Optional maximum number of rows; ``None`` returns all.
            skip: Number of rows to skip (offset).

        Returns:
            List of registration requests.
        """
        try:
            query = select(RegistrationRequest)
            if limit is not None:
                query = query.offset(skip).limit(limit)
            result = await db.execute(query)
            requests = list(result.scalars().all())
            logger.info(
                "Registration requests list retrieved",
                extra={"count": len(requests)},
            )
            return requests
        except SQLAlchemyError as e:
            logger.error(
                "Error getting registration requests list",
                extra={"error": str(e)},
            )
            raise

    async def update_status(
        self,
        request_id: UUID,
        status: str,
        db: AsyncSession,
        reviewed_by: UUID | None = None,
    ) -> RegistrationTransition:
        """Claim a pending registration request transition.

        This is the single decision point for approval and rejection: one
        conditional ``UPDATE ... WHERE id = :id AND status = 'PENDING'
        RETURNING email``. Whichever caller's statement reaches the row first
        claims it; a competing decision matches no row and therefore provisions
        nothing. No ``SELECT ... FOR UPDATE`` is used.

        Args:
            request_id: Request identifier (UUID).
            status: New status to write when the row is still pending.
            db: Async database session.
            reviewed_by: ID of the user who made the decision. When supplied,
                the reviewer and the review timestamp are set on the claim.

        Returns:
            A ``RegistrationTransition``: ``CLAIMED`` with the request email
            when the row was pending, ``ABSENT`` when no such row exists, or
            ``NOT_PENDING`` when the row exists but was already decided.

        Raises:
            SQLAlchemyError: On database error.
        """
        try:
            values: dict[str, object] = {"status": status}
            if reviewed_by is not None:
                values["reviewed_by"] = reviewed_by
                values["reviewed_at"] = func.now()

            statement = (
                update(RegistrationRequest)
                .where(
                    RegistrationRequest.id == request_id,
                    RegistrationRequest.status == RegistrationStatus.PENDING,
                )
                .values(**values)
                .returning(RegistrationRequest.email)
                .execution_options(synchronize_session=False)
            )
            claimed_email = await db.scalar(statement)
            if claimed_email is not None:
                logger.info(
                    "Registration request transition claimed",
                    extra={"id": str(request_id), "status": status},
                )
                return RegistrationTransition(
                    outcome=RegistrationTransitionOutcome.CLAIMED,
                    email=claimed_email,
                )

            # The zero-row path cannot distinguish a missing row from an
            # already-decided one, so read existence exactly once.
            existing_id = await db.scalar(
                select(RegistrationRequest.id).where(
                    RegistrationRequest.id == request_id
                )
            )
            if existing_id is None:
                logger.warning(
                    "Registration request not found for transition",
                    extra={"id": str(request_id)},
                )
                return RegistrationTransition(
                    outcome=RegistrationTransitionOutcome.ABSENT
                )
            logger.warning(
                "Registration request is not pending",
                extra={"id": str(request_id), "status": status},
            )
            return RegistrationTransition(
                outcome=RegistrationTransitionOutcome.NOT_PENDING
            )
        except SQLAlchemyError as e:
            logger.error(
                "Error updating registration request status",
                extra={"id": str(request_id), "error": str(e)},
            )
            raise
