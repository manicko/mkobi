"""Behavioural tests for the 082 browser target's dashboards (task 082).

The module is exercised against the real production ASGI application on a real
loopback socket, with a real database, so the binding and ownership properties
below are real HTTP observations produced by the production routes:

1. the retained V1 dashboard is *genuinely bound to the frozen V1 resource* --
   stored fingerprint, version 1.0.0, no display-scope capability -- seeded
   through the definition seam on the public apply route;
2. an ordinary dashboard is refused as a stand-in for that binding;
3. the owned dashboard is the shipped resource, created by the **unmodified**
   public apply, and carries the V2 capability;
4. the unmanaged dashboard carries no binding at all;
5. a write only happens after ownership is proven, and a foreign dashboard is
   refused before anything is written;
6. the V1 and V2 definitions refuse each other's request shape, in both
   directions, on their own dashboards;
7. an unconsumed batch is refused within its bound (this origin has no worker).

The loopback origin has no ``rq-worker``, so *publication* cannot be driven here;
the staged project runs the real worker and the operator driver records the
populated read. The shape proof itself (:func:`require_v1_shape`, which refuses an
unpopulated answer) is proven here in its refusal direction, and in its positive
direction by the operator run's recorded evidence in the task file.
"""

from __future__ import annotations

import asyncio
import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

import pytest

from tests.dashboard_packages import (
    theiss_v2_browser_targets as targets,
    theiss_v2_live_fixture as fixture,
)
from tests.dashboard_packages.test_theiss_v2_browser_stage import (  # noqa: F401
    _StageActor,
    live_db_override,
    live_origin,
    stage_actor,
)

NAMES = {
    "v1": "DV2 082 retained V1",
    "owned": "DV2 082 owned",
    "unmanaged": "DV2 082 unmanaged",
}


@pytest.fixture(scope="module")
def fixture_expectations() -> Any:
    """The filter values the fixture publishes under, read from its own manifest."""
    import tempfile

    live = fixture.generate_live_fixture(Path(tempfile.mkdtemp(prefix="082-live-")))
    return targets.fixture_expectations(live.manifest_bytes)


@pytest.fixture
def prepared(
    live_origin: str,  # noqa: F811 - the module's imported fixture
    live_db_override: Any,  # noqa: F811 - the suite's loopback database override
    stage_actor: _StageActor,  # noqa: F811 - the module's imported actor fixture
    fixture_expectations: Any,
) -> Iterator[dict[str, Any]]:
    """Create the three dashboards through the public routes, then delete them.

    The routes commit, so this fixture deletes exactly the rows it created before
    the next test runs: deleting each dashboard cascades to its graphs, layout,
    access grants and every other row the apply committed. The dashboards are
    named from a per-test token, so the fixture removes only its own data; rows
    another test or module committed are never touched. Without this teardown the
    committed graphs outlive the module, and a later module reading the graphs
    collection observes a population it never created.

    The actor is the stage's own: ``stage_actor`` created the admin this fixture
    authenticates as and tracks the dashboards handed back here, so its teardown
    removes the same cascading rows if this fixture's own teardown never runs.
    """
    token = stage_actor.token
    names = {role: f"{name} {uuid4().hex[:8]}" for role, name in NAMES.items()}

    async def _run() -> dict[str, Any]:
        unmanaged_id = await targets.create_dashboard(
            base_url=live_origin,
            token=token,
            name=names["unmanaged"],
        )
        stage_actor.dashboard_ids.add(unmanaged_id)
        unmanaged = await targets._stage_dashboard(
            base_url=live_origin,
            token=token,
            role=targets.UNMANAGED,
            name=names["unmanaged"],
            dashboard_id=unmanaged_id,
        )
        v1_id = await targets.seed_frozen_v1(
            base_url=live_origin,
            token=token,
            name=names["v1"],
            source=targets.COMMITTED_FROZEN_V1,
        )
        stage_actor.dashboard_ids.add(v1_id)
        v1 = await targets._stage_dashboard(
            base_url=live_origin,
            token=token,
            role=fixture.ROLE_V1,
            name=names["v1"],
            dashboard_id=v1_id,
        )
        owned_id = await targets.apply_package(
            base_url=live_origin,
            token=token,
            name=names["owned"],
        )
        stage_actor.dashboard_ids.add(owned_id)
        owned = await targets._stage_dashboard(
            base_url=live_origin,
            token=token,
            role=fixture.ROLE_PRIMARY,
            name=names["owned"],
            dashboard_id=owned_id,
        )
        return {
            "v1": v1,
            "owned": owned,
            "unmanaged": unmanaged,
            "v1_facts": await targets.require_frozen_v1_binding(
                base_url=live_origin,
                token=token,
                dashboard_id=v1_id,
            ),
            "owned_facts": await targets.require_packaged_binding(
                base_url=live_origin,
                token=token,
                dashboard_id=owned_id,
            ),
        }

    created = asyncio.run(_run())
    created["token"] = token
    created["origin"] = live_origin
    created["expectations"] = fixture_expectations
    try:
        yield created
    finally:
        _delete_dashboards(
            live_db_override,
            [created[role].dashboard_id for role in ("v1", "owned", "unmanaged")],
        )


