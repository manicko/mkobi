"""Abstract interfaces for repositories.

Defines contracts for all repositories in the system.
Used for dependency injection and breaking cyclic imports.
"""

import abc
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime
from enum import StrEnum
from typing import TYPE_CHECKING, Any, Protocol
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from mkobi.models.enums import DashboardPermission, ProcessingStatus
from mkobi.models.processing_logs import ProcessingLogFilter, ProcessingLogRead

# Model rows named by the forward-reference parameters below. A linter cannot
# follow a string subscript, so the four sibling-only models are noqa'd.
if TYPE_CHECKING:
    from mkobi.config import ManagedBatchSettings
    from mkobi.db.models.access import DashboardAccess
    from mkobi.db.models.aggregated_data import AggregatedData
    from mkobi.db.models.dashboard import Dashboard
    from mkobi.db.models.filters import Filter  # noqa: F401
    from mkobi.db.models.graphs import Graph  # noqa: F401
    from mkobi.db.models.ingestion_batch import IngestionBatch, IngestionBatchMember
    from mkobi.db.models.layout import Layout  # noqa: F401
    from mkobi.db.models.processing_configs import ProcessingConfig  # noqa: F401
    from mkobi.db.models.registration_request import RegistrationRequest
    from mkobi.db.models.user import User
    from mkobi.db.repositories.dashboard_query_repo import (
        AnnualShare,
        AnnualTotal,
        FamilyRatio,
        ObservedBounds,
        OptionVocabularyRequest,
        RowScope,
        SegmentShare,
        SegmentYear,
        WeeklyTotal,
    )
    from mkobi.models.ingestion_batch import (
        BatchAdmission,
        BatchFailure,
        BatchPreparation,
        BatchPublicationResult,
        CleanupClaim,
        ExecutionClaim,
        RecoveryObservation,
    )
    from mkobi.models.user import UserRead


class IIngestionBatchRepository(Protocol):
    """Typed commit-free managed-ingestion persistence boundary."""

    async def get(
        self, batch_id: UUID, db: AsyncSession
    ) -> "IngestionBatch | None": ...
    async def members(
        self, batch_id: UUID, db: AsyncSession
    ) -> "list[IngestionBatchMember]": ...
    async def create_admission(
        self,
        admission: "BatchAdmission",
        settings: "ManagedBatchSettings",
        db: AsyncSession,
    ) -> "IngestionBatch": ...
    async def admission_is_live(
        self, batch_id: UUID, member_id: UUID, db: AsyncSession
    ) -> bool: ...
    async def record_uploaded_member(
        self, batch_id: UUID, member_id: UUID, compressed_bytes: int, db: AsyncSession
    ) -> bool: ...
    async def accept_admission(self, batch_id: UUID, db: AsyncSession) -> bool: ...
    async def claim_execution(
        self,
        batch_id: UUID,
        generation: int,
        settings: "ManagedBatchSettings",
        db: AsyncSession,
    ) -> "ExecutionClaim | None": ...
    async def renew_execution(
        self, claim: "ExecutionClaim", lease_seconds: int, db: AsyncSession
    ) -> bool: ...
    async def start_member(
        self, claim: "ExecutionClaim", member_id: UUID, db: AsyncSession
    ) -> bool: ...
    async def record_prepared_member(
        self,
        claim: "ExecutionClaim",
        member_id: UUID,
        preparation: "BatchPreparation",
        db: AsyncSession,
    ) -> bool: ...
    async def record_member_failure(
        self,
        claim: "ExecutionClaim",
        member_id: UUID,
        failure: "BatchFailure",
        db: AsyncSession,
    ) -> bool: ...
    async def await_confirmation(
        self,
        claim: "ExecutionClaim",
        incoming_dates: tuple["date", ...],
        revision: int,
        db: AsyncSession,
    ) -> bool: ...
    async def confirm_load(
        self,
        batch_id: UUID,
        generation: int,
        warning_revision: int,
        report_digest: str | None,
        db: AsyncSession,
    ) -> bool: ...
    async def enter_publication(
        self, claim: "ExecutionClaim", db: AsyncSession
    ) -> bool: ...
    async def complete_publication(
        self,
        claim: "ExecutionClaim",
        result: "BatchPublicationResult",
        db: AsyncSession,
    ) -> bool: ...
    async def fail(
        self,
        observation: "RecoveryObservation",
        failure: "BatchFailure",
        db: AsyncSession,
    ) -> bool: ...
    async def cancel(
        self, observation: "RecoveryObservation", db: AsyncSession
    ) -> bool: ...
    async def expire(
        self, observation: "RecoveryObservation", db: AsyncSession
    ) -> bool: ...
    async def revoke_and_redeliver(
        self,
        observation: "RecoveryObservation",
        settings: "ManagedBatchSettings",
        db: AsyncSession,
    ) -> bool: ...
    async def recovery_candidates(
        self,
        db: AsyncSession,
        limit: int = 100,
        *,
        after: tuple[datetime, UUID] | None = None,
        upper: datetime | None = None,
    ) -> "list[IngestionBatch]": ...
    async def cleanup_candidates(
        self,
        db: AsyncSession,
        limit: int = 100,
        *,
        after: tuple[datetime, UUID] | None = None,
        upper: datetime | None = None,
    ) -> "list[IngestionBatch]": ...
    async def claim_cleanup(
        self,
        batch_id: UUID,
        lease_seconds: int,
        db: AsyncSession,
        *,
        observed_token: UUID | None = None,
        observed_deadline: datetime | None = None,
    ) -> "CleanupClaim | None": ...
    async def renew_cleanup(
        self, claim: "CleanupClaim", lease_seconds: int, db: AsyncSession
    ) -> bool: ...
    async def finish_cleanup(
        self,
        claim: "CleanupClaim",
        db: AsyncSession,
        failure: "BatchFailure | None" = None,
    ) -> bool: ...


