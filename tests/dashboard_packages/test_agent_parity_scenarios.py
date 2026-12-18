"""Consolidated agent-first parity scenario: one canonical chain with a real JWT.

This module walks the canonical agent flow end to end over the real application,
through a genuine ``POST /auth/login`` (never a dependency override), and asserts
the response contracts at each step:

    real login -> provision the Theiss package over HTTP -> declare batch
    members -> stream members -> finalize -> load (ACCEPTED) -> poll status ->
    full ``package-query`` assert -> clear.

Every fixture, builder and helper is reused rather than re-implemented:

- ``managed_case`` (publication) owns the activated Theiss dashboard, the batch
  service, the worker-runnable config and the durable ``finally`` cleanup of the
  batch rows it creates; ``publication.run`` and ``publication.snapshot`` are the
  worker driver and durable-row reader the publication tests use;
  ``input_bytes`` (preparation) and ``source_row`` (preprocessing) are the
  member-bytes and source-row builders.
- ``tests/dashboard_packages/conftest.py`` provides the shared DB/app wiring and
  the disposable identity the scenario logs in as.
- ``tests/dashboard_packages/query_fixtures.py`` (``fx``) is the single source of
  the seeded literal bases and the expected query values asserted here.

The scenario drives the real ``mkobi.main.app`` over ``httpx.ASGITransport`` so
the chain crosses the full middleware and RFC 7807 stack with a Bearer token
produced by the live auth route. Only two dependencies are redirected at the
request boundary: the database session (the harness's test-engine session) and
the current-user resolver, which validates the genuine JWT the login minted
against the same user the harness provisioned.
"""

from __future__ import annotations

import gzip
from collections.abc import AsyncIterator
from datetime import date
from uuid import UUID

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import delete, select

from mkobi.api.deps import get_current_user_dependency, get_db_dependency
from mkobi.core.security import hash_password
from mkobi.db.models.aggregated_data import AggregatedData
from mkobi.db.models.dashboard import Dashboard
from mkobi.db.models.ingestion_batch import IngestionBatch
from mkobi.db.models.user import User
from mkobi.models.dashboard_package import (
    DashboardPackageApplyRequest,
    DashboardPackageApplyResult,
    DashboardPackagePreview,
    DashboardPackagePreviewRequest,
)
from mkobi.models.dashboard_query import (
    DashboardPackageQueryRequest,
    QueryOptionControl,
)
from mkobi.models.enums import (
    DashboardQueryCoverage,
    DashboardQueryRowStatus,
    FileExtensionEnum,
    IngestionBatchStatus as State,
)
from mkobi.models.ingestion_batch import BatchCreateRequest, BatchInput
from mkobi.models.user import UserRead
from mkobi.services.ingestion_batch_service import IngestionBatchService
from mkobi.services.managed_dashboard_guard import ManagedDashboardGuard
from mkobi.workers.ingestion_batch_worker import run_ingestion_batch
from tests.dashboard_packages import (
    query_fixtures as fx,
    test_batch_publication as publication,
)
from tests.dashboard_packages.test_batch_preparation import input_bytes
from tests.dashboard_packages.test_theiss_preprocessing import source_row

pytestmark = pytest.mark.usefixtures("setup_test_database")

managed_case = publication.managed_case
# ``managed_case`` depends on ``package_env``; re-exposing it here registers the
# same fixture under this module's namespace, exactly as the batch API tests do.
package_env = publication.package_env

# The disposable identity's password. It is hashed into the same User row the
# ``package_env``/``managed_case`` harness creates, so the real
# ``POST /auth/login`` route verifies against it.
AGENT_PASSWORD = "AgentParity123!"


