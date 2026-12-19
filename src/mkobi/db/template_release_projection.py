"""Shared projection of validated package releases and their database guards.

The versioned migration is the only writer of ``dashboard_template_releases``.
This leaf forms one deterministic row per registered release and carries the DDL
that installs the immutable projection; future release revisions reuse the same
row builder and guard statements without duplicating them.
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from typing import Any

from mkobi.dashboard_packages.registry import load_package_release, trusted_packages
from mkobi.dashboard_packages.release import (
    ValidatedDashboardPackage,
    validated_release_identifier,
)

RELEASE_TABLE = "dashboard_template_releases"

CREATE_TABLE_SQL = """
CREATE TABLE dashboard_template_releases (
    id UUID PRIMARY KEY,
    package_key VARCHAR(255) NOT NULL,
    schema_version INTEGER NOT NULL,
    version VARCHAR(64) NOT NULL,
    processor_key VARCHAR(255) NOT NULL,
    processor_version INTEGER NOT NULL,
    release_digest VARCHAR(64) NOT NULL,
    definition JSONB NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT uq_dashboard_template_releases_digest UNIQUE (release_digest),
    CONSTRAINT uq_dashboard_template_releases_package_version
        UNIQUE (package_key, version)
)
"""

CREATE_GUARD_FUNCTION_SQL = """
CREATE OR REPLACE FUNCTION mkobi_dashboard_template_release_guard() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE
    relation_owner oid;
BEGIN
    IF TG_OP = 'INSERT' THEN
        SELECT rel.relowner INTO relation_owner
        FROM pg_class rel
        WHERE rel.oid = TG_RELID;
        IF relation_owner IS NULL
           OR NOT pg_has_role(current_user, relation_owner, 'MEMBER') THEN
            RAISE EXCEPTION
                'dashboard_template_releases rows are admitted only by the versioned migration authority'
                USING ERRCODE = '42501';
        END IF;
        RETURN NEW;
    END IF;
    RAISE EXCEPTION 'dashboard_template_releases rows are immutable'
        USING ERRCODE = '42501';
END;
$$
"""

DROP_GUARD_TRIGGER_SQL = """
DROP TRIGGER IF EXISTS trg_dashboard_template_release_guard
    ON dashboard_template_releases
"""

CREATE_GUARD_TRIGGER_SQL = """
CREATE TRIGGER trg_dashboard_template_release_guard
BEFORE INSERT OR UPDATE OR DELETE ON dashboard_template_releases
FOR EACH ROW EXECUTE FUNCTION mkobi_dashboard_template_release_guard()
"""

CREATE_NO_TRUNCATE_FUNCTION_SQL = """
CREATE OR REPLACE FUNCTION mkobi_dashboard_template_release_no_truncate()
RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'dashboard_template_releases rows are immutable'
        USING ERRCODE = '42501';
END;
$$
"""

DROP_NO_TRUNCATE_TRIGGER_SQL = """
DROP TRIGGER IF EXISTS trg_dashboard_template_release_no_truncate
    ON dashboard_template_releases
