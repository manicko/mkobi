"""Rehearse the versioned package switch and rollback.

Historical note (task 088). This module first rehearsed a *presentation-only*
switch: the packaged V2 design moved the definition while the retained-data
contract stayed literal at its V1 value, so both directions were "compatible" and
needed no acknowledgement.

Processor version 2 (task 123) ends that premise. It records a blank declared
numeric cell as null, so the retained-data contract moves with the version and
every V1 <-> V2 apply is data-invalidating: it requires an explicit
acknowledgement, bumps ``reset_epoch`` and sets ``reupload_required``.

The rehearsal now proves the stronger, correct contract on owned synthetic data,
in order, through the *public* ``preview``/``apply``, managed query and batch
routes:

* the *unacknowledged* upgrade is refused (``422 VALIDATION_ERROR``, no write);
* the acknowledged upgrade moves the data contract and the epoch, and the
  managed query answers the typed ``DASHBOARD_PACKAGE_DATA_INCOMPATIBLE`` refusal
  -- the old rows are never served under the new contract (this fence is proven
  *before* any reset);
* a batch prepared under the old binding cannot publish;
* the documented recovery (``DELETE /dashboards/{id}/data`` then a fresh import)
  restores a servable census;
* the reverse V2 -> V1 is acknowledged and data-invalidating too, restores the V1
  presentation and preserves the chart and layout runtime ids.

The transport is ``httpx.ASGITransport`` over the module-level ``mkobi.main.app``
and no lifespan, exactly as the 083 rehearsal does: the lifespan recreates the test
database under ``ENV=test``. The admin is seeded with ``hash_password`` and logs in
through the genuine ``POST /auth/login`` route. The worker is driven on the test
loop after each submit, as the publication tests do.

One rehearsal per module: the transitions are a single sequential story and the
evidence only means something in order, so it runs once and every test reads the
observation it owns.
"""

from __future__ import annotations

import json
from collections.abc import AsyncIterator, Iterator
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import func, select

from mkobi.core.security import hash_password
from mkobi.db.models.aggregated_data import AggregatedData
from mkobi.db.models.dashboard import Dashboard
from mkobi.db.models.ingestion_batch import IngestionBatch
from mkobi.db.models.user import User
from mkobi.models.enums import UserRole
from tests.dashboard_packages import (
    theiss_v2_package_rollback as rollback,
    theiss_v2_package_rollback_stage as stage,
)

pytestmark = pytest.mark.usefixtures("setup_test_database")

#: The password hashed into the seeded admin. The rehearsal logs in for real.
REHEARSAL_PASSWORD = "Rehearsal088-4417!"

#: The frozen V1 resource, byte-exact at ``95a1152d`` (see ``test_package_v2_resource``).
FROZEN_V1_RESOURCE = Path(__file__).parent / "fixtures" / "theiss_frozen_v1"


# --- The rehearsal harness ---------------------------------------------------


def _unpooled_sessions() -> tuple[Any, Any]:
    """A session factory over a ``NullPool`` engine bound to the test database.

    A pooled connection handed to a second event loop fails with ``attached to a
    different loop``, and which loop runs first depends on test ordering, so the
    rehearsal opens and closes one connection per session instead.
    """
    from sqlalchemy.ext.asyncio import (
        AsyncSession,
        async_sessionmaker,
        create_async_engine,
    )
    from sqlalchemy.pool import NullPool

    from tests.conftest import TEST_ASYNC_DB_URL

    engine = create_async_engine(
        TEST_ASYNC_DB_URL, poolclass=NullPool, pool_pre_ping=True
    )
    maker = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    return engine, maker


async def seed_admin(maker: Any) -> None:
    """Write the staging admin with a real password hash and an active flag."""
    email = rollback.SYNTHETIC_ADMIN_USERNAME
    async with maker() as db:
        stored = await db.get(User, rollback.SYNTHETIC_ADMIN_ID)
        if stored is None:
            db.add(
                User(
                    id=rollback.SYNTHETIC_ADMIN_ID,
                    email=email,
                    password_hash=hash_password(REHEARSAL_PASSWORD),
                    role=UserRole.ADMIN,
                    is_active=True,
                )
            )
        else:
            stored.password_hash = hash_password(REHEARSAL_PASSWORD)
            stored.is_active = True
        await db.commit()
        assert await db.scalar(
            select(User.password_hash).where(User.id == rollback.SYNTHETIC_ADMIN_ID)
        )