class IRepository[ModelT](abc.ABC):
    """Base repository interface generic over the row projection it returns.

    ``ModelT`` is the value each method hands back. For most repositories it is
    the mapped ORM row; the user repository binds it to the detached ``UserRead``
    projection its reads deliberately return instead of an identity-mapped row.

    Three port shapes are modelled rather than one: this generic base, the
    standalone ``abc.ABC`` ports whose methods name their own row type
    (``IAccessRepository``, ``IRegistrationRequestRepository`` and
    ``IAggregatedDataRepository``), and the structural ``Protocol`` ports. The
    two ports that do not derive from here do not do so in the repositories
    either, so forcing one shape would invent an inheritance that does not exist.
    """

    @abc.abstractmethod
    async def get(self, id: UUID, db: AsyncSession) -> ModelT | None:
        """Get object by ID."""
        pass

    @abc.abstractmethod
    async def get_all(
        self, db: AsyncSession, limit: int | None = None, skip: int = 0
    ) -> list[ModelT]:
        """Get objects, optionally bounded (``limit``/``skip``)."""
        pass

    @abc.abstractmethod
    async def create(self, db: AsyncSession, **kwargs) -> ModelT | None:
        """Create new object."""
        pass

    @abc.abstractmethod
    async def update(self, id: UUID, db: AsyncSession, **kwargs) -> ModelT | None:
        """Update object."""
        pass

    @abc.abstractmethod
    async def delete(self, id: UUID, db: AsyncSession) -> bool:
        """Delete object."""
        pass


class IUserRepository(IRepository["UserRead"]):
    """User repository interface.

    The CRUD shape hands back the detached ``UserRead`` projection, not the
    identity-mapped row: every identity read refuses relationship loading, and
    the credential read (``get_with_hash``) is the one method that needs the
    mapped row and says so in its own type.
    """

    @abc.abstractmethod
    async def get_by_email(self, email: str, db: AsyncSession) -> "UserRead | None":
        """Get user by email."""
        pass

    @abc.abstractmethod
    async def get_by_email_with_hash(
        self, email: str, db: AsyncSession
    ) -> "User | None":
        """Get user by email with password hash."""
        pass

    @abc.abstractmethod
    async def get_with_hash(self, id: UUID, db: AsyncSession) -> "User | None":
        """Get user by ID with password hash."""
        pass

    @abc.abstractmethod
    async def get_active_admin_population(self, db: AsyncSession) -> list[UUID]:
        """Return the identifiers of every active administrator as scalars.

        "Active administrator" means ``role == ADMIN`` and ``is_active`` true.
        An inactive administrator does not count toward availability, so the
        last-active-administrator invariant reads this predicate, not the total
        administrator population.

        No row lock is taken here. Serialization of administrator-population
        transitions comes from the caller's transaction-scoped advisory lock
        (``acquire_admin_population_lock``); the caller must hold that lock
        before calling this read.
        """
        pass

    @abc.abstractmethod
    async def other_users_exist(self, exclude_id: UUID, db: AsyncSession) -> bool:
        """Return True when at least one user other than ``exclude_id`` exists."""
        pass


