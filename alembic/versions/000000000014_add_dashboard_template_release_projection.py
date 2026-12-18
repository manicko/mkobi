"""Add the immutable template release projection and required dashboard reference.

The revision projects every validated release from the reviewed repository
registry into ``dashboard_template_releases`` (deterministic UUIDv5 identity,
complete release digest and validated definition snapshot), installs the
trigger guards that admit rows only under the transaction-local migration
authority, and adds ``dashboards.template_release_id`` as a required foreign key
with ``ON DELETE RESTRICT``.

The online upgrade runs the fail-closed cutover preflight before any DDL or DML:
an empty database is allowed, exactly one retained dashboard is allowed only
when its exact UUID is supplied out of band through the Alembic ``-x`` argument
``attested_dashboard_id``, and pending/unverifiable Generic work refuses. Only
the exactly attested row is deleted; no globals are touched and no backfill or
compatibility route exists. Offline ``--sql`` is a review rendering only and
skips the preflight.

The downgrade refuses while any dashboard row exists; the previous schema can
represent rows, but dropping the authoritative release reference is lossy.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any
from uuid import UUID

from sqlalchemy import text

from alembic import context, op
from mkobi.db import (
    template_cutover_preflight as preflight,
    template_release_projection as projection,
)

revision: str = "000000000014"
down_revision: str | None = "000000000013"
branch_labels: str | None = None
depends_on: str | None = None

_EXISTING_RELEASES = text(
    "SELECT id, package_key, schema_version, version, processor_key, "
    "processor_version, release_digest, definition "
    "FROM dashboard_template_releases "
    "WHERE id = :id OR release_digest = :release_digest "
    "OR (package_key = :package_key AND version = :version)"
)
_SET_AUTHORITY = text("SELECT set_config(:setting, :value, true)")


def upgrade() -> None:
    """Install the release projection and the required dashboard reference."""
    if context.is_offline_mode():
        _render_offline_upgrade()
        return
    bind: Any = op.get_bind()
    attestation = preflight.parse_attestation(context.get_x_argument())
    dashboard_to_delete = preflight.run_cutover_preflight(
        bind,
        attestation.identifier,
        supplied_value=attestation.supplied_value,
        malformed_reason=attestation.malformed_reason,
    )

    for statement in projection.RELEASE_TABLE_DDL:
        op.execute(statement)

    rows = projection.registered_release_rows()
    _set_authority(bind, projection.RELEASE_AUTHORITY_VALUE)
    try:
        _install_releases(bind, rows)
    finally:
        _set_authority(bind, "")

    if dashboard_to_delete is not None:
        deleted = bind.execute(
            text("DELETE FROM dashboards WHERE id = :id"),
            {"id": dashboard_to_delete},
        )
        if deleted.rowcount != 1:
            raise preflight.TemplateCutoverRefused(
                "Refusing template cutover: the attested dashboard "
                f"{dashboard_to_delete} was not the single deleted row "
                f"(rowcount={deleted.rowcount}); the transaction rolls back"
            )

    for statement in projection.DASHBOARD_RELEASE_DDL:
        op.execute(statement)


def downgrade() -> None:
    """Drop the projection only when no dashboard row would lose its release."""
    if context.is_offline_mode():
        for statement in projection.RELEASE_TABLE_DROP_DDL:
            op.execute(statement)
        return
    bind: Any = op.get_bind()
    bind.execute(
        text(
            "LOCK TABLE dashboards, dashboard_template_releases "
            "IN ACCESS EXCLUSIVE MODE"
        )
    )
    dashboard_count = int(
        bind.execute(text("SELECT count(*) FROM dashboards")).scalar_one()
    )
    if dashboard_count:
        raise preflight.IncompatibleDowngradeRefused(
            "Refusing to downgrade 000000000014 to 000000000013: "
            f"dashboards holds {dashboard_count} row(s) whose authoritative "
            "template release would be dropped; restore from a verified backup "
            "for a cutover rollback, or downgrade an empty schema rehearsal"
        )
    for statement in projection.RELEASE_TABLE_DROP_DDL:
        op.execute(statement)


def _render_offline_upgrade() -> None:
    """Render the DDL and release literals; offline output is not a deploy path."""
    for statement in projection.RELEASE_TABLE_DDL:
        op.execute(statement)
    op.execute(
        _SET_AUTHORITY.bindparams(
            setting=projection.RELEASE_AUTHORITY_SETTING,
            value=projection.RELEASE_AUTHORITY_VALUE,
        )
    )
    for row in projection.registered_release_rows():
        op.execute(projection.release_insert_sql(row))
    op.execute(
        _SET_AUTHORITY.bindparams(
            setting=projection.RELEASE_AUTHORITY_SETTING, value=""
        )
    )
    for statement in projection.DASHBOARD_RELEASE_DDL:
        op.execute(statement)


def _set_authority(bind: Any, value: str) -> None:
    bind.execute(
        _SET_AUTHORITY,
        {
            "setting": projection.RELEASE_AUTHORITY_SETTING,
            "value": value,
        },
    )


def _install_releases(bind: Any, rows: Sequence[Mapping[str, Any]]) -> None:
    """Insert each registered release or prove an identical row already exists."""
    for row in rows:
        existing_rows = bind.execute(
            _EXISTING_RELEASES,
            {
                "id": row["id"],
                "release_digest": row["release_digest"],
                "package_key": row["package_key"],
                "version": row["version"],
            },
        ).all()
        if not existing_rows:
            op.execute(projection.release_insert_sql(dict(row)))
            continue
        if len(existing_rows) > 1:
            raise preflight.IncompatibleReleaseProjection(
                "Refusing release projection: multiple rows match "
                f"({row['package_key']!r}, {row['version']!r}, "
                f"digest={row['release_digest']!r})"
            )
        existing = existing_rows[0]
        conflicts = [
            field
            for index, field in enumerate(projection.RELEASE_ROW_FIELDS)
            if _normalise(existing[index]) != _normalise(row[field])
        ]
        if conflicts:
            raise preflight.IncompatibleReleaseProjection(
                "Refusing release projection: installed row for "
                f"({row['package_key']!r}, {row['version']!r}) conflicts with "
                f"the registered release on {', '.join(conflicts)}"
            )


def _normalise(value: Any) -> Any:
    if isinstance(value, UUID):
        return str(value)
    return value