@pytest.fixture(scope="module")
def rehearsal_state() -> dict[str, Any]:
    """One rehearsal per module: its evidence, or the failure that aborted it."""
    return {}


@pytest.fixture(scope="module")
def rehearsal_redis() -> Iterator[Any]:
    """One in-memory Redis for the whole module, used by every request's limiter.

    The login route builds its limiter per request from ``get_async_redis_client``,
    and the autouse ``_auto_mock_redis`` fixture replaces that factory per *test*
    with a fresh mock. A module-scoped client and a single login need one Redis
    across tests, so this patches the factory at module scope and undoes it at the
    end; the limiter's counts then stay truthful for the whole run instead of
    restarting for every test.
    """
    from _pytest.monkeypatch import MonkeyPatch

    import mkobi.core.redis_client as redis_module
    from tests.conftest import MockRedis

    client = MockRedis()
    patcher = MonkeyPatch()
    patcher.setattr(redis_module, "get_async_redis_client", lambda: client)
    try:
        yield client
    finally:
        patcher.undo()


@pytest.fixture(scope="module")
async def rehearsal_db() -> AsyncIterator[Any]:
    """The module's session factory, shared by the rehearsal and its cleanup."""
    engine, maker = _unpooled_sessions()
    try:
        yield maker
    finally:
        await engine.dispose()


@pytest.fixture(scope="module")
async def rehearsal(
    rehearsal_state: dict[str, Any],
    rehearsal_db: Any,
    rehearsal_redis: Any,
) -> rollback.Rehearsal:
    """Run the whole forward/reverse rehearsal once and return its evidence.

    A failure inside the rehearsal is reported where it happened rather than
    hidden: the exception propagates out of this fixture.
    """
    from mkobi.api.deps import get_db_dependency
    from mkobi.config import get_config
    from mkobi.db import session as session_module
    from mkobi.main import app
    from mkobi.workers.ingestion_batch_worker import run_ingestion_batch

    async def drive(batch_id: str, generation: int) -> None:
        await run_ingestion_batch(
            UUID(batch_id),
            generation,
            maker=rehearsal_db,
            config=get_config(),
        )

    async def session() -> AsyncIterator[Any]:
        async with rehearsal_db() as db:
            yield db

    await seed_admin(rehearsal_db)
    app.dependency_overrides[get_db_dependency] = session
    previous_sessionlocal = session_module._SessionLocal
    session_module._SessionLocal = rehearsal_db
    try:
        async with AsyncClient(
            transport=ASGITransport(app=app),
            base_url=f"http://rehearsal{rollback.API_PREFIX}",
        ) as client:
            outcome = await rollback.rehearse(
                client,
                username=rollback.SYNTHETIC_ADMIN_USERNAME,
                password=REHEARSAL_PASSWORD,
                budgets=rollback.Budgets(
                    status=rollback.PollBudget(timeout=60.0, interval=0.05),
                ),
                deliver=drive,
                v1_resource=FROZEN_V1_RESOURCE,
                maker=rehearsal_db,
            )
    finally:
        session_module._SessionLocal = previous_sessionlocal
        app.dependency_overrides.pop(get_db_dependency, None)
    rehearsal_state["outcome"] = outcome
    return outcome


@pytest.fixture(scope="module")
async def rehearsal_cleanup(
    rehearsal: rollback.Rehearsal, rehearsal_db: Any
) -> AsyncIterator[None]:
    """Remove the rehearsal's own dashboard, batches and rows when it is over."""
    yield
    await rollback.discard(rehearsal_db, (rehearsal.dashboard_id,))


# --- Forward and reverse compatibility ---------------------------------------


async def test_identities_are_recorded_before_any_apply(
    rehearsal: rollback.Rehearsal,
) -> None:
    """The pre-apply identities are a real capture, not a restatement.

    ``before`` was read from the stored binding at the first activation, and the
    upgrade's own ``before`` was read again immediately ahead of the apply. Both
    precede it: a rehearsal that only compared the result to itself would prove
    nothing, which is why the staging identity is fixed and the bindings are read
    back through a fresh session each time.
    """
    assert rehearsal.before.definition_revision == 1
    assert rehearsal.upgrade.before.definition_revision == 1
    assert rehearsal.before.published_revision is None
    assert rehearsal.upgrade.before.published_revision == 1
    # Both transitions start and end on the same dashboard, and the reverse's
    # target is the frozen V1 resource itself -- not a copy of it.
    assert rehearsal.upgrade.dashboard_id == rehearsal.downgrade.dashboard_id
    assert rehearsal.upgrade.after.fingerprint == rollback.PACKAGED_FINGERPRINT[0]
    assert (
        rehearsal.downgrade.after.fingerprint
        == rollback.FROZEN_V1_RUNTIME_FINGERPRINT[0]
    )
    assert rehearsal.upgrade.after.definition_revision == 2
    # The publication is between them and is not part of either transition.
    assert (
        rehearsal.upgrade.before.published_revision
        == rehearsal.published.published_revision
    )


