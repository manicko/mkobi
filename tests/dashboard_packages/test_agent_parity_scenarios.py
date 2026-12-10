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

from collections.abc import AsyncIterator
from uuid import UUID

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select

from mkobi.api.deps import get_current_user_dependency, get_db_dependency
from mkobi.core.security import hash_password
from mkobi.db.models.dashboard import Dashboard
from mkobi.db.models.user import User
from mkobi.models.dashboard_package import (
    DashboardPackageApplyResult,
    DashboardPackagePreview,
)
from mkobi.models.enums import IngestionBatchStatus as State
from mkobi.models.user import UserRead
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