def _delete_dashboards(override: Any, dashboard_ids: list[UUID]) -> None:
    """Delete exactly these dashboards in their own transaction.

    The override is the loopback server's session factory; its provider opens one
    session per request, so the teardown opens its own the same way. A dashboard
    deletion cascades to every row the apply committed under it.
    """
    from sqlalchemy import delete

    from mkobi.db.models.dashboard import Dashboard

    async def _run() -> None:
        provider = override()
        session = await anext(provider)
        try:
            await session.execute(
                delete(Dashboard).where(Dashboard.id.in_(dashboard_ids))
            )
            await session.commit()
        finally:
            await provider.aclose()

    asyncio.run(_run())


def test_the_retained_v1_dashboard_is_bound_to_the_frozen_resource(
    prepared: dict[str, Any],
) -> None:
    """The binding is the frozen V1 identity, not a label on an ordinary dashboard."""
    facts = prepared["v1_facts"]
    assert facts["fingerprint"] == targets.FROZEN_V1_FINGERPRINT[0]
    assert facts["data_contract_fingerprint"] == targets.FROZEN_V1_FINGERPRINT[1]
    assert facts["version"] == "1.0.0"
    assert targets.ENTITY_SCOPE_CAPABILITY not in facts["required_capabilities"]
    assert facts["definition_revision"] == targets.EXPECTED_DEFINITION_REVISION
    assert prepared["v1"].owner_verified is True


def test_an_ordinary_dashboard_cannot_stand_in_for_the_v1_binding(
    prepared: dict[str, Any],
) -> None:
    """A dashboard merely *named* V1 is refused by the binding proof."""
    with pytest.raises(
        targets.TargetRefused, match="not bound to the frozen V1 resource"
    ):
        asyncio.run(
            targets.require_frozen_v1_binding(
                base_url=prepared["origin"],
                token=prepared["token"],
                dashboard_id=prepared["unmanaged"].dashboard_id,
            )
        )


def test_the_owned_dashboard_is_bound_by_the_unmodified_public_apply(
    prepared: dict[str, Any],
) -> None:
    """The owned binding is the shipped resource, and it carries the V2 capability."""
    facts = prepared["owned_facts"]
    assert facts["fingerprint"] == targets.PACKAGED_FINGERPRINT[0]
    assert facts["version"] == "2.0.0"
    assert targets.ENTITY_SCOPE_CAPABILITY in facts["required_capabilities"]
    assert facts["fingerprint"] != prepared["v1_facts"]["fingerprint"]


def test_the_unmanaged_dashboard_has_no_binding(prepared: dict[str, Any]) -> None:
    """The third route entry point is a plain dashboard no package manages."""
    facts = asyncio.run(
        targets.read_binding(
            base_url=prepared["origin"],
            token=prepared["token"],
            dashboard_id=prepared["unmanaged"].dashboard_id,
        )
    )
    assert facts["fingerprint"] is None
    assert facts["required_capabilities"] == ()