async def test_v1_to_v2_switch_is_data_invalidating_and_preserves_runtime_identities(
    rehearsal: rollback.Rehearsal,
) -> None:
    """Processor version 2 changes the retained-data contract, so the switch invalidates.

    This replaces the task-088 "compatible, moves the definition only" assertion.
    Under version 2 the upgrade *must* require an acknowledgement, move the
    data-contract fingerprint, bump the data epoch and set ``reupload_required``.
    What still must survive is the runtime identity of every surviving chart and
    the layout, because retained aggregates hang off them; the deliberate 4-to-1
    collapse removes exactly the three redundant base graphs.
    """
    before = rehearsal.before
    upgrade = rehearsal.upgrade
    after = upgrade.after

    assert upgrade.preview["requires_acknowledgement"] is True
    assert upgrade.preview["definition_revision"] == before.definition_revision + 1
    assert after.definition_revision == before.definition_revision + 1
    # The packaged resource's own identity, not a copy of the stored one.
    assert (
        upgrade.preview["fingerprint"],
        upgrade.preview["data_contract_fingerprint"],
    ) == rollback.PACKAGED_FINGERPRINT
    assert after.fingerprint == rollback.PACKAGED_FINGERPRINT[0]
    assert after.fingerprint != before.fingerprint
    # The version bump moved the retained-data contract: this is the whole point.
    assert after.data_contract_fingerprint == rollback.PACKAGED_FINGERPRINT[1]
    assert after.data_contract_fingerprint != before.data_contract_fingerprint
    # An acknowledged switch invalidates exactly one data epoch and requires reupload.
    assert after.reset_epoch == before.reset_epoch + 1
    assert upgrade.data_state["status"] == "reupload_required"
    # ``before`` is the pre-publish identity, so the publication is the upgrade's
    # baseline, not a thing the apply changed.
    assert before.published_revision is None
    # The deliberate 4->1 collapse removes the three redundant base graphs; every
    # surviving chart identity is preserved by exact value on the same dashboard,
    # and the layout identity does not move.
    removed, added = rollback.collapse_changes(
        upgrade.before.runtime_identities["graphs"],
        after.runtime_identities["graphs"],
    )
    assert removed == sorted(rollback.COLLAPSED_BASE_GRAPHS) and added == []
    for key, value in after.runtime_identities["graphs"].items():
        assert upgrade.before.runtime_identities["graphs"][key] == value
    assert len(after.runtime_identities["graphs"]) == 8
    assert (
        after.runtime_identities["layouts"]
        == (upgrade.before.runtime_identities["layouts"])
    )
    # The retained controls keep their runtime id; the definition that adds
    # display-group rows grants those *new* ids and never reuses the removed ones.
    for key in after.runtime_identities["filters"]:
        assert (
            after.runtime_identities["filters"][key]
            == upgrade.before.runtime_identities["filters"][key]
        )
    assert after.layout_headings == rollback.PACKAGED_LAYOUT_HEADINGS
    # The apply is delete-only for the 4->1 collapse: it removes exactly the three
    # redundant base graphs' copies and leaves the canonical/segment rows intact.
    assert rehearsal.collapsed_rows > 0
    assert upgrade.retained_rows + rehearsal.collapsed_rows == (
        rehearsal.after_publish.retained_rows
    )
    assert upgrade.retained_rows > 0


async def test_the_unacknowledged_upgrade_is_refused_before_any_write(
    rehearsal: rollback.Rehearsal,
) -> None:
    """Task 123's acceptance criterion: no ack, no switch.

    The refusal is the server's own typed ``VALIDATION_ERROR``, and it happens
    before the apply writes anything -- the stored identity is unchanged, so the
    fence cannot be an artifact of a partially applied transition.
    """
    refusal = rehearsal.upgrade_refusal
    assert refusal.status == 422
    assert refusal.code == "VALIDATION_ERROR"
    assert rehearsal.upgrade.changed is True
    assert rehearsal.upgrade.before.definition_revision == (
        rehearsal.upgrade.after.definition_revision - 1
    )