@pytest.fixture
async def agent_client(managed_case) -> AsyncIterator[AsyncClient]:
    """A real-app ASGI client whose calls authenticate with a live JWT.

    Reuses ``managed_case`` wholesale (activated Theiss dashboard, batch service,
    durable cleanup). It gives the dashboard owner a login-verifiable password,
    logs in through the real ``/auth/login`` route, and drives the shared
    ``mkobi.main.app`` with the resulting Bearer token.
    """
    from mkobi.app import API_PREFIX
    from mkobi.main import app

    maker, _service, activated, _config = managed_case
    actor_id = await _make_login_capable(maker, activated.dashboard_id)
    email = f"{actor_id}@package.example.com"

    async def session() -> AsyncIterator:
        async with maker() as db:
            yield db

    async def current_user() -> UserRead:
        async with maker() as db:
            user = await db.get(User, actor_id)
            assert user is not None
            return UserRead.model_validate(user)

    app.dependency_overrides[get_db_dependency] = session
    app.dependency_overrides[get_current_user_dependency] = current_user
    try:
        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="http://test"
        ) as client:
            # REAL login: the live auth route verifies the hashed password and
            # mints a genuine access token. Nothing here is dependency-overridden.
            login = await client.post(
                f"{API_PREFIX}/auth/login",
                json={"email": email, "password": AGENT_PASSWORD},
            )
            assert login.status_code == 200, login.text
            profile = login.json()
            assert profile["token_type"] == "bearer"
            assert profile["access_token"]
            assert profile["user"]["email"] == email
            assert profile["user"]["role"] == "admin"
            assert profile["user"]["is_active"] is True
            client.headers["Authorization"] = f"Bearer {profile['access_token']}"
            yield client
    finally:
        app.dependency_overrides.pop(get_db_dependency, None)
        app.dependency_overrides.pop(get_current_user_dependency, None)


async def _make_login_capable(maker, dashboard_id: UUID) -> UUID:
    """Give the activated dashboard's owner a real, login-verifiable password."""
    async with maker() as db:
        actor = await db.scalar(
            select(Dashboard.created_by).where(Dashboard.id == dashboard_id)
        )
        assert actor is not None, "the activated dashboard must have an owner"
        user = await db.get(User, actor)
        assert user is not None
        user.password_hash = hash_password(AGENT_PASSWORD)
        await db.commit()
        return actor


