"""Durable ownership, execution fences and historical batch results."""

from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column

from mkobi.db.base import Base
from mkobi.models.enums import (
    IngestionBatchStatus,
    IngestionCleanupStatus,
    IngestionMemberStatus,
)


class IngestionBatch(Base):
    """The database owns delivery intent and retained cleanup responsibility."""

    __tablename__ = "ingestion_batches"

    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True)
    dashboard_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("dashboards.id", ondelete="SET NULL")
    )
    uploader_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    context: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    accepted_execution_policy: Mapped[dict[str, Any] | None] = mapped_column(
        JSONB, nullable=True
    )
    expected_members: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[IngestionBatchStatus] = mapped_column(
        Enum(
            IngestionBatchStatus,
            name="ingestion_batch_status",
            values_callable=lambda e: [m.value for m in e],
        ),
        nullable=False,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    admission_deadline: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    generation: Mapped[int] = mapped_column(Integer, nullable=False)
    job_id: Mapped[str] = mapped_column(String(100), nullable=False, unique=True)
    attempts: Mapped[int] = mapped_column(Integer, nullable=False)
    execution_token: Mapped[UUID | None] = mapped_column(PG_UUID(as_uuid=True))
    lease_deadline: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    incoming_dates: Mapped[list[str]] = mapped_column(JSONB, nullable=False)
    warning_revision: Mapped[int | None] = mapped_column(BigInteger)
    confirmed_revision: Mapped[int | None] = mapped_column(BigInteger)
    overlap_report: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    confirmed_report_digest: Mapped[str | None] = mapped_column(String(64))
    result: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    error: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    cleanup_status: Mapped[IngestionCleanupStatus] = mapped_column(
        Enum(
            IngestionCleanupStatus,
            name="ingestion_cleanup_status",
            values_callable=lambda e: [m.value for m in e],
        ),
        nullable=False,
    )
    cleanup_token: Mapped[UUID | None] = mapped_column(PG_UUID(as_uuid=True))
    cleanup_deadline: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    cleanup_error: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    # Observational stage instants (plan 94 D2): nullable, forward-only and
    # written inside the CAS statements that already run. ``updated_at`` cannot
    # serve this purpose because every CAS and the lease heartbeat overwrite it.
    queued_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    preparation_started_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True)
    )
    preparation_completed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True)
    )
    finalizing_started_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True)
    )
    confirmation_started_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True)
    )
    cleanup_started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    cleanup_finished_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True)
    )

    __table_args__ = (
        CheckConstraint("expected_members >= 1", name="ck_ingestion_members_count"),
        CheckConstraint(
            "generation >= 1 AND attempts >= 0", name="ck_ingestion_generation_attempts"
        ),
        CheckConstraint(
            "admission_deadline <= expires_at AND created_at < expires_at",
            name="ck_ingestion_deadlines",
        ),
        CheckConstraint(
            "(execution_token IS NULL) = (lease_deadline IS NULL)",
            name="ck_ingestion_execution_pair",
        ),
        CheckConstraint(
            "(cleanup_token IS NULL) = (cleanup_deadline IS NULL)",
            name="ck_ingestion_cleanup_pair",
        ),
        CheckConstraint(
            "warning_revision IS NULL OR warning_revision >= 0",
            name="ck_ingestion_warning_revision",
        ),
        CheckConstraint(
            "confirmed_revision IS NULL OR confirmed_revision >= 0",
            name="ck_ingestion_confirmed_revision",
        ),
        Index("ix_ingestion_recovery", "status", "expires_at", "lease_deadline"),
        Index("ix_ingestion_dashboard", "dashboard_id", "created_at"),
        Index("ix_ingestion_cleanup", "cleanup_status", "cleanup_deadline"),
        Index("ix_ingestion_paging", "updated_at", "id"),
    )


class IngestionBatchMember(Base):
    """Fixed membership; only generation-owned preparation is replaceable."""

    __tablename__ = "ingestion_batch_members"

    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True)
    batch_id: Mapped[UUID] = mapped_column(
        ForeignKey("ingestion_batches.id", ondelete="CASCADE"), nullable=False
    )
    ordinal: Mapped[int] = mapped_column(Integer, nullable=False)
    filename: Mapped[str] = mapped_column(String(255), nullable=False)
    original_reference: Mapped[str] = mapped_column(String(255), nullable=False)
    status: Mapped[IngestionMemberStatus] = mapped_column(
        Enum(
            IngestionMemberStatus,
            name="ingestion_member_status",
            values_callable=lambda e: [m.value for m in e],
        ),
        nullable=False,
    )
    compressed_bytes: Mapped[int | None] = mapped_column(BigInteger)
    expanded_bytes: Mapped[int | None] = mapped_column(BigInteger)
    intermediate_bytes: Mapped[int | None] = mapped_column(BigInteger)
    preparation_generation: Mapped[int | None] = mapped_column(Integer)
    prepared_references: Mapped[list[str]] = mapped_column(JSONB, nullable=False)
    retired_references: Mapped[list[str]] = mapped_column(JSONB, nullable=False)
    counts: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    error: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    # Per-file stage instants (plan 94 D2): when this member entered PREPARING and
    # when it became PREPARED, both on the database clock. The member table
    # carried no timestamp at all before this revision.
    preparing_started_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True)
    )
    prepared_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    __table_args__ = (
        UniqueConstraint("batch_id", "ordinal", name="uq_ingestion_member_order"),
        UniqueConstraint(
            "batch_id", "original_reference", name="uq_ingestion_member_original"
        ),
        CheckConstraint("ordinal >= 0", name="ck_ingestion_member_ordinal"),
        CheckConstraint(
            "compressed_bytes IS NULL OR compressed_bytes >= 0",
            name="ck_ingestion_compressed_bytes",
        ),
        CheckConstraint(
            "expanded_bytes IS NULL OR expanded_bytes >= 0",
            name="ck_ingestion_expanded_bytes",
        ),
        CheckConstraint(
            "intermediate_bytes IS NULL OR intermediate_bytes >= 0",
            name="ck_ingestion_intermediate_bytes",
        ),
        CheckConstraint(
            "preparation_generation IS NULL OR preparation_generation >= 1",
            name="ck_ingestion_preparation_generation",
        ),
    )