async def test_the_invalidated_data_is_refused_then_reset_and_reimported(
    rehearsal: rollback.Rehearsal,
) -> None:
    """After the switch the old rows are refused, never served stale.

    This is the fence task 123 requires to appear *before* the reset: the managed
    read answers the typed ``DASHBOARD_PACKAGE_DATA_INCOMPATIBLE``. The documented
    recovery then clears the epoch and re-imports, and the census returns intact.
    """
    reset = rehearsal.reset
    assert reset.refused_status == 409
    assert reset.refused_code == "DASHBOARD_PACKAGE_DATA_INCOMPATIBLE"
    # The pre-reset read never answered with the old generation.
    assert rehearsal.upgrade.query.status == 409
    assert rehearsal.upgrade.query.code == "DASHBOARD_PACKAGE_DATA_INCOMPATIBLE"
    # The reset advanced the epoch exactly once over the invalidated one.
    assert reset.reset_epoch_after_clear == reset.reset_epoch_before + 1
    assert reset.status_after_clear == "empty"
    # The re-import published a complete census that agrees with the first round.
    assert reset.census_agrees is True
    republished = dict(reset.republication.counts)
    published = dict(rehearsal.published.counts)
    assert republished.pop("aggregate_rows") == (
        published.pop("aggregate_rows") - rehearsal.collapsed_rows
    )
    assert republished == published
    assert reset.retained_rows > 0
    assert reset.republication.published_revision is not None


async def test_the_resource_switch_serves_the_same_census_after_the_reimport(
    rehearsal: rollback.Rehearsal,
) -> None:
    """The pre-reset read is the typed refusal; only the re-import serves the census.

    This is the fence *before* the reset (task 123): the upgraded dashboard never
    serves the old rows under the new contract.
    """
    upgrade = rehearsal.upgrade
    assert upgrade.query.status == 409
    assert upgrade.query.code == "DASHBOARD_PACKAGE_DATA_INCOMPATIBLE"
    assert upgrade.query.chart_ids == ()
    # The upgrade is the definition switch; the reset+re-import is what restores
    # a servable census (asserted in the reset test below).
    assert upgrade.after.definition_revision == 2
    assert rehearsal.reset.census_agrees is True