class IDashboardRepository(IRepository["Dashboard"]):
    """Dashboard repository interface."""

    @abc.abstractmethod
    async def get_by_user(
        self,
        user_id: UUID,
        db: AsyncSession,
        is_admin: bool = False,
        limit: int | None = None,
        skip: int = 0,
    ) -> list[tuple["Dashboard", str | None]]:
        """Get dashboards by user with permission, optionally bounded."""
        pass

    @abc.abstractmethod
    async def get_by_name(self, name: str, db: AsyncSession) -> "Dashboard | None":
        """Get dashboard by name."""
        pass

    @abc.abstractmethod
    async def update_template_release(
        self, id: UUID, template_release_id: UUID, db: AsyncSession
    ) -> bool:
        """Write the trusted release reference from the package apply lifecycle."""
        pass


class IAccessRepository(abc.ABC):
    """Access repository interface."""

    @abc.abstractmethod
    async def grant_access(
        self,
        db: AsyncSession,
        user_id: UUID,
        dashboard_id: UUID,
        permission: DashboardPermission = DashboardPermission.VIEW,
    ) -> "DashboardAccess | None":
        """Grant user access to dashboard.

        Returns the ``DashboardAccess`` row reflecting the requested grant. A
        grant for a ``(user_id, dashboard_id)`` pair that already has one
        applies the requested permission and returns the stored row as written:
        the conflict is absorbed by ``ON CONFLICT DO UPDATE`` on the pair's
        primary key, so two concurrent grants of the same pair cannot fail.
        ``None`` means no row could be read back, which the caller is not
        expected to distinguish.
        """
        pass

    @abc.abstractmethod
    async def revoke_access(
        self, user_id: UUID, dashboard_id: UUID, db: AsyncSession
    ) -> bool:
        """Revoke user access to dashboard."""
        pass

    @abc.abstractmethod
    async def check_access(
        self, user_id: UUID, dashboard_id: UUID, db: AsyncSession
    ) -> DashboardPermission | None:
        """Check user access level to dashboard."""
        pass

    @abc.abstractmethod
    async def get_user_dashboards(
        self, user_id: UUID, db: AsyncSession, limit: int | None = None, skip: int = 0
    ) -> list["Dashboard"]:
        """Get dashboards available to user, optionally bounded."""
        pass

    @abc.abstractmethod
    async def get_accessible_dashboard_ids(
        self, user_id: UUID, dashboard_ids: Sequence[UUID], db: AsyncSession
    ) -> set[UUID]:
        """Return the subset of candidate dashboards the user may view or better.

        One query answers a whole candidate set, so a caller resolving a layout's
        referencing set never issues a grant query per dashboard.
        """
        pass

    @abc.abstractmethod
    async def get_all(self, db: AsyncSession) -> list["DashboardAccess"]:
        """Get all access records."""
        pass

    @abc.abstractmethod
    async def get_by_dashboard(
        self,
        dashboard_id: UUID,
        db: AsyncSession,
        limit: int | None = None,
        skip: int = 0,
    ) -> list["DashboardAccess"]:
        """Get access records for a dashboard, optionally bounded."""
        pass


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


class IRegistrationRequestRepository(abc.ABC):
    """Registration request repository interface."""

    @abc.abstractmethod
    async def create(
        self, email: str, ip: str | None, db: AsyncSession
    ) -> "RegistrationRequest | None":
        """Create new registration request.

        ``None`` means the email already has a request (the insert is
        conflict-tolerant), not that the write failed.
        """
        pass

    @abc.abstractmethod
    async def get_by_id(
        self, request_id: UUID, db: AsyncSession
    ) -> "RegistrationRequest | None":
        """Get registration request by ID."""
        pass

    @abc.abstractmethod
    async def get_by_email(
        self, email: str, db: AsyncSession
    ) -> "RegistrationRequest | None":
        """Get registration request by email."""
        pass

    @abc.abstractmethod
    async def get_all(
        self, db: AsyncSession, limit: int | None = None, skip: int = 0
    ) -> list["RegistrationRequest"]:
        """Get registration requests, optionally bounded."""
        pass

    @abc.abstractmethod
    async def update_status(
        self,
        request_id: UUID,
        status: str,
        db: AsyncSession,
        reviewed_by: UUID | None = None,
    ) -> RegistrationTransition:
        """Claim a pending registration request transition.

        Returns whether the row was claimed, absent, or present but no longer
        pending. The claim carries the request email for the winner.
        """
        pass

    @abc.abstractmethod
    async def delete(self, request_id: UUID, db: AsyncSession) -> bool:
        """Delete registration request."""
        pass


