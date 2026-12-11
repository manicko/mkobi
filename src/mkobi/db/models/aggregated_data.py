from __future__ import annotations

"""Aggregated data model for dashboards."""

from typing import TYPE_CHECKING, Any
from uuid import UUID

from sqlalchemy import (
    BigInteger,
    ForeignKey,
    Index,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID as PG_UUID
from sqlalchemy.engine.interfaces import Dialect
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.types import TypeDecorator

from mkobi.db.base import Base

if TYPE_CHECKING:
    from mkobi.db.models.dashboard import Dashboard
    from mkobi.db.models.graphs import Graph


class JSONBType(TypeDecorator[dict[str, Any]]):
    """JSONB type for PostgreSQL, JSON for other databases."""

    impl = JSONB
    cache_ok = True

    def load_dialect_impl(self, dialect: Dialect):
        if dialect.name == "postgresql":
            return dialect.type_descriptor(JSONB())
        else:
            # For SQLite and other databases, use regular JSON
            from sqlalchemy import JSON

            return dialect.type_descriptor(JSON())


class AggregatedData(Base):
    """Aggregated data model for dashboards.

    Stores aggregated data for dashboard graphs.
    Each row represents one chart data point.
    """

    __tablename__ = "aggregated_data"
    __table_args__ = (
        Index("idx_aggregated_data_graph_id", "graph_id"),
        Index("idx_aggregated_data_dashboard_id", "dashboard_id"),
        Index("idx_aggregated_data_dashboard_graph", "dashboard_id", "graph_id"),
        Index("idx_aggregated_data_dims_gin", "dims", postgresql_using="gin"),
        # Managed audience access path: the trusted ``audience`` key rendered as a
        # SQL literal by ``DashboardQueryRepository._audience_key`` matches this
        # expression even under a generic prepared plan, while every client value
        # stays a bind parameter. Created by revision ``000000000003``.
        Index(
            "idx_aggregated_data_dashboard_graph_audience",
            "dashboard_id",
            "graph_id",
            text("(dims ->> 'audience'::text)"),
        ),
        # Managed period access path: the trusted ``date`` key rendered as a SQL
        # literal by ``DashboardQueryRepository._date_key`` matches this expression
        # even under a generic prepared plan, so the implied ISO-text period bounds
        # become an index condition. The stored date is ``date.isoformat()``, so a
        # text range is the exact chronological range. Created by revision
        # ``000000000009``; the typed cast ``(dims ->> 'date')::date`` is STABLE and
        # therefore not indexable.
        Index(
            "idx_aggregated_data_dashboard_graph_date",
            "dashboard_id",
            "graph_id",
            text("(dims ->> 'date'::text)"),
        ),
        # Managed audience-and-period access path (task 365, revision
        # ``000000000013``): the audience equality and the ISO-text period range
        # become one index condition, so the channel graph's 10x scope (313,760
        # rows of a 6.77 M-row table) is read by index instead of the whole-table
        # sequential scan the two single-predicate indexes each priced above a
        # sequential scan. Diagnosis: ``.ai/tmp/365/changes/D0-diagnosis.md``.
        Index(
            "idx_aggregated_data_dashboard_graph_audience_date",
            "dashboard_id",
            "graph_id",
            text("(dims ->> 'audience'::text)"),
            text("(dims ->> 'date'::text)"),
        ),
        # Unique index for UPSERT support (JSONB requires cast to text for uniqueness)
        Index(
            "uq_aggregated_data_dashboard_graph_dims",
            "dashboard_id",
            "graph_id",
            text("dims::text"),
            unique=True,
        ),
    )

    id: Mapped[int] = mapped_column(
        BigInteger,
        primary_key=True,
        autoincrement=True,
        nullable=False,
    )

    dashboard_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("dashboards.id", ondelete="CASCADE"),
        nullable=False,
    )

    graph_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("graphs.id", ondelete="CASCADE"),
        nullable=False,
    )

    dims: Mapped[dict[str, Any]] = mapped_column(
        JSONBType,
        nullable=False,
        default=dict,
    )

    metrics: Mapped[dict[str, Any]] = mapped_column(
        JSONBType,
        nullable=False,
        default=dict,
    )

    # Relationship with dashboard
    dashboard: Mapped[Dashboard] = relationship(
        "Dashboard",
        back_populates="aggregated_data",
        lazy="selectin",
    )

    # Relationship with graph
    graph: Mapped[Graph] = relationship(
        "Graph",
        back_populates="aggregated_data",
        lazy="selectin",
    )

    def __repr__(self) -> str:
        return (
            f"<AggregatedData id={self.id} "
            f"dashboard_id={self.dashboard_id} "
            f"graph_id={self.graph_id}>"
        )

    def __str__(self) -> str:
        return f"AggregatedData {self.id}"