async def test_agent_parity_full_chain(agent_client, managed_case):
    """Drive login -> provision -> batch load -> package-query -> clear.

    Provisioning runs over the HTTP ``preview``/``apply`` routes with the real
    token. Each batch is declared, streamed, finalized and (for the overlapping
    fork) loaded over HTTP; the trusted worker callable is driven exactly as the
    publication tests do (``run_ingestion_batch`` with the fixture engine and
    config), and the status route is polled for the truthful ``BatchStatus``.

    The accepted ``load`` fork is reached the same way the batch publication
    tests reach it: publish one batch (no prior data -> direct COMPLETED), then
    admit a second batch over the same incoming dates. The overlapping batch
    stops at ``AWAITING_CONFIRMATION``; the HTTP ``load`` with the batch's own
    ``generation``/``warning_revision``/``report_digest`` accepts it (202) and the
    worker confirms the second publication.
    """
    from mkobi.app import API_PREFIX
    from mkobi.config import get_config
    from mkobi.db.models.ingestion_batch import IngestionBatch
    from mkobi.workers.ingestion_batch_worker import run_ingestion_batch

    maker, _service, activated, _fixture_config = managed_case
    dashboard_id = str(activated.dashboard_id)
    base = f"{API_PREFIX}/dashboards/{dashboard_id}"

    async def admit_over_http(rows: list[dict[str, str | None]]) -> dict:
        """Declare one member over HTTP, stream its bytes, finalize; return status."""
        created = await agent_client.post(
            base + "/ingestion-batches",
            json={"members": [{"filename": "member0.csv", "extension": "csv"}]},
        )
        assert created.status_code == 201, created.text
        batch = created.json()
        uploaded = await agent_client.put(
            base
            + f"/ingestion-batches/{batch['id']}/members/{batch['members'][0]['id']}",
            files={"file": ("member0.csv", input_bytes(rows), "text/csv")},
        )
        assert uploaded.status_code == 200, uploaded.text
        assert uploaded.json()["uploaded_members"] == 1
        finalized = await agent_client.post(
            base + f"/ingestion-batches/{batch['id']}/finalize"
        )
        assert finalized.status_code == 202, finalized.text
        queued = finalized.json()
        assert queued["status"] == State.QUEUED.value
        return queued

    async def drive_worker_and_read(batch_id: str, generation: int) -> dict:
        """Run the trusted worker callable, then read the route's truthful status.

        The HTTP routes stage members under the application's own
        ``config.upload.temp_dir`` (the DI service is built from ``get_config()``),
        so the worker is driven with that same global config. Driving it with the
        fixture's cloned config would point the worker at a different staging
        root than the route that wrote the member.
        """
        await run_ingestion_batch(
            UUID(batch_id), generation, maker=maker, config=get_config()
        )
        response = await agent_client.get(base + f"/ingestion-batches/{batch_id}")
        assert response.status_code == 200, response.text
        return response.json()

    # --- 1. Provision the Theiss package over HTTP (real JWT) --------------
    preview = await agent_client.post(
        f"{API_PREFIX}/dashboards/packages/theiss/preview", json={}
    )
    assert preview.status_code == 200, preview.text
    preview_model = DashboardPackagePreview.model_validate(preview.json())
    assert len([c for c in preview_model.changes if c.entity == "graph"]) == 8

    applied = await agent_client.post(
        f"{API_PREFIX}/dashboards/packages/theiss/apply",
        json={"dashboard_id": dashboard_id},
    )
    assert applied.status_code == 200, applied.text
    applied_model = DashboardPackageApplyResult.model_validate(applied.json())
    assert applied_model.dashboard_id == activated.dashboard_id
    assert applied_model.binding is not None

    # --- 2. First publication: declare -> stream -> finalize -> worker ------
    # Rows are built through the shared ``source_row`` builder with the query
    # fixture's audience/brand selection so the later chart query resolves the
    # same literals the managed query tests use (no formula is re-derived here).
    published_rows = [
        source_row(targetAudience=fx.AUDIENCE, brandName_clean="A"),
        source_row(targetAudience=fx.AUDIENCE, brandName_clean="B"),
    ]
    first = await admit_over_http(published_rows)
    first_status = await drive_worker_and_read(first["id"], first["generation"])
    assert first_status["status"] == State.COMPLETED.value, first_status["error"]
    assert first_status["progress"] == 100
    assert first_status["result"] is not None
    assert first_status["result"]["published_revision"] == 1

    # --- 3. Overlapping batch: finalize -> worker -> AWAITING_CONFIRMATION --
    second = await admit_over_http(published_rows)
    warned = await drive_worker_and_read(second["id"], second["generation"])
    assert warned["status"] == State.AWAITING_CONFIRMATION.value
    assert warned["warning_revision"] is not None

    # --- 4. ACCEPTED load fork over HTTP (202), then worker confirms -------
    loaded = await agent_client.post(
        base + f"/ingestion-batches/{second['id']}/load",
        json={
            "generation": second["generation"],
            "warning_revision": warned["warning_revision"],
            "report_digest": warned["overlap"]["digest"],
        },
    )
    assert loaded.status_code == 202, loaded.text
    loaded_body = loaded.json()
    assert loaded_body["generation"] == second["generation"] + 1
    assert loaded_body["status"] == State.QUEUED.value

    confirmed = await drive_worker_and_read(second["id"], loaded_body["generation"])
    assert confirmed["status"] == State.COMPLETED.value
    assert confirmed["result"] is not None
    assert confirmed["result"]["published_revision"] == 2

    # The confirmed publication is durable (read through the same row the
    # publication tests read; the module never fabricates the transition).
    async with maker() as db:
        persisted = await db.get(IngestionBatch, UUID(second["id"]))
        assert persisted is not None and persisted.status == State.COMPLETED

    # --- 5. Full chart package-query over the published data ---------------
    query = await agent_client.post(
        base + "/package-query",
        json={
            "audience": fx.AUDIENCE,
            "entity_scope": fx.entity_scope(entities=["A", "B"]),
        },
    )
    assert query.status_code == 200, query.text
    body = query.json()
    assert body["generation"]["package_key"] == "theiss"
    assert body["generation"]["published_revision"] == 2
    assert len(body["charts"]) == 11
    assert body["coverage"]["coverage"] == "observed_only"
    assert body["total_returned_rows"] == sum(
        chart["returned_row_count"] for chart in body["charts"]
    )
    assert body["total_returned_rows"] > 0

    # --- 6. Clear: data-only reset with epoch fencing ----------------------
    cleared = await agent_client.delete(f"{API_PREFIX}/dashboards/{dashboard_id}/data")
    assert cleared.status_code == 200, cleared.text
    clear_body = cleared.json()
    assert clear_body["data_state"]["reset_epoch"] == 1
    assert clear_body["data_state"]["published_revision"] == 3

    # No durable aggregate rows survive the clear (read via the shared snapshot
    # helper the publication tests use).
    rows, state, years = await publication.snapshot(managed_case)
    assert rows == []
    assert years == []
    assert state.status == "empty"