class IAggregatedDataRepository(abc.ABC):
    """Aggregated data repository interface."""

    async def represented_dates_for_graph(
        self,
        dashboard_id: UUID,
        graph_id: UUID,
        db: AsyncSession,
        incoming_dates: tuple[date, ...],
    ) -> set[date]:
        """Return uncapped date intersection for one verified retained base."""
        raise NotImplementedError

    async def stored_period_bounds(
        self,
        dashboard_id: UUID,
        graph_id: UUID,
        db: AsyncSession,
    ) -> tuple[date | None, date | None]:
        """Return inclusive stored date bounds of one graph, or ``(None, None)``."""
        raise NotImplementedError

    async def represented_dates_in_range(
        self,
        dashboard_id: UUID,
        graph_id: UUID,
        db: AsyncSession,
        start: date,
        end: date,
        incoming_dates: tuple[date, ...],
    ) -> set[date]:
        """Return represented dates in ``[start, end]`` intersected with incoming."""
        raise NotImplementedError

    @abc.abstractmethod
    async def bulk_insert(
        self,
        db: AsyncSession,
        dashboard_id: UUID,
        records: list[dict[str, Any]],
        clear_old: bool = True,
    ) -> int:
        """Batch-insert aggregated data through the canonical write path.

        The contract is not a licence to write raw rows: an implementation must
        not store aggregated data without canonicalising each record's ``dims``
        exactly as the canonical store does, or it stores a second identity for
        a category the canonical path already stores as one (DP-110). The
        implementation raises ``AppException`` and writes nothing when it has no
        clean way to honour that; callers write through
        ``mkobi.data.storage.manager.StorageManager.save_aggregates`` instead.
        """
        pass

    @abc.abstractmethod
    async def get_by_dashboard_id(
        self, dashboard_id: UUID, db: AsyncSession
    ) -> list["AggregatedData"]:
        """Get aggregated data for dashboard."""
        pass

    @abc.abstractmethod
    async def get_by_graph_id(
        self,
        graph_id: UUID,
        db: AsyncSession,
        dashboard_id: UUID | None = None,
        filters: dict[str, Any] | None = None,
    ) -> list["AggregatedData"]:
        """Get aggregated data for graph."""
        pass

    @abc.abstractmethod
    async def get_by_graph_id_limited(
        self,
        graph_id: UUID,
        db: AsyncSession,
        max_rows: int,
        dashboard_id: UUID | None = None,
        filters: dict[str, Any] | None = None,
    ) -> list[Any]:
        """Get at most ``max_rows`` aggregated rows for graph.

        Deliberately left unparameterised: the one consumer
        (``services/data_service.py::_served_row_keys``) declares a structural
        ``list[_ServedRow]`` parameter, and ``list`` is invariant, so naming
        ``AggregatedData`` here would force a consumer edit outside this
        interface. The row shape is still checked structurally at that call site.
        """
        pass

    @abc.abstractmethod
    async def count_by_graph_id(
        self,
        graph_id: UUID,
        db: AsyncSession,
        dashboard_id: UUID | None = None,
        filters: dict[str, Any] | None = None,
    ) -> int:
        """Return the true, untruncated row count for graph."""
        pass

    @abc.abstractmethod
    async def count_by_dashboard_id(
        self,
        dashboard_id: UUID,
        db: AsyncSession,
    ) -> int:
        """Return the true, untruncated row count for dashboard."""
        pass

    @abc.abstractmethod
    async def dimension_presence(
        self,
        dashboard_id: UUID,
        field: str,
        db: AsyncSession,
        *,
        legacy_fields: Sequence[str] = (),
    ) -> tuple[bool, bool, bool]:
        """Answer ``(has_rows, key_present, legacy_key_present)`` in one statement.

        ``has_rows`` reports whether the dashboard has any stored aggregate row
        at all, ``key_present`` whether the canonical ``field`` key exists on a
        stored row (a present key with a JSON ``null`` value counts), and
        ``legacy_key_present`` whether any pre-cutover bound-name key from
        ``legacy_fields`` still exists. One statement, because the readiness
        predicate may only add one degraded-arm statement to a filtered read.
        """
        pass

    @abc.abstractmethod
    async def get_dashboard_page(
        self,
        dashboard_id: UUID,
        db: AsyncSession,
        *,
        per_graph_rows: int,
        max_rows_total: int,
        filters: dict[str, Any] | None = None,
        graph_id: UUID | None = None,
    ) -> list[Any]:
        """Read one bounded page for every chart of a dashboard in one statement.

        Returns a flat rowset of ``graph_id``, ``total``, ``allocation``, ``id``,
        ``dims`` and ``metrics`` labels, ordered by ``graph_id`` then ``id``. One
        row exists per kept aggregate row, plus one null-row per chart that kept
        none, so every chart's true filtered total and allocation reach the
        caller even at a zero allocation.
        """
        pass

    @abc.abstractmethod
    async def delete_by_graph_id(
        self,
        graph_id: UUID,
        db: AsyncSession,
    ) -> int:
        """Delete aggregated data for graph."""
        pass

    @abc.abstractmethod
    async def delete_by_dashboard_id(
        self,
        dashboard_id: UUID,
        db: AsyncSession,
    ) -> int:
        """Delete all aggregated data for dashboard."""
        pass

    @abc.abstractmethod
    async def get_dims_values(
        self,
        graph_id: UUID,
        dim_name: str,
        db: AsyncSession,
        limit: int | None = None,
        skip: int = 0,
    ) -> list[str]:
        """Get unique dimension values for graph, optionally bounded."""
        pass

    @abc.abstractmethod
    async def count_dims_values(
        self,
        graph_id: UUID,
        dim_name: str,
        db: AsyncSession,
    ) -> int:
        """Return the true, untruncated count of distinct dimension values."""
        pass