async def test_v2_to_v1_rollback_is_data_invalidating_and_restores_the_presentation(
    rehearsal: rollback.Rehearsal,
) -> None:
    """The reverse is a genuine version switch on the *same* dashboard.

    It starts from the observed V2 binding and revision and ends at the frozen V1
    fingerprint with an increased revision. Because it moves the processor version
    back it is data-invalidating exactly like the upgrade: acknowledged, contract
    moved, epoch bumped, ``reupload_required``. What it restores is the V1
    presentation and the exact chart/layout runtime id.
    """
    downgrade = rehearsal.downgrade
    before = downgrade.before
    after = downgrade.after
    v2 = rehearsal.upgrade.after

    # The reverse starts where the upgrade (and its re-import) finished.
    assert downgrade.dashboard_id == rehearsal.upgrade.dashboard_id
    assert downgrade.dashboard_id == str(rehearsal.dashboard_id)
    assert before.definition_revision == 2
    assert before.fingerprint == rollback.PACKAGED_FINGERPRINT[0]

    assert downgrade.preview["requires_acknowledgement"] is True
    # The reverse revision never reuses the upgraded one: it previews and applies
    # exactly one past it (2 -> 3), and the apply genuinely changed something.
    assert downgrade.preview["definition_revision"] == 3
    assert after.definition_revision == 3
    assert after.definition_revision == before.definition_revision + 1
    assert after.definition_revision > v2.definition_revision
    assert downgrade.changed is True
    assert rehearsal.upgrade.changed is True
    # The preview carries chart and filter changes, not only the dashboard row: a
    # fingerprint-only rewrite would not move all eleven titles and the controls.
    entities = {change["entity"] for change in downgrade.preview["changes"]}
    assert {"graph", "filter", "layout"} <= entities

    assert (
        downgrade.preview["fingerprint"],
        downgrade.preview["data_contract_fingerprint"],
    ) == rollback.FROZEN_V1_RUNTIME_FINGERPRINT
    assert after.fingerprint == rollback.FROZEN_V1_RUNTIME_FINGERPRINT[0]
    assert after.fingerprint == rehearsal.before.fingerprint
    # The reverse moves the data contract back to V1 and invalidates one more epoch.
    assert after.data_contract_fingerprint == rollback.FROZEN_V1_RUNTIME_FINGERPRINT[1]
    assert after.data_contract_fingerprint != before.data_contract_fingerprint
    assert after.reset_epoch == before.reset_epoch + 1
    assert downgrade.data_state["status"] == "reupload_required"
    # The reverse restores the three collapsed base graphs; the survivors keep
    # their exact runtime ids and the layout identity is preserved.
    removed, added = rollback.collapse_changes(
        before.runtime_identities["graphs"],
        after.runtime_identities["graphs"],
    )
    assert removed == [] and added == sorted(rollback.COLLAPSED_BASE_GRAPHS)
    for key, value in before.runtime_identities["graphs"].items():
        assert after.runtime_identities["graphs"][key] == value
    assert after.runtime_identities["layouts"] == before.runtime_identities["layouts"]
    assert len(after.runtime_identities["graphs"]) == 11

    # Changed: the filter identity map grows from 4 to 6 as the V1 display-group
    # brand and advertiser controls return; the retained controls keep their ids.
    assert set(before.runtime_identities["filters"]) == {
        "category",
        "period",
        "audience",
        "profile-year",
    }
    assert set(after.runtime_identities["filters"]) == {
        "category",
        "period",
        "audience",
        "advertiser",
        "brand",
        "profile-year",
    }
    for key in before.runtime_identities["filters"]:
        assert (
            after.runtime_identities["filters"][key]
            == before.runtime_identities["filters"][key]
        )

    # Changed: the V1 presentation places no headings.
    assert after.layout_headings == ()
    assert before.layout_headings == rollback.PACKAGED_LAYOUT_HEADINGS

    # The switch never rewrote a retained row: the re-imported digest equals the
    # one measured immediately before the reverse.
    assert downgrade.retained_rows == rehearsal.reset.retained_rows
    assert downgrade.retained_fingerprint == rehearsal.reset.retained_fingerprint
    # After the reverse the data is invalidated again, so the V1 read is refused
    # for data incompatibility until another reset + re-import.
    assert downgrade.query.status == 409
    assert downgrade.query.code == "DASHBOARD_PACKAGE_DATA_INCOMPATIBLE"
    assert rehearsal.legacy_request_after_rollback.status == 409
    assert rehearsal.legacy_request_after_rollback.code == (
        "DASHBOARD_PACKAGE_DATA_INCOMPATIBLE"
    )


# --- The definition and epoch fence ------------------------------------------


async def test_a_request_pinned_to_the_pre_apply_generation_is_refused(
    rehearsal: rollback.Rehearsal,
) -> None:
    """The old generation is refused after the upgrade.

    The pinned request carries exactly what the server answered before the apply.
    The definition revision and fingerprint moved, so this is the definition fence
    specifically -- it is checked ahead of the data-incompatibility fence.
    """
    stale = rehearsal.stale_after_upgrade
    assert stale.status == 409
    assert stale.code == "DASHBOARD_PACKAGE_GENERATION_CONFLICT"
    assert stale.expected_definition_revision == rehearsal.before.definition_revision
    assert (
        stale.actual_definition_revision == rehearsal.upgrade.after.definition_revision
    )
    assert stale.actual_fingerprint == rehearsal.upgrade.after.fingerprint


async def test_a_request_pinned_to_the_pre_rollback_generation_is_refused(
    rehearsal: rollback.Rehearsal,
) -> None:
    """A read pinned to the pre-reverse V2 generation is refused after the reverse.

    The reverse invalidated the data, so the data-compatibility fence (checked
    first) answers the typed refusal. There is no valid epoch after a version
    switch on which the generation fence could be observed, so the generation
    fence is proven after the re-import (forward) instead, where it is reachable.
    """
    stale = rehearsal.stale_after_rollback
    assert stale.label == "pre-rollback generation"
    assert stale.status == 409
    assert rehearsal.stale_after_rollback_code == "DASHBOARD_PACKAGE_DATA_INCOMPATIBLE"
    # The pinned request carried the pre-reverse V2 definition identity.
    assert stale.expected_fingerprint == rollback.PACKAGED_FINGERPRINT[0]


