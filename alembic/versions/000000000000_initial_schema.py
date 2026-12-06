"""Consolidated initial schema - single baseline for the HEAD schema.

Revision ID: 000000000000
Revises: (base)
Create Date: 2026-10-25 12:00:00.000000

This is the sole base revision of the Alembic chain (``down_revision = None``).
Its own object set is fixed: 6 enum types, 12 tables, every baseline index
(including the GIN index and the unique expression index), the
``update_updated_at_column()`` trigger function and its 4 triggers. The later
revisions are additive and each states the object it contributes, so the HEAD
schema is this baseline plus its successors - rendered and counted by
``alembic upgrade head --sql`` (currently 14 application tables and 9
PostgreSQL enum types at HEAD, not 12 and 6). The index total is deliberately
not restated here, because it changes with every index revision.

The historical 12-step chain has been collapsed into this file. The
``processing_status`` enum carries its final value set and order
(``started, queued, uploaded, processing, completed, failed``); the
``users_email_length_check`` CHECK constraint and the
``idx_dashboard_filters_dashboard_id`` index are deliberately absent; and the
historical ``d4e5f6a7b8c9`` dims data rewrite is omitted, because a fresh
database has no ``aggregated_data`` rows to migrate.

Revision id ``000000000004`` is deliberately unused. It is reserved for an
unmerged candidate revision; the cascade revision that would otherwise have
taken it was renumbered to ``000000000005`` in commit ``9e4d5690`` so the
reservation stays free. It must never be minted.

"""

from collections.abc import Sequence