"""

CREATE_NO_TRUNCATE_TRIGGER_SQL = """
CREATE TRIGGER trg_dashboard_template_release_no_truncate
BEFORE TRUNCATE ON dashboard_template_releases
FOR EACH STATEMENT EXECUTE FUNCTION mkobi_dashboard_template_release_no_truncate()
"""

#: Statements that install the release table and its immutability guards.
RELEASE_TABLE_DDL: tuple[str, ...] = (
    CREATE_TABLE_SQL,
    CREATE_GUARD_FUNCTION_SQL,
    DROP_GUARD_TRIGGER_SQL,
    CREATE_GUARD_TRIGGER_SQL,
    CREATE_NO_TRUNCATE_FUNCTION_SQL,
    DROP_NO_TRUNCATE_TRIGGER_SQL,
    CREATE_NO_TRUNCATE_TRIGGER_SQL,
)

#: Statements that attach the required release reference to ``dashboards``.
DASHBOARD_RELEASE_DDL: tuple[str, ...] = (
    "ALTER TABLE dashboards ADD COLUMN template_release_id UUID",
    (
        "ALTER TABLE dashboards "
        "ADD CONSTRAINT fk_dashboards_template_release_id "
        "FOREIGN KEY (template_release_id) "
        "REFERENCES dashboard_template_releases(id) ON DELETE RESTRICT"
    ),
    "ALTER TABLE dashboards ALTER COLUMN template_release_id SET NOT NULL",
    (
        "CREATE INDEX idx_dashboards_template_release_id "
        "ON dashboards (template_release_id)"
    ),
)

#: Reverse-order statements used by offline downgrade rendering and online drop.
RELEASE_TABLE_DROP_DDL: tuple[str, ...] = (
    "DROP TRIGGER IF EXISTS trg_dashboard_template_release_guard "
    "ON dashboard_template_releases",
    "DROP TRIGGER IF EXISTS trg_dashboard_template_release_no_truncate "
    "ON dashboard_template_releases",
    "DROP FUNCTION IF EXISTS mkobi_dashboard_template_release_guard()",
    "DROP FUNCTION IF EXISTS mkobi_dashboard_template_release_no_truncate()",
    "DROP INDEX IF EXISTS idx_dashboards_template_release_id",
    "ALTER TABLE dashboards DROP CONSTRAINT IF EXISTS "
    "fk_dashboards_template_release_id",
    "ALTER TABLE dashboards DROP COLUMN IF EXISTS template_release_id",
    "DROP TABLE IF EXISTS dashboard_template_releases",
)

#: The immutable columns a projection must agree on before an identical row is
#: treated as already installed.
RELEASE_ROW_FIELDS: tuple[str, ...] = (
    "id",
    "package_key",
    "schema_version",
    "version",
    "processor_key",
    "processor_version",
    "release_digest",
    "definition",
)


def release_row_for(release: ValidatedDashboardPackage) -> dict[str, Any]:
    """Project one admitted package release into its immutable database row."""
    return {
        "id": validated_release_identifier(release),
        "package_key": release.manifest.key,
        "schema_version": release.manifest.schema_version,
        "version": release.manifest.version,
        "processor_key": release.processor_key,
        "processor_version": release.processor_version,
        "release_digest": release.digest,
        "definition": release.definition.model_dump(mode="json"),
    }


def registered_release_rows() -> list[dict[str, Any]]:
    """Return every validated registered release in registration order.

    Environment scope is runtime selection policy and never filters the
    repository projection, so every tier installs the same catalog. This live
    resolver is for future forward admissions; revision 000000000014 projects
    its own frozen snapshot and must not call it.
    """
    return [release_row_for(load_package_release(key)) for key in trusted_packages()]


def _sql_string(value: str) -> str:
    """Quote one trusted literal for the offline-renderable migration SQL."""
    return "'" + value.replace("'", "''") + "'"


def _json_literal(value: Any) -> str:
    text = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return _sql_string(text) + "::jsonb"


def release_insert_sql(row: dict[str, Any]) -> str:
    """Render the idempotent literal INSERT of one registered release row."""
    values: Sequence[str] = (
        _sql_string(str(row["id"])) + "::uuid",
        _sql_string(str(row["package_key"])),
        str(int(row["schema_version"])),
        _sql_string(str(row["version"])),
        _sql_string(str(row["processor_key"])),
        str(int(row["processor_version"])),
        _sql_string(str(row["release_digest"])),
        _json_literal(row["definition"]),
    )
    columns = ", ".join(RELEASE_ROW_FIELDS)
    statement = (
        f"INSERT INTO {RELEASE_TABLE} ({columns}) VALUES ({', '.join(values)}) "
        "ON CONFLICT DO NOTHING"
    )
    # ``op.execute(str)`` parses the statement through SQLAlchemy ``text()``,
    # which treats every unescaped colon as a bind parameter marker -- including
    # the colons inside the JSON literal. Escape them so the typed JSONB value
    # reaches PostgreSQL verbatim.
    return statement.replace(":", r"\:")