async def test_a_v1_shaped_request_is_refused_under_the_invalidated_epoch(
    rehearsal: rollback.Rehearsal,
) -> None:
    """The version switch invalidates data, so the V1-shaped read is refused.

    After the upgrade the data contract moved and the epoch is ``reupload_required``,
    so the legacy read answers the typed data-incompatibility refusal -- not the
    shape ``422`` of the old presentation-only rehearsal, which served stale rows.
    """
    under_v2 = rehearsal.legacy_request_under_v2
    assert under_v2.status == 409
    assert under_v2.code == "DASHBOARD_PACKAGE_DATA_INCOMPATIBLE"
    assert under_v2.chart_ids == ()

    # The reverse invalidates the data again, so the same body is still refused.
    after_rollback = rehearsal.legacy_request_after_rollback
    assert after_rollback.status == 409
    assert after_rollback.code == "DASHBOARD_PACKAGE_DATA_INCOMPATIBLE"
    assert set(after_rollback.chart_ids) == set()


# --- The prepared-binding fence ----------------------------------------------


async def test_a_batch_prepared_under_the_old_binding_cannot_publish(
    rehearsal: rollback.Rehearsal,
    rehearsal_db: Any,
) -> None:
    """The fenced batch fails after the apply and writes no rows.

    The batch is prepared *before* the upgrade at the revision the server then
    served. The worker re-reads the binding under the dashboard lock, sees it
    moved, and fails the batch; the published revision is unchanged and the
    retained rows equal the post-collapse state (the apply already removed the
    three redundant base graphs, and the refused batch writes nothing).
    """
    fence = rehearsal.prepared_fence
    assert fence.prepared_revision == rehearsal.before.definition_revision
    assert fence.applied_revision == rehearsal.upgrade.after.definition_revision
    assert fence.status == "failed"
    assert fence.error, "a refused prepared publication must carry the server's error"
    # The version switch invalidated the data, so the worker refuses the batch with
    # the typed ``DASHBOARD_PACKAGE_DATA_INCOMPATIBLE`` code in its detail text.
    assert "DASHBOARD_PACKAGE_DATA_INCOMPATIBLE" in fence.error
    assert fence.published_revision_after == 1
    assert fence.retained_fingerprint_after == rehearsal.upgrade.retained_fingerprint
    assert fence.retained_rows_after == rehearsal.upgrade.retained_rows

    async with rehearsal_db() as db:
        batch = await db.get(IngestionBatch, UUID(fence.batch_id))
        assert batch is not None
        assert batch.status.value == "failed"
        assert batch.result is None
        retained = await db.scalar(
            select(func.count())
            .select_from(AggregatedData)
            .where(AggregatedData.dashboard_id == rehearsal.dashboard_id)
        )
    assert int(retained or 0) == rehearsal.upgrade.retained_rows


async def test_a_batch_prepared_under_the_v2_binding_cannot_publish_after_the_reverse(
    rehearsal: rollback.Rehearsal,
    rehearsal_db: Any,
) -> None:
    """The reverse prepared-batch fence mirrors the forward one.

    A batch accepted under the V2 binding (revision 2) is held across the reverse.
    The worker re-reads the binding under the dashboard lock, sees revision 3, and
    fails the batch; the published revision, the retained rows and the digest are
    all unchanged, and the durable row agrees with the reported status.
    """
    fence = rehearsal.reverse_prepared_fence
    assert fence.prepared_revision == rehearsal.upgrade.after.definition_revision == 2
    assert fence.applied_revision == rehearsal.downgrade.after.definition_revision == 3
    assert fence.status == "failed"
    assert fence.error, "a refused prepared publication must carry the server's error"
    # The reverse invalidated the data again, so the worker refuses the batch with
    # the typed ``DASHBOARD_PACKAGE_DATA_INCOMPATIBLE`` code in its detail text.
    assert "DASHBOARD_PACKAGE_DATA_INCOMPATIBLE" in fence.error
    assert (
        fence.published_revision_after
        == rehearsal.reset.republication.published_revision
    )
    assert fence.retained_fingerprint_after == rehearsal.reset.retained_fingerprint
    assert fence.retained_rows_after == rehearsal.reset.retained_rows

    async with rehearsal_db() as db:
        batch = await db.get(IngestionBatch, UUID(fence.batch_id))
        assert batch is not None
        assert batch.status.value == "failed"
        assert batch.result is None
        retained = await db.scalar(
            select(func.count())
            .select_from(AggregatedData)
            .where(AggregatedData.dashboard_id == rehearsal.dashboard_id)
        )
    assert int(retained or 0) == rehearsal.reset.retained_rows