from sqlalchemy.dialects.postgresql import ENUM

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "000000000000"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create the complete HEAD schema from scratch."""
    # Create enum types using Alembic's proper API (idempotent with checkfirst).
    # The processing_status value order is significant and must be preserved.
    user_role_enum = ENUM("admin", "editor", "viewer", name="user_role")
    user_role_enum.create(op.get_bind(), checkfirst=True)

    dashboard_permission_enum = ENUM(
        "view", "edit", "admin", name="dashboard_permission_level"
    )
    dashboard_permission_enum.create(op.get_bind(), checkfirst=True)

    graph_type_enum = ENUM("bar", "line", "pie", "table", name="graph_type")
    graph_type_enum.create(op.get_bind(), checkfirst=True)

    filter_type_enum = ENUM(
        "select", "multiselect", "range", "date", name="filter_type"
    )
    filter_type_enum.create(op.get_bind(), checkfirst=True)

    processing_status_enum = ENUM(
        "started",
        "queued",
        "uploaded",
        "processing",
        "completed",
        "failed",
        name="processing_status",
    )
    processing_status_enum.create(op.get_bind(), checkfirst=True)

    registration_status_enum = ENUM(
        "pending", "approved", "rejected", name="registration_status"
    )
    registration_status_enum.create(op.get_bind(), checkfirst=True)

    # Create users table
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS users (
            id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
            email VARCHAR(255) NOT NULL,
            password_hash VARCHAR(255) NOT NULL,
            role user_role NOT NULL DEFAULT 'viewer'::user_role,
            is_active BOOLEAN NOT NULL DEFAULT TRUE,
            force_password_change BOOLEAN NOT NULL DEFAULT FALSE,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
        )
        """
    )
    op.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_users_email ON users (email)")
    op.execute("CREATE INDEX IF NOT EXISTS idx_users_role ON users (role)")

    # Create layouts table
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS layouts (
            id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
            name VARCHAR(255) NOT NULL,
            definition JSONB NOT NULL,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
        )
        """
    )
    op.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_layouts_name ON layouts (name)")

    # Create dashboards table
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS dashboards (
            id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
            name VARCHAR(255) NOT NULL,
            description TEXT,
            config JSONB,
            layout_id UUID REFERENCES layouts(id) ON DELETE SET NULL,
            created_by UUID REFERENCES users(id) ON DELETE SET NULL,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
        )
        """
    )
    op.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS idx_dashboards_name ON dashboards (name)"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_dashboards_layout_id ON dashboards (layout_id)"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_dashboards_created_by ON dashboards (created_by)"
    )

    # Create graphs table
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS graphs (
            id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
            dashboard_id UUID NOT NULL REFERENCES dashboards(id) ON DELETE CASCADE,
            name VARCHAR(255) NOT NULL,
            type graph_type NOT NULL,
            config JSONB NOT NULL,
            dimensions JSONB NOT NULL,
            metrics JSONB NOT NULL,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now()
        )
        """
    )
    op.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS idx_graphs_dashboard_name ON graphs (dashboard_id, name)"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_graphs_dashboard ON graphs (dashboard_id)"
    )

    # Create filters table
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS filters (
            id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
            name VARCHAR(255) NOT NULL,
            type filter_type NOT NULL,
            config JSONB NOT NULL,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now()
        )
        """
    )
    op.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_filters_name ON filters (name)")

    # Create dashboard_access table
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS dashboard_access (
            user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            dashboard_id UUID NOT NULL REFERENCES dashboards(id) ON DELETE CASCADE,
            permission dashboard_permission_level NOT NULL DEFAULT 'view'::dashboard_permission_level,
            PRIMARY KEY (user_id, dashboard_id)
        )
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_dashboard_access_user ON dashboard_access (user_id)"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_dashboard_access_dashboard ON dashboard_access (dashboard_id)"
    )

    # Create dashboard_filters table (many-to-many)
    # Primary key on (dashboard_id, filter_id) creates unique index dashboard_filters_pkey
    # No additional index needed - PK index already covers all queries
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS dashboard_filters (
            dashboard_id UUID NOT NULL REFERENCES dashboards(id) ON DELETE CASCADE,
            filter_id UUID NOT NULL REFERENCES filters(id) ON DELETE CASCADE,
            PRIMARY KEY (dashboard_id, filter_id)
        )
        """
    )

    # Create processing_configs table
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS processing_configs (
            dashboard_id UUID PRIMARY KEY REFERENCES dashboards(id) ON DELETE CASCADE,
            settings JSONB NOT NULL,
            updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
        )
        """
    )

    # Create aggregated_data table with BIGSERIAL
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS aggregated_data (
            id BIGSERIAL PRIMARY KEY,
            dashboard_id UUID NOT NULL REFERENCES dashboards(id) ON DELETE CASCADE,
            graph_id UUID NOT NULL REFERENCES graphs(id) ON DELETE CASCADE,
            dims JSONB NOT NULL,
            metrics JSONB NOT NULL
        )
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_aggregated_data_dashboard_id ON aggregated_data (dashboard_id)"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_aggregated_data_graph_id ON aggregated_data (graph_id)"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_aggregated_data_dashboard_graph ON aggregated_data (dashboard_id, graph_id)"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_aggregated_data_dims_gin ON aggregated_data USING GIN (dims)"
    )
    op.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS uq_aggregated_data_dashboard_graph_dims ON aggregated_data (dashboard_id, graph_id, (dims::text))"
    )

    # Create processing_logs table
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS processing_logs (
            id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
            dashboard_id UUID REFERENCES dashboards(id) ON DELETE SET NULL,
            status processing_status NOT NULL,
            message VARCHAR(1000),
            started_at TIMESTAMPTZ,
            finished_at TIMESTAMPTZ,
            error_code VARCHAR(50),
            detail VARCHAR(1000)
        )
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_processing_logs_dashboard_id ON processing_logs (dashboard_id)"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_processing_logs_status_finished_at ON processing_logs (status, finished_at)"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_processing_logs_status_started_at ON processing_logs (status, started_at)"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_processing_logs_started_at ON processing_logs (started_at)"
    )

    # Create registration_requests table
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS registration_requests (
            id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
            email VARCHAR(255) NOT NULL UNIQUE,
            status registration_status NOT NULL DEFAULT 'pending'::registration_status,
            requested_by_ip INET,
            reviewed_by UUID REFERENCES users(id) ON DELETE SET NULL,
            reviewed_at TIMESTAMPTZ,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now()
        )
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_registration_requests_reviewed_by ON registration_requests (reviewed_by)"
    )

    # Create dashboard_filter_values table
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS dashboard_filter_values (
            id BIGSERIAL PRIMARY KEY,
            dashboard_id UUID NOT NULL REFERENCES dashboards(id) ON DELETE CASCADE,
            filter_name VARCHAR(255) NOT NULL,
            filter_value VARCHAR(1024) NOT NULL
        )
        """
    )
    op.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS uq_dashboard_filter_values ON dashboard_filter_values (dashboard_id, filter_name, filter_value)"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_dashboard_filter_values_lookup ON dashboard_filter_values (dashboard_id, filter_name)"
    )

    # Create trigger function for updated_at
    op.execute(
        """
        CREATE OR REPLACE FUNCTION update_updated_at_column()
        RETURNS TRIGGER AS $$
        BEGIN
            NEW.updated_at = NOW();
            RETURN NEW;
        END;
        $$ LANGUAGE plpgsql;
        """
    )

    # Create triggers for tables with an updated_at column
    op.execute("DROP TRIGGER IF EXISTS update_dashboards_updated_at ON dashboards")
    op.execute(
        """
        DO $$ BEGIN
            IF NOT EXISTS (
                SELECT 1 FROM pg_trigger WHERE tgname = 'update_dashboards_updated_at'
            ) THEN
                CREATE TRIGGER update_dashboards_updated_at
                BEFORE UPDATE ON dashboards
                FOR EACH ROW EXECUTE FUNCTION update_updated_at_column();
            END IF;
        END $$;
        """
    )

    op.execute(
        "DROP TRIGGER IF EXISTS update_processing_configs_updated_at ON processing_configs"
    )
    op.execute(
        """
        DO $$ BEGIN
            IF NOT EXISTS (
                SELECT 1 FROM pg_trigger WHERE tgname = 'update_processing_configs_updated_at'
            ) THEN
                CREATE TRIGGER update_processing_configs_updated_at
                BEFORE UPDATE ON processing_configs
                FOR EACH ROW EXECUTE FUNCTION update_updated_at_column();
            END IF;
        END $$;
        """
    )

    op.execute("DROP TRIGGER IF EXISTS update_layouts_updated_at ON layouts")
    op.execute(
        """
        DO $$ BEGIN
            IF NOT EXISTS (
                SELECT 1 FROM pg_trigger WHERE tgname = 'update_layouts_updated_at'
            ) THEN
                CREATE TRIGGER update_layouts_updated_at
                BEFORE UPDATE ON layouts
                FOR EACH ROW EXECUTE FUNCTION update_updated_at_column();
            END IF;
        END $$;
        """
    )

    op.execute("DROP TRIGGER IF EXISTS update_users_updated_at ON users")
    op.execute(
        """
        DO $$ BEGIN
            IF NOT EXISTS (
                SELECT 1 FROM pg_trigger WHERE tgname = 'update_users_updated_at'
            ) THEN
                CREATE TRIGGER update_users_updated_at
                BEFORE UPDATE ON users
                FOR EACH ROW EXECUTE FUNCTION update_updated_at_column();
            END IF;
        END $$;
        """
    )


def downgrade() -> None:
    """Drop all triggers, indexes, tables, and enum types in reverse order."""
    # Drop triggers (must be dropped before the trigger function)
    op.execute("DROP TRIGGER IF EXISTS update_dashboards_updated_at ON dashboards")
    op.execute(
        "DROP TRIGGER IF EXISTS update_processing_configs_updated_at ON processing_configs"
    )
    op.execute("DROP TRIGGER IF EXISTS update_layouts_updated_at ON layouts")
    op.execute("DROP TRIGGER IF EXISTS update_users_updated_at ON users")

    # Drop trigger function
    op.execute("DROP FUNCTION IF EXISTS update_updated_at_column()")

    # Drop FK indexes (must be dropped before their tables)
    op.execute("DROP INDEX IF EXISTS idx_dashboards_layout_id")
    op.execute("DROP INDEX IF EXISTS idx_dashboards_created_by")
    op.execute("DROP INDEX IF EXISTS idx_registration_requests_reviewed_by")

    # Drop tables in reverse dependency order (respecting foreign keys)
    op.execute("DROP TABLE IF EXISTS dashboard_filter_values CASCADE")
    op.execute("DROP TABLE IF EXISTS dashboard_access CASCADE")
    op.execute("DROP TABLE IF EXISTS dashboard_filters CASCADE")
    op.execute("DROP TABLE IF EXISTS filters CASCADE")
    op.execute("DROP TABLE IF EXISTS graphs CASCADE")
    op.execute("DROP TABLE IF EXISTS aggregated_data CASCADE")
    op.execute("DROP TABLE IF EXISTS processing_configs CASCADE")
    op.execute("DROP TABLE IF EXISTS processing_logs CASCADE")
    op.execute("DROP TABLE IF EXISTS registration_requests CASCADE")
    op.execute("DROP TABLE IF EXISTS dashboards CASCADE")
    op.execute("DROP TABLE IF EXISTS layouts CASCADE")
    op.execute("DROP TABLE IF EXISTS users CASCADE")

    # Drop enum types using Alembic's proper API (idempotent with checkfirst)
    user_role_enum = ENUM(name="user_role")
    user_role_enum.drop(op.get_bind(), checkfirst=True)

    dashboard_permission_enum = ENUM(name="dashboard_permission_level")
    dashboard_permission_enum.drop(op.get_bind(), checkfirst=True)

    graph_type_enum = ENUM(name="graph_type")
    graph_type_enum.drop(op.get_bind(), checkfirst=True)

    filter_type_enum = ENUM(name="filter_type")
    filter_type_enum.drop(op.get_bind(), checkfirst=True)

    processing_status_enum = ENUM(name="processing_status")
    processing_status_enum.drop(op.get_bind(), checkfirst=True)

    registration_status_enum = ENUM(name="registration_status")
    registration_status_enum.drop(op.get_bind(), checkfirst=True)