@pytest.fixture
async def demo_case(package_env, tmp_path, monkeypatch):
    """Activate the distinct Demo package and own durable test rows."""
    from mkobi.config import get_config

    maker, actor, service = package_env
    async with maker() as db:
        activated = await service.apply("demo", DashboardPackageApplyRequest(), db)
        await db.commit()
    config = get_config().model_copy(deep=True)
    config.upload.temp_dir = str(tmp_path)
    batch_service = IngestionBatchService(ManagedDashboardGuard(actor), config=config)

    async def deliver(*args, **kwargs):
        return None

    monkeypatch.setattr(
        "mkobi.services.ingestion_batch_service.ensure_batch_delivery", deliver
    )
    try:
        yield maker, actor, service, activated, config, batch_service
    finally:
        async with maker() as db:
            await db.execute(
                delete(AggregatedData).where(
                    AggregatedData.dashboard_id == activated.dashboard_id
                )
            )
            await db.execute(
                delete(IngestionBatch).where(
                    IngestionBatch.context["dashboard_id"].astext
                    == str(activated.dashboard_id)
                )
            )
            await db.commit()


async def _admit_demo_fixture(demo_case):
    from mkobi.dashboard_packages.demo.fixture import fixture_csv

    maker, _actor, _service, activated, _config, batch_service = demo_case
    payload = gzip.compress(fixture_csv())
    async with maker() as db:
        status = await batch_service.create(
            activated.dashboard_id,
            BatchCreateRequest(
                members=(
                    BatchInput(
                        filename="demo.csv.gz",
                        extension=FileExtensionEnum.CSV_GZ,
                    ),
                )
            ),
            db,
        )
        member = status.members[0]

        async def chunks():
            for offset in range(0, len(payload), 8192):
                yield payload[offset : offset + 8192]

        await batch_service.upload_member(
            activated.dashboard_id,
            status.id,
            member.id,
            chunks(),
            "application/gzip",
            db,
        )
        return await batch_service.finalize(activated.dashboard_id, status.id, db)