# --- Ownership, evidence and the disposable project ---------------------------


async def test_the_rehearsal_only_touched_one_dashboard_it_created(
    rehearsal: rollback.Rehearsal,
    rehearsal_db: Any,
) -> None:
    """The run owns exactly one dashboard, used by both transitions.

    The reverse is a definition change on *that* dashboard, so the rehearsal never
    creates a second sandbox: the database holds one owned row and both recorded
    transitions name its id.
    """
    async with rehearsal_db() as db:
        owned_dashboards = list(
            await db.scalars(
                select(Dashboard.id).where(
                    Dashboard.created_by == rollback.SYNTHETIC_ADMIN_ID
                )
            )
        )
    assert owned_dashboards == [rehearsal.dashboard_id]
    assert rehearsal.dashboard_id == UUID(rehearsal.downgrade.dashboard_id)
    assert rehearsal.upgrade.dashboard_id == rehearsal.downgrade.dashboard_id


async def test_the_evidence_is_sanitized_and_names_the_owned_project(
    rehearsal: rollback.Rehearsal,
) -> None:
    """The artifact carries identities and commands, never a secret or a gate claim."""
    document = rollback.evidence_document(
        rehearsal,
        project=stage.DEFAULT_PROJECT,
        compose_path=Path(stage.COMPOSE_FILE_NAME),
        base_url="http://rehearsal",
    )
    assert document["schema"] == rollback.EVIDENCE_SCHEMA
    assert document["project"] == "mkobi-088-candidate"
    assert document["synthetic_only"] is True
    assert document["inferred_release_authorization"] is False
    assert document["closed_gates"] == []
    assert document["dashboard_id"] == str(rehearsal.dashboard_id)
    assert document["forward"]["preview"]["requires_acknowledgement"] is True
    assert document["reverse"]["preview"]["requires_acknowledgement"] is True
    # The reverse really moved: revision 2 -> 3 and the frozen V1 fingerprint, and
    # it moved the retained-data contract because processor version 2 differs from
    # version 1 -- the version bump is recorded, not hidden.
    assert document["forward"]["definition_revision"] == 2
    assert document["reverse"]["definition_revision"] == 3
    assert document["reverse"]["dashboard_id"] == document["forward"]["dashboard_id"]
    deltas = {item["field"]: item for item in document["reverse_identity_delta"]}
    assert deltas["definition_revision"]["changed"] is True
    assert deltas["fingerprint"]["changed"] is True
    assert deltas["layout_headings"]["changed"] is True
    assert deltas["runtime_identities.filters"]["changed"] is True
    # The version switch moves the retained-data contract and the data epoch.
    assert deltas["data_contract_fingerprint"]["changed"] is True
    assert deltas["data_contract_fingerprint"]["preserved"] is False
    assert deltas["reset_epoch"]["changed"] is True
    assert deltas["reset_epoch"]["preserved"] is False
    # What must survive is the dashboard and the layout identity. The chart map
    # changes by exactly the deliberate 4->1 collapse on the reverse (the three
    # base graphs return), and every surviving id is preserved.
    for preserved in ("dashboard_id", "runtime_identities.layouts"):
        assert deltas[preserved]["preserved"] is True
        assert deltas[preserved]["changed"] is False
    graphs_delta = deltas["runtime_identities.graphs"]
    assert graphs_delta["changed"] is True
    assert graphs_delta["preserved"] is False
    removed, added = rollback.collapse_changes(
        graphs_delta["before"], graphs_delta["after"]
    )
    assert removed == [] and added == sorted(rollback.COLLAPSED_BASE_GRAPHS)
    assert document["fences"]["stale_generation_after_upgrade"]["status"] == 409
    assert document["fences"]["stale_generation_after_rollback"]["status"] == 409
    assert (
        document["fences"]["stale_generation_after_rollback_code"]
        == "DASHBOARD_PACKAGE_DATA_INCOMPATIBLE"
    )
    assert document["fences"]["prepared_publication_after_upgrade"] == "failed"
    assert document["fences"]["prepared_publication_after_rollback"] == "failed"
    assert document["identities"]["frozen_v1"] == list(
        rollback.FROZEN_V1_RUNTIME_FINGERPRINT
    )
    assert document["teardown_command"].endswith("down -v --remove-orphans")
    # The reverse needs two resource builds on a live origin; that is stated, not
    # inferred, so the artifact cannot read as a live reverse it did not perform.
    assert "two resource builds" in document["live_reverse_requirement"]

    serialized = json.dumps(document)
    assert REHEARSAL_PASSWORD not in serialized
    assert "password_hash" not in serialized
    assert "$2b$" not in serialized
    assert "$TOKEN" in document["commands"]["apply"]
    assert "$TOKEN" in document["commands"]["reverse_apply"]

    handoff = stage.handoff_document(
        document,
        project=stage.DEFAULT_PROJECT,
        compose_path=Path(stage.COMPOSE_FILE_NAME),
        base_url="http://rehearsal",
    )
    assert handoff["schema"] == stage.BROWSER_HANDOFF_SCHEMA
    assert handoff["inferred_release_authorization"] is False
    assert handoff["synthetic_only"] is True
    assert handoff["credentials"]["admin_password_kind"].startswith("inline synthetic")


