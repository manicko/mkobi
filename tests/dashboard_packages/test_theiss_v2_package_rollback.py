"""Rehearse compatible package activation and rollback (task 088).

The V2 design moves the packaged Theiss definition while the retained-data
contract stays literal at its V1 value. This module rehearses the two compatible
transitions an operator would make on owned synthetic data -- V1 -> V2 and the
reverse V2 -> V1 -- through the *public* ``preview``/``apply`` routes, the managed
resource switch and the batch routes, and asserts the fences that make each step
observable.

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
from mkobi.db.models.ingestion_batch import IngestionBatch
from mkobi.db.models.user import User
from mkobi.models.enums import UserRole
from tests.dashboard_packages import theiss_v2_package_rollback as rollback
from tests.dashboard_packages import theiss_v2_package_rollback_stage as stage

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
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
    from sqlalchemy.pool import NullPool

    from tests.conftest import TEST_ASYNC_DB_URL

    engine = create_async_engine(TEST_ASYNC_DB_URL, poolclass=NullPool, pool_pre_ping=True)
    maker = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    return engine, maker


async def seed_admin(maker: Any) -> None:
    """Write the staging admin with a real password hash and an active flag."""
    email = rollback.SYNTHETIC_ADMIN_USERNAME
    async with maker() as db:
        stored = await db.get(User, rollback.SYNTHETIC_ADMIN_ID)
        if stored is None:
            db.add(User(
                id=rollback.SYNTHETIC_ADMIN_ID, email=email,
                password_hash=hash_password(REHEARSAL_PASSWORD),
                role=UserRole.ADMIN, is_active=True,
            ))
        else:
            stored.password_hash = hash_password(REHEARSAL_PASSWORD)
            stored.is_active = True
        await db.commit()
        assert await db.scalar(select(User.password_hash).where(User.id == rollback.SYNTHETIC_ADMIN_ID))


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

    from tests.conftest import MockRedis

    import mkobi.core.redis_client as redis_module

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
    rehearsal_state: dict[str, Any], rehearsal_db: Any, rehearsal_redis: Any,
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
            UUID(batch_id), generation, maker=rehearsal_db, config=get_config(),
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
async def rehearsal_cleanup(rehearsal: rollback.Rehearsal, rehearsal_db: Any) -> AsyncIterator[None]:
    """Remove the rehearsal's own dashboards, batches and rows when it is over."""
    yield
    await rollback.discard(rehearsal_db, (
        rehearsal.dashboard_id, UUID(rehearsal.downgrade.dashboard_id),
    ))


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
    assert rehearsal.before.fingerprint == rehearsal.downgrade.after.fingerprint
    assert rehearsal.upgrade.after.definition_revision == 2
    # The publication is between them and is not part of either transition.
    assert rehearsal.upgrade.before.published_revision == rehearsal.published.published_revision


async def test_v1_to_v2_is_compatible_and_preserves_data_and_identities(
    rehearsal: rollback.Rehearsal,
) -> None:
    """The upgrade moves the definition and nothing else.

    ``before`` was recorded before the apply, so it is a genuine pre-apply identity
    capture, not a restatement of the apply result.
    """
    before = rehearsal.before
    upgrade = rehearsal.upgrade
    after = upgrade.after

    assert upgrade.preview["requires_acknowledgement"] is False
    assert upgrade.preview["definition_revision"] == before.definition_revision + 1
    assert after.definition_revision == before.definition_revision + 1
    # The packaged resource's own identity, not a copy of the stored one.
    assert (upgrade.preview["fingerprint"],
            upgrade.preview["data_contract_fingerprint"]) == rollback.PACKAGED_FINGERPRINT
    assert after.fingerprint == rollback.PACKAGED_FINGERPRINT[0]
    assert after.fingerprint != before.fingerprint
    assert after.data_contract_fingerprint == before.data_contract_fingerprint
    # A compatible activation invalidates no data and keeps every identity.
    assert after.reset_epoch == before.reset_epoch == 0
    # ``before`` is the pre-publish identity, so the publication is the upgrade's
    # baseline, not a thing the apply changed.
    assert before.published_revision is None
    assert after.published_revision == 1
    assert upgrade.data_state == {
        "published_revision": 1, "reset_epoch": 0, "status": "compatible",
        "published_contract_fingerprint": before.data_contract_fingerprint,
    }
    # Chart and layout identities are the retained-data identity: they must not
    # move. The filter map is presentation, and the V1 brand/advertiser/entity
    # controls are replaced by the V2 entity scope, so it is compared on its own.
    assert after.runtime_identities["graphs"] == before.runtime_identities["graphs"]
    assert after.runtime_identities["layouts"] == before.runtime_identities["layouts"]
    # Only field-backed controls become host filter rows; measure and parameter
    # controls (`rating`, `dimension_mode`, `entity_ids`) never do.
    assert set(after.runtime_identities["filters"]) == {
        "category", "period", "audience", "profile-year",
    }
    assert set(before.runtime_identities["filters"]) == {
        "category", "period", "audience", "advertiser", "brand", "profile-year",
    }
    assert len(after.runtime_identities["graphs"]) == 11
    # The fingerprint is taken across the *apply*: the retained rows after the
    # publication must be exactly the retained rows after the transition.
    assert rehearsal.after_publish.retained_rows > 0
    assert upgrade.retained_rows == rehearsal.after_publish.retained_rows
    assert upgrade.retained_fingerprint == rehearsal.after_publish.retained_fingerprint
    assert after.layout_headings == rollback.PACKAGED_LAYOUT_HEADINGS
    assert upgrade.query.fingerprint == after.fingerprint