class ILayoutRepository(IRepository["Layout"]):
    """Layout repository interface."""

    @abc.abstractmethod
    async def get_by_name(self, name: str, db: AsyncSession) -> Any | None:
        """Get layout by name."""
        pass

    @abc.abstractmethod
    async def get_dashboard_id_for_layout(
        self, layout_id: UUID, db: AsyncSession
    ) -> UUID | None:
        """Get first dashboard ID associated with layout.

        Args:
            layout_id: Layout identifier.
            db: Async database session.

        Returns:
            Dashboard ID if layout has associated dashboard, None otherwise.
        """
        pass

    @abc.abstractmethod
    async def get_dashboard_ids_for_layout(
        self, layout_id: UUID, db: AsyncSession
    ) -> list[UUID]:
        """Enumerate every reference for lock-protected shared-object mutation."""
        pass

    @abc.abstractmethod
    async def get_dashboard_ids_by_layout_ids(
        self, layout_ids: Sequence[UUID], db: AsyncSession
    ) -> dict[UUID, list[UUID]]:
        """Map a candidate layout set to every referencing dashboard in one query.

        A layout with no referencing dashboard is absent from the mapping, so a
        layout bound to many dashboards is resolved without a query per
        dashboard.
        """
        pass

    @abc.abstractmethod
    async def get_layouts_by_dashboard_ids(
        self,
        dashboard_ids: list[UUID],
        db: AsyncSession,
        limit: int | None = None,
        skip: int = 0,
    ) -> list[Any]:
        """Get layouts by dashboard IDs, optionally bounded.

        Args:
            dashboard_ids: List of dashboard IDs.
            db: Async database session.
            limit: Optional maximum number of rows.
            skip: Number of rows to skip (offset).

        Returns:
            List of layout models.
        """
        pass


class IFilterRepository(IRepository["Filter"]):
    """Filter repository interface."""

    @abc.abstractmethod
    async def get_by_name(self, name: str, db: AsyncSession) -> Any | None:
        """Get filter by name."""
        pass