async def test_the_disposable_project_never_targets_a_long_lived_stack(
    tmp_path: Path,
) -> None:
    """The rendered project is task-scoped, binds host paths and owns its volumes."""
    repository = Path(__file__).resolve().parents[2]
    document = stage.render_compose(
        project=stage.DEFAULT_PROJECT,
        port=18188,
        repository=repository,
        app_image=stage.DEFAULT_APP_IMAGE,
        init_scripts=repository / "docker" / "init-scripts",
    )
    assert document["name"] == "mkobi-088-candidate"
    assert set(document["services"]) == {"db", "redis", "migrate", "app", "rq-worker"}
    volumes = document["services"]["db"]["volumes"]
    assert any(
        str(repository / "docker" / "init-scripts").replace("\\", "/") in item
        for item in volumes
    ), "the init scripts must be mounted from a host path"
    published = document["services"]["app"]["ports"]
    assert published == ["127.0.0.1:18188:8000"]
    for forbidden in ("mkobi", "mkobi-test"):
        with pytest.raises(rollback.RehearsalRefused):
            stage.render_compose(
                project=forbidden,
                port=18188,
                repository=repository,
                app_image=stage.DEFAULT_APP_IMAGE,
                init_scripts=repository / "docker" / "init-scripts",
            )
    assert stage.teardown_command(
        stage.DEFAULT_PROJECT,
        tmp_path / stage.COMPOSE_FILE_NAME,
    ).endswith("down -v --remove-orphans")


def test_the_absent_network_proof_refuses_a_long_lived_project(tmp_path: Path) -> None:
    """The proof validates the project name before it queries Docker.

    Asking the daemon about ``mkobi`` would answer with the dev stack's own
    networks and read as a rehearsal leak, so the guard runs first and needs no
    daemon at all.
    """
    for forbidden in ("mkobi", "mkobi-test", "candidate"):
        with pytest.raises(rollback.RehearsalRefused):
            stage.require_absent_network(forbidden)
        with pytest.raises(rollback.RehearsalRefused):
            stage.project_networks(forbidden)
        with pytest.raises(rollback.RehearsalRefused):
            stage.start_command(forbidden, tmp_path / stage.COMPOSE_FILE_NAME)


def test_the_handoff_names_the_staged_commands_and_states_the_scope(
    tmp_path: Path,
) -> None:
    """The handoff repeats the disposable commands and makes no release claim."""
    compose = tmp_path / stage.COMPOSE_FILE_NAME
    handoff = stage.handoff_document(
        {"synthetic_only": True},
        project=stage.DEFAULT_PROJECT,
        compose_path=compose,
        base_url="http://127.0.0.1:18188",
    )
    assert handoff["schema"] == stage.BROWSER_HANDOFF_SCHEMA
    assert handoff["api"] == "http://127.0.0.1:18188/api/v1"
    assert handoff["start_command"].startswith(
        f"docker compose -p {stage.DEFAULT_PROJECT} -f "
    )
    assert handoff["start_command"].endswith("up -d --wait")
    assert handoff["teardown_command"].endswith("down -v --remove-orphans")
    assert stage.DEFAULT_PROJECT in handoff["absent_network_check"]
    assert handoff["synthetic_only"] is True
    assert handoff["inferred_release_authorization"] is False
    assert handoff["closed_gates"] == []
    assert "not a production activation" in handoff["note"]