def test_the_v1_dashboard_answers_the_legacy_shape_and_refuses_the_v2_one(
    prepared: dict[str, Any],
) -> None:
    """The stored V1 definition decides the shape, not the dashboard's name."""
    origin, token = prepared["origin"], prepared["token"]
    v1 = prepared["v1"].dashboard_id
    status, body = asyncio.run(
        targets._query(
            base_url=origin,
            token=token,
            dashboard_id=v1,
            body=targets.legacy_request(prepared["expectations"]),
        )
    )
    assert status == 200
    assert "entity_scope" not in body
    assert body["generation"]["fingerprint"] == targets.FROZEN_V1_FINGERPRINT[0]
    assert body["generation"]["version"] == "1.0.0"

    refused_status, refused = asyncio.run(
        targets._query(
            base_url=origin,
            token=token,
            dashboard_id=v1,
            body=targets.scoped_request(prepared["expectations"]),
        )
    )
    assert refused_status == 422
    assert "does not support entity_scope" in refused["detail"]


def test_the_owned_dashboard_refuses_the_legacy_shape(prepared: dict[str, Any]) -> None:
    """The mirrored refusal: the V2 definition requires a scope and no legacy field."""
    expectations = prepared["expectations"]
    status, body = asyncio.run(
        targets._query(
            base_url=prepared["origin"],
            token=prepared["token"],
            dashboard_id=prepared["owned"].dashboard_id,
            body=targets.legacy_request(expectations),
        )
    )
    assert status == 422
    assert "requires entity_scope" in body["detail"]


def test_the_shape_proof_refuses_an_unpopulated_v1_dashboard(
    prepared: dict[str, Any],
) -> None:
    """The positive shape needs rows: an empty answer is a refusal, not a proof."""
    with pytest.raises(targets.TargetRefused, match="not populated"):
        asyncio.run(
            targets.require_v1_shape(
                base_url=prepared["origin"],
                token=prepared["token"],
                v1=prepared["v1"].dashboard_id,
                owned=prepared["owned"].dashboard_id,
                manifest=prepared["expectations"],
            )
        )


def test_a_write_is_refused_before_ownership_is_proven(
    prepared: dict[str, Any],
) -> None:
    """A record that was never ownership-verified cannot be published into."""
    unverified = targets.StagedDashboard(
        role=fixture.ROLE_V1,
        dashboard_id=prepared["v1"].dashboard_id,
        name="never verified",
        owner_verified=False,
        access_entries=0,
    )
    written: list[bool] = []

    async def _write() -> None:
        written.append(True)

    with pytest.raises(targets.OwnershipRefused):
        asyncio.run(
            targets.require_owned_then(
                base_url=prepared["origin"],
                token=prepared["token"],
                entry=unverified,
                write=_write,
            )
        )
    assert written == [], "nothing may be written before ownership is proven"


def test_ownership_of_a_foreign_dashboard_is_refused(prepared: dict[str, Any]) -> None:
    """A dashboard the caller cannot read cannot be published into either."""
    from uuid import UUID

    written: list[bool] = []

    async def _write() -> None:
        written.append(True)

    with pytest.raises(targets.OwnershipRefused):
        asyncio.run(
            targets.require_owned_then(
                base_url=prepared["origin"],
                token=prepared["token"],
                entry=targets.StagedDashboard(
                    role=fixture.ROLE_V1,
                    dashboard_id=UUID("bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb"),
                    name="foreign",
                    owner_verified=True,
                    access_entries=1,
                ),
                write=_write,
            )
        )
    assert written == []


def test_an_unconsumed_batch_is_refused_within_its_bound() -> None:
    """With no worker, a queued batch refuses the bounded poll instead of hanging.

    This is the refusal a target *without* a worker produces; the staged project
    runs the real ``rq-worker``, so the operator run sees ``completed`` instead.

    The envelope is the ``BatchStatus`` the origin's own create route answers; it
    is fed to the poll directly, so the loopback origin is left with no open
    batch. An open batch would become a candidate for whichever module's
    reconciler tick runs next, which counts every batch in the database.
    """
    ticks = iter(range(10_000))
    with pytest.raises(targets.TargetRefused, match="no worker is consuming"):
        asyncio.run(
            targets.await_terminal_status(
                _batch_status(status="queued").model_dump(mode="json"),
                base_url="http://unused",
                token="unused",
                deadline=0.5,
                clock=lambda: float(next(ticks)),
                sleep=_no_wait,
            )
        )