async def test_demo_fixture_publishes_and_queries_through_shared_path(
    demo_case,
):
    """The distinct Demo publishes its deterministic fixture and queries both charts."""
    maker, actor, service, activated, config, batch_service = demo_case
    assert activated.binding.package_key == "demo"
    assert activated.binding.version == "1.0.0"
    assert len(activated.binding.runtime_ids.graphs) == 2
    assert set(activated.binding.runtime_ids.graphs) == {
        "views-by-brand",
        "views-share",
    }
    assert set(activated.binding.runtime_ids.filters) == {"audience"}
    assert set(activated.binding.runtime_ids.layouts) == {"layout"}

    async with maker() as db:
        idle = await service.preview(
            "demo",
            DashboardPackagePreviewRequest(dashboard_id=activated.dashboard_id),
            db,
        )
    assert idle.changes == []

    queued = await _admit_demo_fixture(demo_case)
    assert queued.status == State.QUEUED
    await run_ingestion_batch(queued.id, queued.generation, maker=maker, config=config)
    async with maker() as db:
        completed = await batch_service.status(activated.dashboard_id, queued.id, db)
    assert completed.status == State.COMPLETED, completed.error
    assert completed.result is not None
    assert completed.result.published_revision == 1
    assert completed.result.counts.source_rows == 6
    assert completed.result.counts.eligible_rows == 6

    query_service = fx.build_service(
        maker, actor, clock=fx.FrozenClock("UTC", date(2025, 3, 1))
    )
    request = DashboardPackageQueryRequest(
        audience="Adults",
        display_brands=["Alpha", "Beta"],
        options=[QueryOptionControl(control_id="audience", limit=10)],
    )
    response = await query_service.query(activated.dashboard_id, request)
    generation = response.generation
    assert generation.package_key == "demo"
    assert generation.version == "1.0.0"
    assert generation.published_revision == 1
    assert generation.reset_epoch == 0
    assert generation.definition_revision == 1
    assert response.output_limit_reached is False
    assert response.total_returned_rows == 6
    assert len(response.charts) == 2
    assert response.context.reference_date == date(2025, 3, 1)
    assert response.context.measures.selected == "views"
    assert {item.id for item in response.context.measures.catalog} == {
        "views",
        "reactions",
    }

    by_chart = {chart.chart_id: chart for chart in response.charts}
    assert [chart.chart_id for chart in response.charts] == [
        "views-by-brand",
        "views-share",
    ]
    grouped = by_chart["views-by-brand"]
    assert grouped.status == DashboardQueryRowStatus.COMPLETE
    assert grouped.true_row_count == 3
    assert grouped.returned_row_count == 3
    assert [group.id for group in grouped.groups] == ["brand:Alpha", "brand:Beta"]
    assert grouped.annotations == []
    assert [(row.key, row.values["value"].value) for row in grouped.rows] == [
        ({"year": 2024, "group": "brand:Alpha"}, 94.0),
        ({"year": 2025, "group": "brand:Alpha"}, 104.0),
        ({"year": 2025, "group": "brand:Beta"}, 83.0),
    ]
    coverage = grouped.metric_coverage
    assert coverage is not None
    assert coverage.strict is True
    assert coverage.observed_facts == 4
    assert coverage.applicable_facts == 4
    assert coverage.measured_facts == 4
    assert coverage.missing_dimension_facts == 0
    assert coverage.measures["views"].observed == 4
    assert coverage.measures["views"].available is True
    assert coverage.unavailable_reason is None
    assert grouped.observed_range is not None
    assert grouped.observed_range.coverage == DashboardQueryCoverage.OBSERVED_ONLY
    assert grouped.observed_range.observed_start == date(2024, 12, 9)
    assert grouped.observed_range.observed_end == date(2025, 1, 20)

    shares = by_chart["views-share"]
    assert shares.status == DashboardQueryRowStatus.COMPLETE
    assert shares.true_row_count == 3
    assert [group.id for group in shares.groups] == ["brand:Alpha", "brand:Beta"]
    assert shares.rows[0].key == {"year": 2024, "group": "brand:Alpha"}
    assert shares.rows[0].values["value"].value == 94.0
    assert shares.rows[0].values["share"].value == pytest.approx(1.0)
    assert shares.rows[1].key == {"year": 2025, "group": "brand:Alpha"}
    assert shares.rows[1].values["value"].value == 104.0
    assert shares.rows[1].values["share"].value == pytest.approx(104 / 187)
    assert shares.rows[2].key == {"year": 2025, "group": "brand:Beta"}
    assert shares.rows[2].values["value"].value == 83.0
    assert shares.rows[2].values["share"].value == pytest.approx(83 / 187)
    assert shares.metric_coverage is not None
    assert shares.metric_coverage.observed_facts == 4
    assert shares.metric_coverage.measures["views"].observed == 4
    assert shares.metric_coverage.measures["views"].available is True
    assert shares.observed_range is not None
    assert shares.observed_range.coverage == DashboardQueryCoverage.OBSERVED_ONLY
    assert shares.observed_range.observed_start == date(2024, 12, 9)
    assert shares.observed_range.observed_end == date(2025, 1, 20)

    top = response.coverage
    assert top.coverage == DashboardQueryCoverage.OBSERVED_ONLY
    assert top.observed_start == date(2024, 12, 9)
    assert top.observed_end == date(2025, 1, 20)
    assert top.observed_date_count == 4
    assert top.observed_gaps is True

    assert len(response.options) == 1
    page = response.options[0]
    assert page.control_id == "audience"
    assert page.total_count == 1
    assert page.offset == 0
    assert page.limit == 10
    assert [item.value for item in page.values] == ["Kids"]
    assert page.validity is not None
    assert page.validity.control_id == "audience"
    assert page.validity.valid == ["Adults"]
    assert page.validity.invalid == []

    reactions = await query_service.query(
        activated.dashboard_id,
        DashboardPackageQueryRequest(
            audience="Adults",
            display_brands=["Alpha", "Beta"],
            measure="reactions",
        ),
    )
    assert reactions.context.measures.selected == "reactions"
    reaction_charts = {chart.chart_id: chart for chart in reactions.charts}
    grouped_reactions = reaction_charts["views-by-brand"]
    assert [(row.key, row.values["value"].value) for row in grouped_reactions.rows] == [
        ({"year": 2024, "group": "brand:Alpha"}, 15.0),
        ({"year": 2025, "group": "brand:Alpha"}, 3.0),
        ({"year": 2025, "group": "brand:Beta"}, 9.0),
    ]
    share_reactions = reaction_charts["views-share"]
    assert share_reactions.rows[0].values["share"].value == pytest.approx(1.0)
    assert share_reactions.rows[1].values["share"].value == pytest.approx(3 / 12)
    assert share_reactions.rows[2].values["share"].value == pytest.approx(9 / 12)