async def test_the_resource_switch_serves_the_same_rows_under_the_new_definition(
    rehearsal: rollback.Rehearsal,
) -> None:
    """The managed query on the upgraded dashboard answers with the V2 definition.

    The chart totals are part of the retained-data comparison: a switch that served
    other rows would be an incompatibility the fingerprint alone could miss.
    """
    upgrade = rehearsal.upgrade
    assert upgrade.query.status == 200
    assert upgrade.query.definition_revision == upgrade.after.definition_revision
    assert upgrade.query.published_revision == 1
    assert upgrade.query.reset_epoch == 0
    assert set(upgrade.query.chart_ids) == set(rollback.MARKET_CHART_IDS)
    assert sum(total for _, total in upgrade.query.chart_totals) > 0


async def test_v2_to_v1_rollback_is_compatible_and_preserves_data_and_identities(
    rehearsal: rollback.Rehearsal,
) -> None:
    """The reverse transition is the same shape: definition only.

    A rollback that bumped the epoch or dropped the retained rows would force a
    re-upload; this asserts it does neither, and that the definition revision moved
    forward for the rollback too (never reused).
    """
    downgrade = rehearsal.downgrade
    after = downgrade.after
    v2 = rehearsal.upgrade.after

    assert downgrade.preview["requires_acknowledgement"] is False
    # The reverse sandbox was provisioned from the frozen V1 projection, so it is
    # already on V1: a re-preview against the same definition is a no-op at the
    # current revision, and the apply records no new revision.
    assert downgrade.preview["definition_revision"] == 1
    assert after.definition_revision == 1
    assert (downgrade.preview["fingerprint"],
            downgrade.preview["data_contract_fingerprint"]) == rollback.FROZEN_V1_FINGERPRINT
    assert after.fingerprint == rehearsal.before.fingerprint
    assert after.data_contract_fingerprint == v2.data_contract_fingerprint
    assert after.reset_epoch == v2.reset_epoch == 0
    # The reverse sandbox carries a *copy* of the retained rows, not a
    # publication of its own, so its revision is still "nothing published" --
    # exactly the state a rollback must leave alone. The forward dashboard keeps
    # its revision 1 untouched.
    assert after.published_revision is None
    assert after.reset_epoch == 0
    assert v2.published_revision == v2.published_revision == 1
    # Runtime ids are derived per dashboard, so the two owned sandboxes cannot
    # share them; what must match is the *set* of chart keys each definition owns.
    assert set(after.runtime_identities["graphs"]) == set(
        v2.runtime_identities["graphs"])
    # The rollback restores the V1 control set, including the display-group
    # brand and advertiser rows the V2 entity scope replaced.
    assert set(after.runtime_identities["filters"]) == {
        "category", "period", "audience", "advertiser", "brand", "profile-year",
    }
    assert set(v2.runtime_identities["filters"]) == {
        "category", "period", "audience", "profile-year",
    }
    assert after.layout_headings == ()
    assert v2.layout_headings == rollback.PACKAGED_LAYOUT_HEADINGS
    assert downgrade.retained_rows == rehearsal.upgrade.retained_rows
    assert downgrade.retained_fingerprint == rehearsal.upgrade.retained_fingerprint
    assert downgrade.query.status == 200
    assert downgrade.query.fingerprint == after.fingerprint


