"""Persist managed batch ownership independently of queue availability."""

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql as pg

from alembic import op

revision: str = "000000000002"
down_revision: str | None = "000000000001"
branch_labels: str | None = None
depends_on: str | None = None


def upgrade() -> None:
    """Add durable batches and fixed required members without changing legacy data."""
    op.create_table(
        "ingestion_batches",
        sa.Column("id", pg.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "dashboard_id",
            pg.UUID(as_uuid=True),
            sa.ForeignKey("dashboards.id", ondelete="SET NULL"),
        ),
        sa.Column(
            "uploader_id",
            pg.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
        ),
        sa.Column("context", pg.JSONB(), nullable=False),
        sa.Column("expected_members", sa.Integer(), nullable=False),
        sa.Column(
            "status",
            sa.Enum(
                "admitting",
                "queued",
                "preparing",
                "awaiting_confirmation",
                "publishing",
                "completed",
                "failed",
                "cancelled",
                "expired",
                name="ingestion_batch_status",
            ),
            nullable=False,
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("admission_deadline", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True)),
        sa.Column("generation", sa.Integer(), nullable=False),
        sa.Column("job_id", sa.String(100), nullable=False, unique=True),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("execution_token", pg.UUID(as_uuid=True)),
        sa.Column("lease_deadline", sa.DateTime(timezone=True)),
        sa.Column("incoming_dates", pg.JSONB(), nullable=False),
        sa.Column("warning_revision", sa.BigInteger()),
        sa.Column("confirmed_revision", sa.BigInteger()),
        sa.Column("result", pg.JSONB()),
        sa.Column("error", pg.JSONB()),
        sa.Column(
            "cleanup_status",
            sa.Enum(
                "pending",
                "running",
                "completed",
                "failed",
                name="ingestion_cleanup_status",
            ),
            nullable=False,
        ),
        sa.Column("cleanup_token", pg.UUID(as_uuid=True)),
        sa.Column("cleanup_deadline", sa.DateTime(timezone=True)),
        sa.Column("cleanup_error", pg.JSONB()),
        sa.CheckConstraint(
            "expected_members BETWEEN 1 AND 64", name="ck_ingestion_members_count"
        ),
        sa.CheckConstraint(
            "generation >= 1 AND attempts >= 0", name="ck_ingestion_generation_attempts"
        ),
        sa.CheckConstraint(
            "admission_deadline <= expires_at AND created_at < expires_at",
            name="ck_ingestion_deadlines",
        ),
        sa.CheckConstraint(
            "(execution_token IS NULL) = (lease_deadline IS NULL)",
            name="ck_ingestion_execution_pair",
        ),
        sa.CheckConstraint(
            "(cleanup_token IS NULL) = (cleanup_deadline IS NULL)",
            name="ck_ingestion_cleanup_pair",
        ),
        sa.CheckConstraint(
            "warning_revision IS NULL OR warning_revision >= 0",
            name="ck_ingestion_warning_revision",
        ),
        sa.CheckConstraint(
            "confirmed_revision IS NULL OR confirmed_revision >= 0",
            name="ck_ingestion_confirmed_revision",
        ),
    )
    op.create_index(
        "ix_ingestion_recovery",
        "ingestion_batches",
        ["status", "expires_at", "lease_deadline"],
    )
    op.create_index(
        "ix_ingestion_dashboard", "ingestion_batches", ["dashboard_id", "created_at"]
    )
    op.create_index(
        "ix_ingestion_cleanup",
        "ingestion_batches",
        ["cleanup_status", "cleanup_deadline"],
    )
    op.create_table(
        "ingestion_batch_members",
        sa.Column("id", pg.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "batch_id",
            pg.UUID(as_uuid=True),
            sa.ForeignKey("ingestion_batches.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("ordinal", sa.Integer(), nullable=False),
        sa.Column("filename", sa.String(255), nullable=False),
        sa.Column("original_reference", sa.String(255), nullable=False),
        sa.Column(
            "status",
            sa.Enum(
                "declared",
                "uploaded",
                "preparing",
                "prepared",
                "completed",
                "failed",
                name="ingestion_member_status",
            ),
            nullable=False,
        ),
        sa.Column("compressed_bytes", sa.BigInteger()),
        sa.Column("expanded_bytes", sa.BigInteger()),
        sa.Column("intermediate_bytes", sa.BigInteger()),
        sa.Column("preparation_generation", sa.Integer()),
        sa.Column("prepared_references", pg.JSONB(), nullable=False),
        sa.Column("retired_references", pg.JSONB(), nullable=False),
        sa.Column("counts", pg.JSONB()),
        sa.Column("error", pg.JSONB()),
        sa.UniqueConstraint("batch_id", "ordinal", name="uq_ingestion_member_order"),
        sa.UniqueConstraint(
            "batch_id", "original_reference", name="uq_ingestion_member_original"
        ),
        sa.CheckConstraint(
            "ordinal BETWEEN 0 AND 63", name="ck_ingestion_member_ordinal"
        ),
        sa.CheckConstraint(
            "compressed_bytes IS NULL OR compressed_bytes >= 0",
            name="ck_ingestion_compressed_bytes",
        ),
        sa.CheckConstraint(
            "expanded_bytes IS NULL OR expanded_bytes >= 0",
            name="ck_ingestion_expanded_bytes",
        ),
        sa.CheckConstraint(
            "intermediate_bytes IS NULL OR intermediate_bytes >= 0",
            name="ck_ingestion_intermediate_bytes",
        ),
        sa.CheckConstraint(
            "preparation_generation IS NULL OR preparation_generation >= 1",
            name="ck_ingestion_preparation_generation",
        ),
    )


def downgrade() -> None:
    """Remove only the new ownership schema after operational cleanup."""
    op.drop_table("ingestion_batch_members")
    op.drop_table("ingestion_batches")
    for name in (
        "ingestion_member_status",
        "ingestion_cleanup_status",
        "ingestion_batch_status",
    ):
        pg.ENUM(name=name).drop(op.get_bind(), checkfirst=True)