def _batch_status(*, status: str) -> Any:
    """The ``BatchStatus`` the origin answers, as a typed model."""
    from mkobi.models.ingestion_batch import BatchStatus

    return BatchStatus.model_validate({
        "id": "dddddddd-dddd-4ddd-8ddd-dddddddddddd",
        "dashboard_id": "cccccccc-cccc-4ccc-8ccc-cccccccccccc",
        "generation": 1,
        "status": status,
        "members": [],
        "uploaded_members": 1,
        "prepared_members": 0,
        "progress": 0,
        "cleanup_status": "pending",
        "admission_deadline": "2026-12-03T00:02:00+00:00",
        "server_time": "2026-12-03T00:00:00+00:00",
    })


async def _no_wait(_seconds: float) -> None:
    return None


# --- Pure contracts ----------------------------------------------------------


def test_fixture_expectations_come_from_the_fixture_manifest() -> None:
    """The filter values the stage queries with are the fixture's own, not literals."""
    import tempfile

    live = fixture.generate_live_fixture(Path(tempfile.mkdtemp(prefix="082-expect-")))
    expectations = targets.fixture_expectations(live.manifest_bytes)
    assert expectations.category == fixture.WIDE_CATEGORY
    assert expectations.geometry_category == fixture.GEOMETRY_CATEGORY
    assert expectations.geometry_year == fixture.GEOMETRY_YEAR
    assert expectations.audience == fixture.WIDE_AUDIENCE
    assert expectations.measure == fixture.FIXED_MEASURES[0]


def test_the_fixture_manifest_is_the_only_source_of_the_expectations() -> None:
    """A manifest that names other values yields those values, not constants."""
    import tempfile

    live = fixture.generate_live_fixture(Path(tempfile.mkdtemp(prefix="082-expect-")))
    document = json.loads(live.manifest_bytes)
    document["expected"]["market"]["category"] = "Cat Elsewhere"
    document["expected"]["geometry"]["window"] = {"category": "Cat G2", "year": 2031}
    expectations = targets.fixture_expectations(json.dumps(document).encode("utf-8"))
    assert expectations.category == "Cat Elsewhere"
    assert expectations.geometry_category == "Cat G2"
    assert expectations.geometry_year == 2031
    with pytest.raises(targets.TargetRefused, match="not readable"):
        targets.fixture_expectations(b"{}")


def test_g11_centres_come_from_the_charts_own_placement() -> None:
    """The centre is read from the scatter's typed placement, a reason refuses it."""
    chart: dict[str, Any] = {
        "chart_id": "weekly-weight-scatter",
        "status": "complete",
        "profile_scatter": {
            "points": [{"id": "brand:Pilot"}],
            "x_center": {"value": 7.5, "reason": None},
            "y_center": {"value": 1300 / 15, "reason": None},
        },
    }
    assert targets.centres_of(chart) == {"x_center": 7.5, "y_center": 1300 / 15}
    scatter: dict[str, Any] = dict(chart["profile_scatter"])
    unplaced: dict[str, Any] = {
        **chart,
        "profile_scatter": {
            **scatter,
            "x_center": {"value": None, "reason": "no_data"},
        },
    }
    with pytest.raises(targets.TargetRefused, match="not placeable"):
        targets.centres_of(unplaced)
    with pytest.raises(targets.TargetRefused, match="no points"):
        targets.centres_of({"profile_scatter": {"points": []}})


def test_the_frozen_v1_source_is_validated_before_it_is_seeded() -> None:
    """The shipped V2 tree can never stand in for the frozen V1 resource."""
    import tempfile

    with pytest.raises(targets.TargetRefused, match="not the frozen V1 resource"):
        targets._prepare(
            Path(tempfile.mkdtemp(prefix="082-prepare-")),
            Path(__file__).resolve().parents[2] / fixture.V1_RESOURCE_DIR,
        )