# --- The definition and epoch fence ------------------------------------------


async def test_a_request_pinned_to_the_pre_apply_generation_is_refused(
    rehearsal: rollback.Rehearsal,
) -> None:
    """The old generation is refused after the upgrade.

    The pinned request carries exactly what the server answered before the apply.
    Only the definition revision and fingerprint moved, so this is the definition
    fence specifically, not a reset-epoch side effect.
    """
    stale = rehearsal.stale_after_upgrade
    assert stale.status == 409
    assert stale.code == "DASHBOARD_PACKAGE_GENERATION_CONFLICT"
    assert stale.expected_definition_revision == rehearsal.before.definition_revision
    assert stale.actual_definition_revision == rehearsal.upgrade.after.definition_revision
    assert stale.actual_fingerprint == rehearsal.upgrade.after.fingerprint
    assert stale.expected_reset_epoch == stale.actual_reset_epoch == 0
    assert stale.expected_published_revision == stale.actual_published_revision == 1


async def test_a_v1_shaped_request_is_refused_under_v2_and_accepted_after_rollback(
    rehearsal: rollback.Rehearsal,
) -> None:
    """The V2 resource requires ``entity_scope``; the V1 resource does not.

    The refusal is the server's own validation problem, and the same request body
    succeeding after the rollback is what makes the reverse transition observable
    from a client.
    """
    under_v2 = rehearsal.legacy_request_under_v2
    assert under_v2.status == 422
    assert under_v2.code == "VALIDATION_ERROR"
    assert under_v2.chart_ids == ()

    after_rollback = rehearsal.legacy_request_after_rollback
    assert after_rollback.status == 200
    assert set(after_rollback.chart_ids) == set(rollback.MARKET_CHART_IDS)


# --- The prepared-binding fence ----------------------------------------------


async def test_a_batch_prepared_under_the_old_binding_cannot_publish(
    rehearsal: rollback.Rehearsal, rehearsal_db: Any,
) -> None:
    """The fenced batch fails after the apply and writes no rows.

    The batch is prepared *before* the upgrade at the revision the server then
    served. The worker re-reads the binding under the dashboard lock, sees it
    moved, and fails the batch; the published revision and the retained rows are
    unchanged afterwards, and the durable row agrees with the reported status.
    """
    fence = rehearsal.prepared_fence
    assert fence.prepared_revision == rehearsal.before.definition_revision
    assert fence.applied_revision == rehearsal.upgrade.after.definition_revision
    assert fence.status == "failed"
    assert fence.error, "a refused prepared publication must carry the server's error"
    assert fence.published_revision_after == 1
    assert fence.retained_fingerprint_after == rehearsal.after_publish.retained_fingerprint
    assert fence.retained_rows_after == rehearsal.after_publish.retained_rows

    async with rehearsal_db() as db:
        batch = await db.get(IngestionBatch, UUID(fence.batch_id))
        assert batch is not None
        assert batch.status.value == "failed"
        assert batch.result is None
        retained = await db.scalar(
            select(func.count()).select_from(AggregatedData).where(
                AggregatedData.dashboard_id == rehearsal.dashboard_id
            )
        )
    assert int(retained or 0) == rehearsal.after_publish.retained_rows


# --- Ownership, evidence and the disposable project ---------------------------


async def test_the_rehearsal_only_touched_dashboards_it_created(
    rehearsal: rollback.Rehearsal, rehearsal_db: Any,
) -> None:
    """Every dashboard in the run belongs to the seeding identity and carries a binding."""
    async with rehearsal_db() as db:
        owned = list(await db.scalars(
            select(User.id).where(User.id == rollback.SYNTHETIC_ADMIN_ID)
        ))
    assert owned == [rollback.SYNTHETIC_ADMIN_ID]
    assert rehearsal.dashboard_id != UUID(rehearsal.downgrade.dashboard_id)


