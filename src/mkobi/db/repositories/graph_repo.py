"""Repository for graph operations.

Provides CRUD methods for Graph model.
All methods use contextual session management and handle errors.
"""

import logging
from typing import Any, cast
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import raiseload

from mkobi.db.models import graphs as graph_model
from mkobi.interfaces.repository_interfaces import IGraphRepository

logger = logging.getLogger(__name__)

#: Graph relationships no caller of this repository reads.
#:
#: Both are ``lazy="selectin"`` on the model, so an unadorned entity read fires
#: a batched select for each. ``aggregated_data`` is the graph's whole stored
#: aggregate volume, and ``dashboard`` reaches the *second hop* -- ``Dashboard``
#: is itself ``selectin`` on ``aggregated_data`` and ``graphs``, and
#: ``graphs`` loads ``Graph`` rows whose own relationship is eager again -- so
#: one graph read materialises a whole dashboard's aggregates. That two-hop
#: cascade, running before the route's 2,000-per-graph / 20,000-total caps are
#: applied, is what made ``GET /api/v1/data/aggregated`` allocate the incident
#: table.
#:
#: Nothing in this file's callers reads either relationship: the response
#: payload comes from ``AggregatedDataRepository`` under a ``LIMIT``, and every
#: caller of these methods consumes scalar columns only (``GraphRead`` declares
#: no relationship field, and Pydantic ``from_attributes`` touches declared
#: fields only). They are refused by name rather than with a wildcard, matching
#: ``dashboard_repo._metadata_only``: a future relationship is a decision, not
#: an inherited assumption.
#:
#: ``create`` is the one entity path with no read at all: ``id`` is the mapped
#: column's client-side ``uuid4`` default, set on the instance before the insert
#: carries it, and the insert's own ``RETURNING`` brings back the only
#: server-generated column (``created_at``), so no follow-up read is needed (see
#: :meth:`GraphRepository.create`).
_UNUSED_RELATIONSHIPS = ("aggregated_data", "dashboard")


def _metadata_only() -> list[Any]:
    """Loader options for a graph metadata read.

    Refuses every relationship no caller reads, so the read stays at the graph
    statement and is independent of the stored aggregate volume, and any
    accidental access raises an ``InvalidRequestError`` instead of silently
    loading the table.

    The delete lookup carries the same options: the refusal is a *query* option,
    not a mapper default, and SQLAlchemy's unit of work performs its cascade
    history lookup with ``NO_RAISE`` set, so ``cascade="all, delete-orphan"``
    still loads and deletes the graph's own rows. That behaviour is pinned by
    ``TestGraphMetadataReads::test_delete_still_removes_the_owned_aggregates_only``.
    """
    return [
        raiseload(getattr(graph_model.Graph, name)) for name in _UNUSED_RELATIONSHIPS
    ]