class IGraphRepository(IRepository["Graph"]):
    """Graph repository interface."""

    @abc.abstractmethod
    async def get_by_dashboard_id(
        self,
        dashboard_id: UUID,
        db: AsyncSession,
        limit: int | None = None,
        skip: int = 0,
    ) -> list[Any]:
        """Get graphs by dashboard ID, optionally bounded."""
        pass

    @abc.abstractmethod
    async def get_by_dashboard_ids(
        self,
        dashboard_ids: list[UUID],
        db: AsyncSession,
        limit: int | None = None,
        skip: int = 0,
    ) -> list[Any]:
        """Get graphs by multiple dashboard IDs, optionally bounded."""
        pass

    @abc.abstractmethod
    async def get_by_name_and_dashboard(
        self, name: str, dashboard_id: UUID, db: AsyncSession
    ) -> Any | None:
        """Get graph by name and dashboard ID."""
        pass

    @abc.abstractmethod
    async def count_by_dashboard_id(self, dashboard_id: UUID, db: AsyncSession) -> int:
        """Return the number of graphs stored for one dashboard."""
        pass


class IDashboardFilterValuesRepository(abc.ABC):
    """Dashboard filter values repository interface."""

    @abc.abstractmethod
    async def get_filter_values(
        self,
        dashboard_id: UUID,
        filter_name: str,
        db: AsyncSession,
        limit: int | None = None,
        skip: int = 0,
    ) -> list[str]:
        """Get filter values by dashboard ID and filter name, optionally bounded."""
        pass

    @abc.abstractmethod
    async def count_filter_values(
        self, dashboard_id: UUID, filter_name: str, db: AsyncSession
    ) -> int:
        """Return the true, untruncated count of values for a filter."""
        pass

    @abc.abstractmethod
    async def present_filter_names(
        self, dashboard_id: UUID, filter_names: Sequence[str], db: AsyncSession
    ) -> set[str]:
        """Which of ``filter_names`` published at least one option value.

        One grouped read over the ``(dashboard_id, filter_name)`` prefix served
        by ``idx_dashboard_filter_values_lookup``, so a request with any number of
        submitted fields costs the readiness predicate one vocabulary statement.
        No value is materialised and no count is taken; the result is consumed as
        membership only, and every name it omits is answered by the aggregate
        presence arm.
        """
        pass

    @abc.abstractmethod
    async def save_filter_values(
        self, dashboard_id: UUID, filter_name: str, values: list[str], db: AsyncSession
    ) -> int:
        """Save filter values (clear-then-insert for idempotency)."""
        pass

    @abc.abstractmethod
    async def clear_dashboard_values(self, dashboard_id: UUID, db: AsyncSession) -> int:
        """Clear all filter values for a dashboard."""
        pass


class IProcessingConfigRepository(IRepository["ProcessingConfig"]):
    """Processing config repository interface."""

    # Inherits get(id, db), get_all(db), create(db, **kwargs), update(id, db, **kwargs), delete(id, db)
    # Processing configs are retrieved via get(id) where id is dashboard_id


class IProcessingLogRepository(abc.ABC):
    """Processing log repository interface."""

    @abc.abstractmethod
    async def create_log(
        self,
        dashboard_id: UUID | None,
        status: ProcessingStatus,
        message: str | None,
        db: AsyncSession,
    ) -> Any:
        """Create new processing log."""
        pass

    @abc.abstractmethod
    async def update_status(
        self,
        log_id: UUID,
        status: ProcessingStatus,
        message: str | None,
        db: AsyncSession,
        finished_at: datetime | None = None,
        error_code: str | None = None,
    ) -> None:
        """Update processing log status."""
        pass

    @abc.abstractmethod
    async def lock_row_status(
        self,
        log_id: UUID,
        db: AsyncSession,
    ) -> ProcessingStatus | None:
        """Lock this row without waiting and return its status."""
        pass

    @abc.abstractmethod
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
        """Transition a row only while it still carries ``current``."""
        pass

    @abc.abstractmethod
    async def get_by_dashboard(
        self,
        dashboard_id: UUID | None,
        db: AsyncSession,
    ) -> list[ProcessingLogRead]:
        """Get all processing logs for dashboard."""
        pass

    @abc.abstractmethod
    async def get_filtered(
        self,
        filters: ProcessingLogFilter,
        db: AsyncSession,
    ) -> list[ProcessingLogRead]:
        """Get processing logs with filtering."""
        pass

    @abc.abstractmethod
    async def get_latest_by_dashboard(
        self,
        dashboard_id: UUID,
        db: AsyncSession,
    ) -> ProcessingLogRead | None:
        """Get latest processing log for dashboard."""
        pass

    @abc.abstractmethod
    async def get_by_id(
        self,
        log_id: UUID,
        db: AsyncSession,
    ) -> ProcessingLogRead | None:
        """Get log by ID."""
        pass

    @abc.abstractmethod
    async def delete(
        self,
        dashboard_id: UUID,
        db: AsyncSession,
    ) -> bool:
        """Delete processing logs by dashboard ID."""
        pass