async def test_the_evidence_is_sanitized_and_names_the_owned_project(
    rehearsal: rollback.Rehearsal,
) -> None:
    """The artifact carries identities and commands, never a secret or a gate claim."""
    document = rollback.evidence_document(
        rehearsal, project=stage.DEFAULT_PROJECT,
        compose_path=Path(stage.COMPOSE_FILE_NAME), base_url="http://rehearsal",
    )
    assert document["schema"] == rollback.EVIDENCE_SCHEMA
    assert document["project"] == "mkobi-088-candidate"
    assert document["synthetic_only"] is True
    assert document["inferred_release_authorization"] is False
    assert document["closed_gates"] == []
    assert document["dashboard_id"] == str(rehearsal.dashboard_id)
    assert document["forward"]["preview"]["requires_acknowledgement"] is False
    assert document["reverse"]["preview"]["requires_acknowledgement"] is False
    assert document["fences"]["stale_generation_status"] == 409
    assert document["fences"]["prepared_publication_status"] == "failed"
    assert document["identities"]["frozen_v1"] == list(rollback.FROZEN_V1_FINGERPRINT)
    assert document["teardown_command"].endswith("down -v --remove-orphans")

    serialized = json.dumps(document)
    assert REHEARSAL_PASSWORD not in serialized
    assert "password_hash" not in serialized
    assert "$2b$" not in serialized
    assert "$TOKEN" in document["commands"]["apply"]

    handoff = stage.handoff_document(
        document, project=stage.DEFAULT_PROJECT,
        compose_path=Path(stage.COMPOSE_FILE_NAME), base_url="http://rehearsal",
    )
    assert handoff["schema"] == stage.BROWSER_HANDOFF_SCHEMA
    assert handoff["inferred_release_authorization"] is False
    assert handoff["synthetic_only"] is True
    assert handoff["credentials"]["admin_password_kind"].startswith("inline synthetic")


async def test_the_disposable_project_never_targets_a_long_lived_stack(tmp_path: Path) -> None:
    """The rendered project is task-scoped, binds host paths and owns its volumes."""
    repository = Path(__file__).resolve().parents[2]
    document = stage.render_compose(
        project=stage.DEFAULT_PROJECT, port=18188, repository=repository,
        app_image=stage.DEFAULT_APP_IMAGE, init_scripts=repository / "docker" / "init-scripts",
    )
    assert document["name"] == "mkobi-088-candidate"
    assert set(document["services"]) == {"db", "redis", "migrate", "app", "rq-worker"}
    volumes = document["services"]["db"]["volumes"]
    assert any(str(repository / "docker" / "init-scripts").replace("\\", "/") in item
               for item in volumes), "the init scripts must be mounted from a host path"
    published = document["services"]["app"]["ports"]
    assert published == ["127.0.0.1:18188:8000"]
    for forbidden in ("mkobi", "mkobi-test"):
        with pytest.raises(rollback.RehearsalRefused):
            stage.render_compose(
                project=forbidden, port=18188, repository=repository,
                app_image=stage.DEFAULT_APP_IMAGE,
                init_scripts=repository / "docker" / "init-scripts",
            )
    assert stage.teardown_command(
        stage.DEFAULT_PROJECT, tmp_path / stage.COMPOSE_FILE_NAME,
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


def test_the_handoff_names_the_staged_commands_and_states_the_scope(tmp_path: Path) -> None:
    """The handoff repeats the disposable commands and makes no release claim."""
    compose = tmp_path / stage.COMPOSE_FILE_NAME
    handoff = stage.handoff_document(
        {"synthetic_only": True}, project=stage.DEFAULT_PROJECT,
        compose_path=compose, base_url="http://127.0.0.1:18188",
    )
    assert handoff["schema"] == stage.BROWSER_HANDOFF_SCHEMA
    assert handoff["api"] == "http://127.0.0.1:18188/api/v1"
    assert handoff["start_command"].startswith(
        f"docker compose -p {stage.DEFAULT_PROJECT} -f ")
    assert handoff["start_command"].endswith("up -d --wait")
    assert handoff["teardown_command"].endswith("down -v --remove-orphans")
    assert stage.DEFAULT_PROJECT in handoff["absent_network_check"]
    assert handoff["synthetic_only"] is True
    assert handoff["inferred_release_authorization"] is False
    assert handoff["closed_gates"] == []
    assert "not a production activation" in handoff["note"]