class GraphRepository(IGraphRepository):
    """Repository for graph operations.

    Provides methods for creating, reading, updating and deleting
    graphs in the database. All operations are performed within a
    separate database session with automatic transaction management.
    Implements IGraphRepository interface.
    """

    async def get(self, id: UUID, db: AsyncSession) -> graph_model.Graph | None:
        """Get graph by ID, refusing both relationships.

        The ``graph_id`` branch of ``GET /api/v1/data/aggregated`` is one of the
        two request paths that reaches this method; its callers read scalars
        only (``type``, ``name``, ``config``, ``dashboard_id``), never the
        graph's aggregate rows nor its dashboard entity -- see
        ``_metadata_only``.

        Args:
            id: Graph identifier (UUID).
            db: Async database session.

        Returns:
            Graph model or None if not found.
        """
        try:
            result = await db.execute(
                select(graph_model.Graph)
                .where(graph_model.Graph.id == id)
                .options(*_metadata_only())
            )
            graph = result.scalar_one_or_none()
            if graph:
                logger.info("Graph retrieved: id=%s", id)
            else:
                logger.warning("Graph not found: id=%s", id)
            return cast(graph_model.Graph | None, graph)
        except SQLAlchemyError as e:
            logger.error("Error getting graph id=%s: %s", id, e)
            raise

    async def get_by_dashboard_id(
        self,
        dashboard_id: UUID,
        db: AsyncSession,
        limit: int | None = None,
        skip: int = 0,
    ) -> list[graph_model.Graph]:
        """Get graphs for dashboard, optionally bounded.

        Args:
            dashboard_id: Dashboard identifier (UUID).
            db: Async database session.
            limit: Optional maximum number of rows; ``None`` returns all.
            skip: Number of rows to skip (offset).

        The rows are ordered by ``Graph.id`` ascending, the same stable key the
        aggregate read uses. The route iterates these graphs under a shared row
        budget, so an unspecified order made *which* charts got truncated vary
        between identical requests; pinning the order makes both the unbounded
        and the bounded paths deterministic (DP-108).

        Both relationships are refused: the endpoint that calls this reads a
        graph's scalar metadata and then fetches each graph's aggregates through
        its own ``LIMIT``-bounded query (see ``_metadata_only``).

        Returns:
            List of dashboard graphs ordered by ascending id.
        """
        try:
            query = (
                select(graph_model.Graph)
                .where(graph_model.Graph.dashboard_id == dashboard_id)
                .order_by(graph_model.Graph.id)
                .options(*_metadata_only())
            )
            if limit is not None:
                query = query.offset(skip).limit(limit)
            result = await db.execute(query)
            graphs = list(result.scalars().all())
            logger.info(
                "Graphs retrieved for dashboard_id=%s, count: %s",
                dashboard_id,
                len(graphs),
            )
            return graphs
        except SQLAlchemyError as e:
            logger.error("Error getting graphs dashboard_id=%s: %s", dashboard_id, e)
            raise

    async def get_by_dashboard_ids(
        self,
        dashboard_ids: list[UUID],
        db: AsyncSession,
        limit: int | None = None,
        skip: int = 0,
    ) -> list[graph_model.Graph]:
        """Get graphs for multiple dashboards, optionally bounded.

        Args:
            dashboard_ids: List of dashboard identifiers (UUID).
            db: Async database session.
            limit: Optional maximum number of rows; ``None`` returns all.
            skip: Number of rows to skip (offset).

        Both relationships are refused; callers read scalar metadata only (see
        ``_metadata_only``).

        Returns:
            List of graphs from the specified dashboards.
            Empty list if dashboard_ids is empty.
        """
        if not dashboard_ids:
            return []
        try:
            query = (
                select(graph_model.Graph)
                .where(graph_model.Graph.dashboard_id.in_(dashboard_ids))
                .options(*_metadata_only())
            )
            if limit is not None:
                query = query.offset(skip).limit(limit)
            result = await db.execute(query)
            graphs = list(result.scalars().all())
            logger.info(
                "Graphs retrieved for %d dashboard_ids, count: %s",
                len(dashboard_ids),
                len(graphs),
            )
            return graphs
        except SQLAlchemyError as e:
            logger.error("Error getting graphs by dashboard ids: %s", e)
            raise

    async def create(self, db: AsyncSession, **kwargs: Any) -> graph_model.Graph | None:
        """Create new graph.

        The flush is the read: the instance already holds every value
        ``GraphRead`` declares, so no statement follows it. ``id`` comes from the
        mapped column's client-side ``uuid4`` default, so it is set on the
        instance *before* the insert writes it; ``created_at`` is the only
        server-generated column, returned by the insert itself (``INSERT …
        RETURNING graphs.created_at``). Every other field is a supplied argument
        or a client default (``config``, ``dimensions``, ``metrics``), so the
        response contract — every declared scalar plus ``id`` and
        ``created_at`` — is complete without a second statement. A generated
        ``id`` and a caller-supplied one (package apply) populate identically.

        No ``Session.refresh`` runs here. Under the mapper's ``selectin``
        defaults a refresh fires ``Graph.aggregated_data`` and then
        ``Graph.dashboard``, whose own eager tree reads the whole owning
        dashboard's aggregate rows — ``SELECT … FROM aggregated_data WHERE
        dashboard_id IN (…)`` — for a graph that has no rows yet. That is why
        creation cost scaled with retained volume on ``POST /api/v1/graphs``
        and on package reconciliation.

        Args:
            db: Async database session.
            **kwargs: Graph parameters (name, type, config, etc.).

        Returns:
            Created graph model with ID or None on error.
        """
        try:
            graph_obj = graph_model.Graph(**kwargs)
            db.add(graph_obj)
            await db.flush()
            logger.info("Graph created: id=%s, name=%s", graph_obj.id, graph_obj.name)
            return cast(graph_model.Graph | None, graph_obj)
        except SQLAlchemyError as e:
            logger.error("Error creating graph: %s", e, exc_info=True)
            raise

    async def update(
        self, id: UUID, db: AsyncSession, **kwargs: Any
    ) -> graph_model.Graph | None:
        """Update graph data.

        The initial lookup refuses both relationships, and the ``refresh`` after
        the flush keeps them refused: ``Session.refresh`` re-applies the loader
        options recorded on the instance's state, so the refresh reloads the
        modified columns and the write path never hydrates the graph's
        aggregates. Update cascades do not load an unloaded collection, so the
        unit of work is unaffected.

        Args:
            id: Graph identifier (UUID).
            db: Async database session.
            **kwargs: Fields to update.

        Returns:
            Updated graph model or None if not found.
        """
        try:
            result = await db.execute(
                select(graph_model.Graph)
                .where(graph_model.Graph.id == id)
                .options(*_metadata_only())
            )
            graph_obj = result.scalar_one_or_none()
            if not graph_obj:
                logger.warning("Graph not found for update: id=%s", id)
                return None
            for key, value in kwargs.items():
                if hasattr(graph_obj, key):
                    setattr(graph_obj, key, value)
            await db.flush()
            await db.refresh(graph_obj)
            logger.info("Graph updated: id=%s", id)
            return cast(graph_model.Graph | None, graph_obj)
        except SQLAlchemyError as e:
            logger.error("Error updating graph id=%s: %s", id, e)
            raise

    async def delete(self, id: UUID, db: AsyncSession) -> bool:
        """Delete graph.

        The lookup refuses both relationships like every other read here. The
        delete-orphan cascade is unaffected: during the flush the unit of work
        performs its own collection load (with the ``NO_RAISE`` history flag), so
        exactly this graph's aggregate rows are deleted and a sibling graph's
        rows are untouched. The cascade itself is not modified.

        Args:
            id: Graph identifier (UUID).
            db: Async database session.

        Returns:
            True if deletion successful, False if graph not found.
        """
        try:
            result = await db.execute(
                select(graph_model.Graph)
                .where(graph_model.Graph.id == id)
                .options(*_metadata_only())
            )
            graph_obj = result.scalar_one_or_none()
            if not graph_obj:
                logger.warning("Graph not found for deletion: id=%s", id)
                return False
            await db.delete(graph_obj)
            await db.flush()
            logger.info("Graph deleted: id=%s", id)
            return True
        except SQLAlchemyError as e:
            logger.error("Error deleting graph id=%s: %s", id, e)
            raise

    async def get_all(
        self, db: AsyncSession, limit: int | None = None, skip: int = 0
    ) -> list[graph_model.Graph]:
        """Get graphs, optionally bounded.

        Args:
            db: Async database session.
            limit: Optional maximum number of rows; ``None`` returns all.
            skip: Number of rows to skip (offset).

        Both relationships are refused; callers read scalar metadata only (see
        ``_metadata_only``).

        Returns:
            List of graphs.
        """
        try:
            query = select(graph_model.Graph).options(*_metadata_only())
            if limit is not None:
                query = query.offset(skip).limit(limit)
            result = await db.execute(query)
            graphs = list(result.scalars().all())
            logger.info("Graphs list retrieved, count: %s", len(graphs))
            return graphs
        except SQLAlchemyError as e:
            logger.error("Error getting graphs list: %s", e)
            raise

    async def get_by_name_and_dashboard(
        self, name: str, dashboard_id: UUID, db: AsyncSession
    ) -> graph_model.Graph | None:
        """Get graph by name and dashboard ID.

        Both relationships are refused; callers read scalar metadata only (see
        ``_metadata_only``).

        Args:
            name: Graph name.
            dashboard_id: Dashboard identifier.
            db: Async database session.

        Returns:
            Graph model or None if not found.
        """
        try:
            result = await db.execute(
                select(graph_model.Graph)
                .where(
                    graph_model.Graph.name == name,
                    graph_model.Graph.dashboard_id == dashboard_id,
                )
                .options(*_metadata_only())
            )
            graph = result.scalar_one_or_none()
            if graph:
                logger.info(
                    "Graph found by name and dashboard: name=%s, dashboard_id=%s",
                    name,
                    dashboard_id,
                )
            else:
                logger.warning(
                    "Graph not found by name and dashboard: name=%s, dashboard_id=%s",
                    name,
                    dashboard_id,
                )
            return cast(graph_model.Graph | None, graph)
        except SQLAlchemyError as e:
            logger.error("Error getting graph by name and dashboard: %s", e)
            raise

    async def count_by_dashboard_id(
        self, dashboard_id: UUID, db: AsyncSession
    ) -> int:
        """Return the number of graphs stored for one dashboard.

        A single ``COUNT(*)`` over ``graphs``, used by the chart-count ceiling at
        the creation seams. It is a column-only aggregate, so it never hydrates a
        graph entity or any relationship.

        Args:
            dashboard_id: Dashboard identifier.
            db: Async database session.

        Returns:
            int: The number of stored graphs owned by the dashboard.
        """
        try:
            result = await db.execute(
                select(func.count())
                .select_from(graph_model.Graph)
                .where(graph_model.Graph.dashboard_id == dashboard_id)
            )
            return int(result.scalar_one())
        except SQLAlchemyError as e:
            logger.error(
                "Error counting graphs dashboard_id=%s: %s", dashboard_id, e
            )
            raise