class IDashboardQueryRepository(Protocol):
    """Complete reductions counted before bounded transfer in the caller's snapshot."""

    async def observed_range(
        self,
        graph_id: UUID,
        dashboard_id: UUID,
        audience: str | None,
        db: AsyncSession,
    ) -> tuple[date | None, date | None, int]: ...

    async def chart_observed_bounds(
        self,
        graph_id: UUID,
        dashboard_id: UUID,
        scope: "RowScope",
        db: AsyncSession,
    ) -> tuple[date | None, date | None]: ...

    async def market_entity_rank(
        self,
        graph_id: UUID,
        dashboard_id: UUID,
        scope: "RowScope",
        budget: int,
        db: AsyncSession,
    ) -> tuple[int, list[str]]: ...

    async def market_entity_rank_by_year(
        self,
        graph_id: UUID,
        dashboard_id: UUID,
        scope: "RowScope",
        budget: int,
        db: AsyncSession,
    ) -> dict[int, tuple[int, list[str]]]: ...

    async def annual_totals(
        self,
        graph_id: UUID,
        dashboard_id: UUID,
        scope: "RowScope",
        budget: int,
        db: AsyncSession,
    ) -> tuple[int, list["AnnualTotal"], "ObservedBounds"]: ...

    async def annual_shares(
        self,
        graph_id: UUID,
        dashboard_id: UUID,
        scope: "RowScope",
        budget: int,
        db: AsyncSession,
    ) -> tuple[int, list["AnnualShare"], "ObservedBounds"]: ...

    async def comparable_ytd_bounds(
        self,
        graph_id: UUID,
        dashboard_id: UUID,
        scope: "RowScope",
        db: AsyncSession,
    ) -> tuple[date | None, date | None]: ...

    async def comparable_ytd_totals(
        self,
        graph_id: UUID,
        dashboard_id: UUID,
        scope: "RowScope",
        first_year: int,
        cutoff: date,
        budget: int,
        db: AsyncSession,
    ) -> tuple[
        int,
        list[tuple[int, str, str | None, float | None, date, date]],
        "ObservedBounds",
    ]: ...

    async def comparable_ytd_census(
        self,
        graph_id: UUID,
        dashboard_id: UUID,
        scope: "RowScope",
        first_year: int,
        cutoff: date,
        db: AsyncSession,
    ) -> tuple[int, int, bool]: ...

    async def weekly_current(
        self,
        graph_id: UUID,
        dashboard_id: UUID,
        scope: "RowScope",
        budget: int,
        db: AsyncSession,
    ) -> tuple[int, list["WeeklyTotal"], "ObservedBounds"]: ...

    async def weekly_prior(
        self,
        graph_id: UUID,
        dashboard_id: UUID,
        scope: "RowScope",
        iso_pairs: tuple[tuple[int, int], ...],
        db: AsyncSession,
    ) -> dict[tuple[int, int], float | None]: ...

    async def profile_segments(
        self,
        graph_id: UUID,
        dashboard_id: UUID,
        scope: "RowScope",
        segment_key: str,
        budget: int,
        db: AsyncSession,
        *,
        rank_segments: bool = False,
    ) -> tuple[int, list["SegmentShare"], "ObservedBounds"]: ...

    async def profile_segments_by_year(
        self,
        graph_id: UUID,
        dashboard_id: UUID,
        scope: "RowScope",
        segment_key: str,
        budget: int,
        db: AsyncSession,
        *,
        rank_segments: bool = False,
    ) -> dict[int, "SegmentYear"]: ...

    async def duration_family_totals(
        self,
        graph_id: UUID,
        dashboard_id: UUID,
        scope: "RowScope",
        raw_measure: str,
        standard_measure: str,
        group_budget: int,
        db: AsyncSession,
    ) -> dict[tuple[str, str | None], "FamilyRatio"]: ...

    async def duration_family_totals_by_year(
        self,
        graph_id: UUID,
        dashboard_id: UUID,
        scope: "RowScope",
        raw_measure: str,
        standard_measure: str,
        group_budgets: dict[int, int],
        db: AsyncSession,
    ) -> dict[int, dict[tuple[str, str | None], "FamilyRatio"]]: ...

    async def latest_profile_year(
        self,
        graph_id: UUID,
        dashboard_id: UUID,
        scope: "RowScope",
        db: AsyncSession,
    ) -> int | None: ...

    async def profile_years(
        self,
        graph_id: UUID,
        dashboard_id: UUID,
        scope: "RowScope",
        db: AsyncSession,
    ) -> list[int]: ...

    async def group_missing_dimension_facts(
        self,
        graph_id: UUID,
        dashboard_id: UUID,
        scope: "RowScope",
        segment_key: str,
        db: AsyncSession,
    ) -> dict[tuple[str, str | None], int]: ...

    async def group_missing_dimension_facts_by_year(
        self,
        graph_id: UUID,
        dashboard_id: UUID,
        scope: "RowScope",
        segment_key: str,
        db: AsyncSession,
    ) -> dict[int, dict[tuple[str, str | None], int]]: ...

    async def scope_census(
        self,
        graph_id: UUID,
        dashboard_id: UUID,
        scope: "RowScope | None",
        db: AsyncSession,
        *,
        date_start: date | None = None,
        date_end: date | None = None,
    ) -> tuple[int, int, bool, int | None, "ObservedBounds"]: ...

    async def scope_census_by_year(
        self,
        graph_id: UUID,
        dashboard_id: UUID,
        scope: "RowScope",
        db: AsyncSession,
    ) -> dict[int, tuple[int, int, bool, int, "ObservedBounds"]]: ...

    async def graph_is_covered(
        self,
        graph_id: UUID,
        dashboard_id: UUID,
        db: AsyncSession,
    ) -> bool: ...

    async def scope_census_with_missing(
        self,
        graph_id: UUID,
        dashboard_id: UUID,
        scope: "RowScope",
        segment_key: str,
        db: AsyncSession,
    ) -> tuple[int, int, bool, int, int]: ...

    async def profile_scatter(
        self,
        graph_id: UUID,
        dashboard_id: UUID,
        scope: "RowScope",
        budget: int,
        db: AsyncSession,
    ) -> tuple[
        int,
        tuple[int, float, int, int, int, int],
        list[tuple[str, float, int, int, int, int]],
    ]: ...

    async def profile_scatter_by_year(
        self,
        graph_id: UUID,
        dashboard_id: UUID,
        scope: "RowScope",
        budget: int,
        db: AsyncSession,
    ) -> dict[
        int,
        tuple[
            int,
            tuple[int, float, int, int, int, int],
            list[tuple[str, float, int, int, int, int]],
        ],
    ]: ...

    async def option_page(
        self,
        graph_id: UUID,
        dashboard_id: UUID,
        dim_key: str,
        context: "RowScope",
        exclude_values: tuple[str, ...],
        selected_values: tuple[str, ...],
        offset: int,
        limit: int,
        db: AsyncSession,
        *,
        search: str | None = None,
    ) -> tuple[int, list[str], list[str]]: ...

    async def option_vocabularies(
        self,
        graph_id: UUID,
        dashboard_id: UUID,
        context: "RowScope",
        requests: Sequence["OptionVocabularyRequest"],
        db: AsyncSession,
        *,
        finite_date_bounds: bool,
    ) -> list[tuple[int, list[str], list[str]]]: ...

    async def scatter_group_count(
        self,
        graph_id: UUID,
        dashboard_id: UUID,
        scope: "RowScope",
        windows: tuple[tuple[int, date, date], ...],
        db: AsyncSession,
    ) -> tuple[int, "ObservedBounds"]: ...

    async def scatter_window_census(
        self,
        graph_id: UUID,
        dashboard_id: UUID,
        scope: "RowScope",
        windows: tuple[tuple[int, date, date], ...],
        db: AsyncSession,
    ) -> tuple[int, int, bool]: ...

    async def scatter_weekly(
        self,
        graph_id: UUID,
        dashboard_id: UUID,
        scope: "RowScope",
        window_start: date,
        window_end: date,
        iso_year: int,
        weekly_budget: int,
        db: AsyncSession,
    ) -> tuple[
        list[tuple[str, str | None, int, float | None]],
        list[tuple[str, str | None, int, int]],
    ]: ...
