"""Tests for health check endpoints.

Tests for /health and /health/detailed endpoints.

``SECB-4`` gates ``/health/detailed`` behind the admin dependency and reduces its
body: the absolute bundle path and both raw driver exception texts are gone. These
tests use the conftest ``async_client`` (which installs the database and Redis
dependency overrides) and reach the root-mounted health paths with absolute URLs,
because that client's base path is ``/api/v1``.
"""

import pytest
from httpx import AsyncClient

from mkobi.core.security import create_access_token, hash_password
from mkobi.db.repositories.user_repo import UserRepository
from mkobi.models.enums import UserRole
from tests.test_data_worker import FakeAsyncRedis

# The root-mounted health paths live outside the conftest client's /api/v1 base
# path, so they are requested as absolute URLs on the same test transport.
_HEALTH_URL = "http://testserver/health"
_DETAILED_HEALTH_URL = "http://testserver/health/detailed"


class TestHealthEndpoint:
    """Tests for basic health check endpoint."""

    async def test_health_endpoint_returns_200(self, async_client: AsyncClient) -> None:
        """GET /health returns 200 status code."""
        response = await async_client.get(_HEALTH_URL)
        assert response.status_code == 200

    async def test_health_endpoint_returns_healthy_status(
        self, async_client: AsyncClient
    ) -> None:
        """GET /health returns status 'healthy' when database is connected."""
        response = await async_client.get(_HEALTH_URL)
        data = response.json()
        assert data["status"] == "healthy"

    async def test_health_endpoint_returns_database_connected(
        self, async_client: AsyncClient
    ) -> None:
        """GET /health returns database 'connected' status."""
        response = await async_client.get(_HEALTH_URL)
        data = response.json()
        assert data["database"] == "connected"

    async def test_health_stays_exactly_two_keys(
        self, async_client: AsyncClient
    ) -> None:
        """/health keeps its exact two-key body; SECB-4 does not touch it."""
        response = await async_client.get(_HEALTH_URL)
        assert response.status_code == 200
        assert response.json() == {"status": "healthy", "database": "connected"}


class TestHealthUnhealthyIsProblemDetails:
    """The /health 503 body is RFC 9457 (CQ-107).

    A live database fault is impractical to induce against the shared test
    database, so the failing session is injected through the module-bound
    ``get_session`` the handler calls. This exercises the handler's real 503
    branch and the response it returns.
    """

    async def test_503_body_is_problem_details(
        self, async_client: AsyncClient, monkeypatch
    ) -> None:
        """A database failure answers 503 with the RFC 9457 member set."""
        import mkobi.app as app_module

        monkeypatch.setattr(app_module, "get_session", _failing_get_session)

        response = await async_client.get(_HEALTH_URL)

        assert response.status_code == 503
        # The handlers emit application/problem+json for every error; the 503
        # probe must match (docs/08-security/error-format.md).
        assert response.headers["content-type"].startswith("application/problem+json")

        body = response.json()
        assert body["type"] == "https://api.mkobi.com/errors/service_unavailable"
        assert body["title"] == "Service unavailable"
        assert body["status"] == 503
        assert body["detail"]
        assert body["code"] == "SERVICE_UNAVAILABLE"

    async def test_503_body_carries_no_driver_text(
        self, async_client: AsyncClient, monkeypatch
    ) -> None:
        """The raw driver exception text never reaches the probe body."""
        import mkobi.app as app_module

        monkeypatch.setattr(app_module, "get_session", _failing_get_session)

        response = await async_client.get(_HEALTH_URL)

        assert response.status_code == 503
        assert "SENTINEL-DRIVER-ENDPOINT-MUST-NOT-LEAK" not in response.text


class _FailingSession:
    """Async session double whose execute raises, modelling a database outage."""

    async def execute(self, *args, **kwargs):
        raise RuntimeError("SENTINEL-DRIVER-ENDPOINT-MUST-NOT-LEAK")

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc, tb):
        return False


def _failing_get_session():
    """Return a session whose query fails, driving the /health 503 branch."""
    return _FailingSession()


class TestHealthDetailedAuthorisation:
    """SECB-4: /health/detailed requires an administrator."""

    async def test_anonymous_caller_gets_401(self, async_client: AsyncClient) -> None:
        """An unauthenticated caller receives 401 via the RFC 7807 path."""
        response = await async_client.get(_DETAILED_HEALTH_URL)
        assert response.status_code == 401
        assert response.json()["code"] == "AUTHENTICATION_FAILED"

    async def test_authenticated_non_admin_gets_403(
        self, async_client: AsyncClient, async_db_session
    ) -> None:
        """An authenticated viewer receives 403 via the RFC 7807 path."""
        repo = UserRepository()
        viewer = await repo.create(
            db=async_db_session,
            email=f"health_viewer_{__import__('uuid').uuid4().hex[:8]}@example.com",
            password_hash=hash_password("ViewerPass123!"),
            role=UserRole.VIEWER,
        )
        await async_db_session.commit()
        token = create_access_token({"user_id": str(viewer.id), "email": viewer.email})

        response = await async_client.get(
            _DETAILED_HEALTH_URL,
            headers={"Authorization": f"Bearer {token}"},
        )
        assert response.status_code == 403
        assert response.json()["code"] == "INSUFFICIENT_PERMISSIONS"


class TestHealthDetailedEndpoint:
    """Tests for detailed health check endpoint (administrator)."""

    async def test_health_detailed_endpoint_returns_200(
        self, async_client: AsyncClient, auth_headers: dict[str, str]
    ) -> None:
        """GET /health/detailed returns 200 for an administrator."""
        response = await async_client.get(_DETAILED_HEALTH_URL, headers=auth_headers)
        assert response.status_code == 200

    async def test_health_detailed_endpoint_returns_healthy_status(
        self, async_client: AsyncClient, auth_headers: dict[str, str]
    ) -> None:
        """GET /health/detailed returns status 'healthy' when components are healthy."""
        response = await async_client.get(_DETAILED_HEALTH_URL, headers=auth_headers)
        data = response.json()
        assert data["status"] == "healthy"

    async def test_health_detailed_endpoint_returns_components(
        self, async_client: AsyncClient, auth_headers: dict[str, str]
    ) -> None:
        """GET /health/detailed returns component statuses without the bundle path."""
        response = await async_client.get(_DETAILED_HEALTH_URL, headers=auth_headers)
        data = response.json()

        assert "components" in data
        components = data["components"]

        assert "database" in components
        assert components["database"]["status"] == "connected"
        assert components["database"]["type"] == "postgresql"

        assert "static_files" in components
        assert components["static_files"]["status"] in {"available", "unavailable"}
        # The absolute filesystem path is no longer disclosed (SECB-4).
        assert "path" not in components["static_files"]

    async def test_admin_response_still_reports_all_components(
        self, async_client: AsyncClient, auth_headers: dict[str, str]
    ) -> None:
        """The reduced body still earns the endpoint's name: every component is present."""
        response = await async_client.get(_DETAILED_HEALTH_URL, headers=auth_headers)
        assert response.status_code == 200
        components = response.json()["components"]
        assert set(components) == {
            "database",
            "static_files",
            "redis",
            "stale_processing_reconciler",
            "reconciler_heartbeat",
        }


class TestDetailedHealthDeploymentRevision:
    """Task 517: one bounded deployment identity on admin /health/detailed.

    It is additive: the pinned component set and the exact two-key ``/health``
    body stay untouched, and the field carries no secret, path or per-request
    identifier.
    """

    async def test_detailed_reports_the_configured_revision(
        self, async_client: AsyncClient, auth_headers: dict[str, str]
    ) -> None:
        from mkobi.config import get_config

        response = await async_client.get(_DETAILED_HEALTH_URL, headers=auth_headers)

        assert response.status_code == 200
        data = response.json()
        assert data["revision"] == get_config().app.revision
        # The top-level shape is additive only.
        assert set(data) == {"status", "revision", "components"}

    async def test_detailed_revision_tracks_a_changed_identity(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """A non-default configured revision reaches the admin body verbatim."""
        import httpx

        import mkobi.app as app_module
        from mkobi.api.deps import require_admin_role
        from mkobi.config import get_config

        base = get_config()
        configured = base.model_copy(
            update={"app": base.app.model_copy(update={"revision": "sha-abc123"})}
        )
        monkeypatch.setattr(app_module, "get_config", lambda: configured)

        class _HealthySession:
            async def execute(self, *args, **kwargs):
                return None

            async def __aenter__(self):
                return self

            async def __aexit__(self, exc_type, exc, tb):
                return False

        monkeypatch.setattr(app_module, "get_session", lambda: _HealthySession())
        monkeypatch.setattr(
            app_module,
            "get_async_redis_client",
            lambda: _ReachableRedis(),
        )
        application = app_module.create_app()
        application.dependency_overrides[require_admin_role] = lambda: None
        transport = httpx.ASGITransport(app=application)
        async with httpx.AsyncClient(
            transport=transport, base_url="http://testserver"
        ) as client:
            response = await client.get(_DETAILED_HEALTH_URL)

        assert response.status_code == 200
        assert response.json()["revision"] == "sha-abc123"

    async def test_health_body_stays_two_keys_with_revision_present(
        self, async_client: AsyncClient
    ) -> None:
        response = await async_client.get(_HEALTH_URL)

        assert response.status_code == 200
        assert response.json() == {"status": "healthy", "database": "connected"}
        assert "revision" not in response.json()


class TestDeploymentRevisionSetting:
    """The bounded deployment identity setting is validated at its owner."""

    def test_revision_defaults_to_local_and_accepts_identifier_chars(
        self,
    ) -> None:
        from mkobi.config import AppSettings

        assert AppSettings().revision == "local"
        assert AppSettings(revision="sha-abc_1.2:3+4").revision == "sha-abc_1.2:3+4"

    @pytest.mark.parametrize(
        "bad_value",
        ["", "has space", "x" * 129, 'quote"x', "path/x", "line\nbreak"],
    )
    def test_revision_rejects_unbounded_or_label_unsafe_values(
        self, bad_value: str
    ) -> None:
        from pydantic import ValidationError

        from mkobi.config import AppSettings

        with pytest.raises(ValidationError):
            AppSettings(revision=bad_value)


class TestDetailedHealthReconcilerComponent:
    """The /health/detailed endpoint reports the reconciler component."""

    async def test_status_unknown_without_started_reconciler(
        self, async_client: AsyncClient, auth_headers: dict[str, str]
    ) -> None:
        """Before lifespan runs the component reports not_started, never a wrong state."""
        response = await async_client.get(_DETAILED_HEALTH_URL, headers=auth_headers)
        assert response.status_code == 200
        data = response.json()
        component = data["components"]["stale_processing_reconciler"]
        assert component["status"] == "not_started"
        assert component["lease_state"] == "unknown"
        assert component["last_success_at"] is None

    async def test_component_reflects_shared_state(
        self, async_client: AsyncClient, auth_headers: dict[str, str]
    ) -> None:
        """The component reflects the ReconcilerStatus published on app.state."""
        from datetime import UTC, datetime

        from mkobi.core.reconciler_lease import ReconcilerStatus
        from mkobi.main import app
        from mkobi.models.enums import ReconcilerLeaseState

        status = ReconcilerStatus()
        status.lease_state = ReconcilerLeaseState.UNPROTECTED
        status.last_success_at = datetime.now(UTC)
        status.record_success(0)
        app.state.reconciler_status = status

        response = await async_client.get(_DETAILED_HEALTH_URL, headers=auth_headers)
        assert response.status_code == 200
        component = response.json()["components"]["stale_processing_reconciler"]
        assert component["status"] == "ok"
        assert component["lease_state"] == "unprotected"
        assert component["last_success_at"] is not None
        assert component["last_swept_count"] == 0
        assert component["sweep_count"] >= 1

    async def test_component_reports_failed_count_from_a_sweep_tick(
        self, async_client: AsyncClient, auth_headers: dict[str, str]
    ) -> None:
        """A tick's failed-removal count is published beside the swept count.

        A tick that records a non-zero failure count must surface it in its own
        ``last_failed_count`` field, and the failure must NOT be folded into
        ``last_swept_count``: that field's contract is "work items disposed of".
        """
        from datetime import UTC, datetime

        from mkobi.core.reconciler_lease import ReconcilerStatus
        from mkobi.main import app
        from mkobi.models.enums import ReconcilerLeaseState

        status = ReconcilerStatus()
        status.lease_state = ReconcilerLeaseState.HOLDER
        status.last_success_at = datetime.now(UTC)
        # 4 work items disposed of, 3 real removal failures this tick.
        status.record_success(4, failed_count=3)
        app.state.reconciler_status = status

        response = await async_client.get(_DETAILED_HEALTH_URL, headers=auth_headers)
        assert response.status_code == 200
        component = response.json()["components"]["stale_processing_reconciler"]
        assert component["last_failed_count"] == 3
        assert component["last_swept_count"] == 4
        assert component["sweep_count"] >= 1

    async def test_component_reports_zero_failed_count_on_a_clean_tick(
        self, async_client: AsyncClient, auth_headers: dict[str, str]
    ) -> None:
        """A clean tick surfaces last_failed_count == 0 beside the swept count."""
        from datetime import UTC, datetime

        from mkobi.core.reconciler_lease import ReconcilerStatus
        from mkobi.main import app
        from mkobi.models.enums import ReconcilerLeaseState

        status = ReconcilerStatus()
        status.lease_state = ReconcilerLeaseState.HOLDER
        status.last_success_at = datetime.now(UTC)
        status.record_success(0)
        app.state.reconciler_status = status

        response = await async_client.get(_DETAILED_HEALTH_URL, headers=auth_headers)
        assert response.status_code == 200
        component = response.json()["components"]["stale_processing_reconciler"]
        assert component["last_failed_count"] == 0
        assert component["last_swept_count"] == 0

    async def test_component_publishes_settlement_counters_without_moving_the_sweep(
        self, async_client: AsyncClient, auth_headers: dict[str, str]
    ) -> None:
        """The settlement counters ride the existing component, apart from the sweep.

        A settlement is its own lifecycle event: it must be readable here, and
        it must not be folded into ``last_swept_count`` or ``sweep_count``.
        """
        from datetime import UTC, datetime

        from mkobi.core.reconciler_lease import ReconcilerStatus
        from mkobi.main import app
        from mkobi.models.enums import ReconcilerLeaseState

        status = ReconcilerStatus()
        status.lease_state = ReconcilerLeaseState.HOLDER
        status.last_success_at = datetime.now(UTC)
        status.record_success(7, failed_count=1)
        status.record_legacy_settlement(settled=3, terminal=2, busy=4, unsafe=5)
        app.state.reconciler_status = status

        response = await async_client.get(_DETAILED_HEALTH_URL, headers=auth_headers)
        assert response.status_code == 200
        component = response.json()["components"]["stale_processing_reconciler"]
        assert component["settled_count"] == 3
        assert component["terminal_count"] == 2
        assert component["busy_count"] == 4
        assert component["unsafe_count"] == 5
        assert component["last_swept_count"] == 7
        assert component["sweep_count"] == 1

    async def test_settlement_counters_start_at_zero(
        self, async_client: AsyncClient, auth_headers: dict[str, str]
    ) -> None:
        """A fresh snapshot publishes zeroed counters, never a missing field."""
        from mkobi.core.reconciler_lease import ReconcilerStatus
        from mkobi.main import app

        app.state.reconciler_status = ReconcilerStatus()

        response = await async_client.get(_DETAILED_HEALTH_URL, headers=auth_headers)
        assert response.status_code == 200
        component = response.json()["components"]["stale_processing_reconciler"]
        assert component["settled_count"] == 0
        assert component["terminal_count"] == 0
        assert component["busy_count"] == 0
        assert component["unsafe_count"] == 0
        assert component["locks_reclaimed_count"] == 0
        assert component["locks_busy_count"] == 0
        assert component["locks_unsafe_count"] == 0

    async def test_lock_retirement_counters_ride_the_existing_component(
        self, async_client: AsyncClient, auth_headers: dict[str, str]
    ) -> None:
        """Lock totals are published on the same component, apart from delivery."""
        from datetime import UTC, datetime

        from mkobi.core.reconciler_lease import ReconcilerStatus
        from mkobi.main import app
        from mkobi.models.enums import ReconcilerLeaseState

        status = ReconcilerStatus()
        status.lease_state = ReconcilerLeaseState.HOLDER
        status.last_success_at = datetime.now(UTC)
        status.record_success(2, failed_count=1)
        status.record_legacy_settlement(settled=1, terminal=1, busy=2, unsafe=3)
        status.record_lock_retirement(reclaimed=4, busy=5, unsafe=6)
        app.state.reconciler_status = status

        response = await async_client.get(_DETAILED_HEALTH_URL, headers=auth_headers)
        assert response.status_code == 200
        components = response.json()["components"]
        # The component set is unchanged by the counters: they extend the
        # existing reconciler component, beside the holder-bound heartbeat.
        assert set(components) == {
            "database",
            "static_files",
            "redis",
            "stale_processing_reconciler",
            "reconciler_heartbeat",
        }
        component = components["stale_processing_reconciler"]
        assert component["locks_reclaimed_count"] == 4
        assert component["locks_busy_count"] == 5
        assert component["locks_unsafe_count"] == 6
        # The delivery counters keep their own totals.
        assert component["settled_count"] == 1
        assert component["busy_count"] == 2
        assert component["unsafe_count"] == 3


class TestDetailedHealthCapacityObservation:
    """The staging-capacity observation rides the existing reconciler component.

    The component set is pinned, so the capacity numbers are published as a
    nested record on ``stale_processing_reconciler`` rather than a component of
    their own. These cases pin that placement, the serialized fields, and the
    fact that the request path's refusal updates the published total.
    """

    async def test_component_set_is_unchanged_and_capacity_serializes(
        self, async_client: AsyncClient, auth_headers: dict[str, str]
    ) -> None:
        response = await async_client.get(_DETAILED_HEALTH_URL, headers=auth_headers)
        assert response.status_code == 200
        components = response.json()["components"]
        assert set(components) == {
            "database",
            "static_files",
            "redis",
            "stale_processing_reconciler",
            "reconciler_heartbeat",
        }
        capacity_component = components["stale_processing_reconciler"]["capacity"]
        assert set(capacity_component) == {
            "observed_free_bytes",
            "last_required_bytes",
            "effective_reserve_bytes",
            "refusal_count",
            "staged_bytes",
            "budget_bytes",
            "budget_reserved_bytes",
            "budget_refusal_count",
            "budget_probe_failures",
        }
        assert isinstance(capacity_component["refusal_count"], int)
        assert isinstance(capacity_component["budget_refusal_count"], int)
        assert isinstance(capacity_component["budget_probe_failures"], int)

    async def test_capacity_is_published_before_the_reconciler_starts(
        self, async_client: AsyncClient, auth_headers: dict[str, str]
    ) -> None:
        """Capacity is process-wide request-path state; it needs no started loop."""
        from mkobi.main import app

        app.state.reconciler_status = None

        response = await async_client.get(_DETAILED_HEALTH_URL, headers=auth_headers)
        assert response.status_code == 200
        component = response.json()["components"]["stale_processing_reconciler"]
        assert component["status"] == "not_started"
        assert component["capacity"]["refusal_count"] >= 0

    async def test_capacity_fields_publish_the_last_observation(
        self,
        async_client: AsyncClient,
        auth_headers: dict[str, str],
        tmp_path,
        monkeypatch,
    ) -> None:
        """The published numbers are the ones the last admission decision saw."""
        from types import SimpleNamespace

        from mkobi.utils import staging_capacity

        monkeypatch.setattr(
            staging_capacity.shutil,
            "disk_usage",
            lambda _path: SimpleNamespace(total=4242, used=0, free=4242),
        )
        staging_capacity.require_capacity(
            tmp_path,
            111,
            222,
            budget_bytes=1000,
            staged_bytes=333,
            reservation_bytes=44,
            log_bytes=55,
        )
        expected = staging_capacity.capacity_observation()

        response = await async_client.get(_DETAILED_HEALTH_URL, headers=auth_headers)
        assert response.status_code == 200
        component = response.json()["components"]["stale_processing_reconciler"]
        assert component["capacity"] == {
            "observed_free_bytes": 4242,
            "last_required_bytes": 111,
            "effective_reserve_bytes": 222,
            "refusal_count": expected.refusal_count,
            "staged_bytes": 333,
            "budget_bytes": 1000,
            "budget_reserved_bytes": 99,
            "budget_refusal_count": expected.budget_refusal_count,
            "budget_probe_failures": expected.budget_probe_failures,
        }

    async def test_a_capacity_refusal_increments_the_published_count(
        self,
        async_client: AsyncClient,
        auth_headers: dict[str, str],
        tmp_path,
        monkeypatch,
    ) -> None:
        """A refusal by the request path is visible on the existing surface."""
        from types import SimpleNamespace

        import pytest

        from mkobi.utils import staging_capacity
        from mkobi.utils.exceptions import AppException

        before = staging_capacity.capacity_observation().refusal_count
        monkeypatch.setattr(
            staging_capacity.shutil,
            "disk_usage",
            lambda _path: SimpleNamespace(total=256, used=0, free=256),
        )
        with pytest.raises(AppException):
            staging_capacity.require_capacity(tmp_path, 1000, 0)

        response = await async_client.get(_DETAILED_HEALTH_URL, headers=auth_headers)
        assert response.status_code == 200
        capacity_component = response.json()["components"][
            "stale_processing_reconciler"
        ]["capacity"]
        assert capacity_component["refusal_count"] == before + 1
        assert capacity_component["observed_free_bytes"] == 256
        assert capacity_component["last_required_bytes"] == 1000
        assert capacity_component["effective_reserve_bytes"] == 0

    async def test_a_budget_refusal_moves_only_the_budget_counter(
        self,
        async_client: AsyncClient,
        auth_headers: dict[str, str],
        tmp_path,
        monkeypatch,
    ) -> None:
        """The aggregate refusal is counted apart from the free-space refusal."""
        from types import SimpleNamespace

        import pytest

        from mkobi.utils import staging_capacity
        from mkobi.utils.exceptions import AppException

        before = staging_capacity.capacity_observation()
        monkeypatch.setattr(
            staging_capacity.shutil,
            "disk_usage",
            lambda _path: SimpleNamespace(total=10_000, used=0, free=10_000),
        )
        with pytest.raises(AppException):
            staging_capacity.require_capacity(
                tmp_path, 1, 0, budget_bytes=100, staged_bytes=1000
            )

        response = await async_client.get(_DETAILED_HEALTH_URL, headers=auth_headers)
        assert response.status_code == 200
        component = response.json()["components"]["stale_processing_reconciler"][
            "capacity"
        ]
        assert component["budget_refusal_count"] == before.budget_refusal_count + 1
        assert component["refusal_count"] == before.refusal_count
        assert component["staged_bytes"] == 1000
        assert component["budget_bytes"] == 100


class TestDetailedHealthMultipartSpoolObservation:
    """The multipart parser-slot occupancy rides the same reconciler component.

    The component set is pinned, so the slot numbers are published as a sibling
    sub-record of ``capacity`` rather than a component of their own. These cases
    pin the placement, the four fields, both ``detailed_health_check`` branches,
    and the equality of the published ``in_use``/``slots`` with the values the
    upload guard enforces (read through the same ``limiter_for`` accessor).
    """

    async def test_component_set_is_unchanged_and_the_spool_record_serializes(
        self, async_client: AsyncClient, auth_headers: dict[str, str]
    ) -> None:
        response = await async_client.get(_DETAILED_HEALTH_URL, headers=auth_headers)
        assert response.status_code == 200
        components = response.json()["components"]
        assert set(components) == {
            "database",
            "static_files",
            "redis",
            "stale_processing_reconciler",
            "reconciler_heartbeat",
        }
        spool_component = components["stale_processing_reconciler"]["multipart_spool"]
        assert set(spool_component) == {"slots", "in_use", "refusals", "peak_in_use"}
        assert all(isinstance(value, int) for value in spool_component.values())
        assert spool_component["slots"] >= 1
        assert 0 <= spool_component["peak_in_use"] <= spool_component["slots"]
        assert spool_component["in_use"] <= spool_component["slots"]

    async def test_the_spool_record_is_published_before_the_reconciler_starts(
        self, async_client: AsyncClient, auth_headers: dict[str, str]
    ) -> None:
        """Slot occupancy is process-wide request-path state; it needs no loop."""
        from mkobi.main import app

        app.state.reconciler_status = None

        response = await async_client.get(_DETAILED_HEALTH_URL, headers=auth_headers)
        assert response.status_code == 200
        component = response.json()["components"]["stale_processing_reconciler"]
        assert component["status"] == "not_started"
        assert set(component["multipart_spool"]) == {
            "slots",
            "in_use",
            "refusals",
            "peak_in_use",
        }

    async def test_the_published_record_equals_the_enforced_limiter_state(
        self, async_client: AsyncClient, auth_headers: dict[str, str]
    ) -> None:
        """``in_use``/``slots`` are the limiter's own values, not a second copy."""
        from mkobi.api.multipart_spool_slots import limiter_for
        from mkobi.main import app

        limiter = limiter_for(app)
        before = limiter.observation()
        held = 0
        try:
            while limiter.try_acquire():
                held += 1
            assert held == limiter.slots

            response = await async_client.get(
                _DETAILED_HEALTH_URL, headers=auth_headers
            )
            assert response.status_code == 200
            published = response.json()["components"]["stale_processing_reconciler"][
                "multipart_spool"
            ]

            assert published["slots"] == limiter.slots
            assert published["in_use"] == limiter.in_use == limiter.slots
            assert published["refusals"] == limiter.refusals
            assert published["peak_in_use"] == limiter.peak_in_use
            assert published["peak_in_use"] <= published["slots"]
            # Saturation refuses the next admission and advances the cumulative
            # refusal total; the peak is a high-water mark and does not move.
            saturated_refusals = limiter.refusals
            assert limiter.try_acquire() is False
            assert limiter.observation().refusals == saturated_refusals + 1
        finally:
            for _ in range(held):
                limiter.release()

        response = await async_client.get(_DETAILED_HEALTH_URL, headers=auth_headers)
        published = response.json()["components"]["stale_processing_reconciler"][
            "multipart_spool"
        ]
        assert published["in_use"] == 0
        assert published["peak_in_use"] == published["slots"]
        assert published["refusals"] >= before.refusals + 1


class TestDetailedHealthRedisComponent:
    """The redis component reports a degraded Redis without moving liveness."""

    async def test_redis_down_reported_and_liveness_unchanged(
        self, async_client: AsyncClient, auth_headers: dict[str, str], monkeypatch
    ) -> None:
        """A Redis outage is reported on /health/detailed without moving liveness (DP-1)."""
        import mkobi.app as app_module

        # app.py imports the factory into its own namespace; patch it there so
        # the autouse conftest fixture (which targets the redis_client module)
        # does not reach the handler.
        monkeypatch.setattr(
            app_module, "get_async_redis_client", lambda: _UnreachableRedis()
        )

        response = await async_client.get(_DETAILED_HEALTH_URL, headers=auth_headers)
        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "healthy"
        redis_component = data["components"]["redis"]
        assert redis_component["status"] == "disconnected"
        assert redis_component["type"] == "redis"
        # The raw driver exception text is no longer disclosed (SECB-4).
        assert "error" not in redis_component

    async def test_redis_healthy_reported(
        self, async_client: AsyncClient, auth_headers: dict[str, str], monkeypatch
    ) -> None:
        """A reachable Redis is reported connected, so the degraded test cannot pass by accident."""
        import mkobi.app as app_module

        monkeypatch.setattr(
            app_module, "get_async_redis_client", lambda: _ReachableRedis()
        )

        response = await async_client.get(_DETAILED_HEALTH_URL, headers=auth_headers)
        assert response.status_code == 200
        redis_component = response.json()["components"]["redis"]
        assert redis_component["status"] == "connected"
        assert redis_component["type"] == "redis"

    async def test_health_stays_two_key_shape_when_redis_down(
        self, async_client: AsyncClient, monkeypatch
    ) -> None:
        """/health keeps its exact two-key shape while Redis is unreachable."""
        import mkobi.app as app_module

        monkeypatch.setattr(
            app_module, "get_async_redis_client", lambda: _UnreachableRedis()
        )

        response = await async_client.get(_HEALTH_URL)
        assert response.status_code == 200
        assert response.json() == {"status": "healthy", "database": "connected"}

    async def test_database_failure_hides_driver_error(
        self, async_client: AsyncClient, auth_headers: dict[str, str], monkeypatch
    ) -> None:
        """A database failure reports the component without the raw driver text."""
        import mkobi.app as app_module

        class _FailingSession:
            async def execute(self, *args, **kwargs):
                raise RuntimeError("SENTINEL-DRIVER-ENDPOINT-MUST-NOT-LEAK")

            async def __aenter__(self):
                return self

            async def __aexit__(self, exc_type, exc, tb):
                return False

        def failing_get_session():
            return _FailingSession()

        monkeypatch.setattr(app_module, "get_session", failing_get_session)

        response = await async_client.get(_DETAILED_HEALTH_URL, headers=auth_headers)
        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "unhealthy"
        database_component = data["components"]["database"]
        assert database_component["status"] == "disconnected"
        assert "error" not in database_component
        assert "SENTINEL-DRIVER-ENDPOINT-MUST-NOT-LEAK" not in response.text

    async def test_existing_components_survive_alongside_redis(
        self, async_client: AsyncClient, auth_headers: dict[str, str], monkeypatch
    ) -> None:
        """The database, static_files and reconciler components still compose with redis."""
        import mkobi.app as app_module

        monkeypatch.setattr(
            app_module, "get_async_redis_client", lambda: _ReachableRedis()
        )

        response = await async_client.get(_DETAILED_HEALTH_URL, headers=auth_headers)
        assert response.status_code == 200
        components = response.json()["components"]
        assert components["database"]["status"] == "connected"
        assert components["database"]["type"] == "postgresql"
        assert components["static_files"]["status"] in {"available", "unavailable"}
        assert "path" not in components["static_files"]
        assert "stale_processing_reconciler" in components
        assert components["redis"]["status"] == "connected"

    async def test_health_poll_uses_shared_client_without_closing_it(
        self, async_client: AsyncClient, auth_headers: dict[str, str], monkeypatch
    ) -> None:
        """A health poll pings the process-wide client and does not close it.

        The client is shared across requests and closed once at lifespan
        teardown, so a poll must not release the pooled connections every later
        request depends on. This replaces the former per-poll close contract:
        pinging proves the poll observed the shared client, and an empty close
        list proves it left it open.
        """
        import mkobi.app as app_module

        closed: list[bool] = []
        probe = _ReachableRedis()
        probe.close_calls = closed

        monkeypatch.setattr(app_module, "get_async_redis_client", lambda: probe)

        response = await async_client.get(_DETAILED_HEALTH_URL, headers=auth_headers)
        assert response.status_code == 200
        assert response.json()["components"]["redis"]["status"] == "connected"
        assert closed == [], "a health poll must not close the shared client"


class TestHealthWithRedisDown:
    """A Redis outage must not drag down /health or the overall detailed status."""

    async def test_health_still_healthy_when_redis_down(
        self, async_client: AsyncClient, auth_headers: dict[str, str], monkeypatch
    ) -> None:
        """/health stays 200 with database connected even if Redis cannot be reached."""
        import mkobi.app as app_module
        import mkobi.core.redis_client as redis_client_module

        monkeypatch.setattr(
            app_module, "get_async_redis_client", lambda: _UnreachableRedis()
        )
        monkeypatch.setattr(
            redis_client_module, "get_async_redis_client", lambda: _UnreachableRedis()
        )

        response = await async_client.get(_HEALTH_URL)
        assert response.status_code == 200
        assert response.json() == {"status": "healthy", "database": "connected"}

        detailed = await async_client.get(_DETAILED_HEALTH_URL, headers=auth_headers)
        assert detailed.status_code == 200
        assert detailed.json()["status"] == "healthy"
        assert detailed.json()["components"]["database"]["status"] == "connected"


class _UnreachableRedis:
    """Async Redis double whose every command raises, modelling an outage."""

    async def set(self, *args, **kwargs):
        raise OSError("redis unavailable")

    async def eval(self, *args, **kwargs):
        raise OSError("redis unavailable")

    async def ping(self, *args, **kwargs):
        raise OSError("redis unavailable")

    async def aclose(self) -> None:
        pass


class _ReachableRedis:
    """Async Redis double that answers ping, modelling a reachable Redis.

    ``close_calls`` can be pointed at a list by the caller so a test can observe
    that the handler closed the client it built.
    """

    def __init__(self, close_calls: list[bool] | None = None) -> None:
        self.close_calls = close_calls

    async def ping(self, *args, **kwargs) -> bool:
        return True

    async def aclose(self) -> None:
        if self.close_calls is not None:
            self.close_calls.append(True)


class _SharedHeartbeatRedis(FakeAsyncRedis):
    """In-memory async Redis shared by two simulated replicas.

    Extends the lease test double with a ``ping`` (the detailed handler pings the
    shared client) so a single instance can back both the lease and the health
    read.
    """

    async def ping(self, *args, **kwargs) -> bool:
        return True


class TestDetailedHealthReconcilerHeartbeat:
    """The aggregate heartbeat is holder-bound and deployment-wide."""

    @staticmethod
    async def _publish_holder(shared, holder_id: str, *, sweep: int = 0):
        """Take the lease for one simulated replica and publish its heartbeat."""
        from datetime import UTC, datetime

        from mkobi.core.reconciler_lease import ReconcilerLease, ReconcilerStatus
        from mkobi.models.enums import LeaseAcquisitionResult, ReconcilerLeaseState

        lease = ReconcilerLease(shared, holder_id=holder_id)
        assert await lease.acquire() == LeaseAcquisitionResult.ACQUIRED
        status = ReconcilerStatus()
        status.lease_state = ReconcilerLeaseState.HOLDER
        status.last_success_at = datetime.now(UTC)
        status.record_success(sweep)
        assert await lease.publish_heartbeat(status) is True
        return lease, status

    async def test_either_replica_sees_the_same_current_holder(
        self, async_client: AsyncClient, auth_headers: dict[str, str], monkeypatch
    ) -> None:
        """Both admin responses read the same current holder from shared Redis."""
        import mkobi.app as app_module

        shared = _SharedHeartbeatRedis()
        lease, _status = await self._publish_holder(shared, "replica-a")

        monkeypatch.setattr(app_module, "get_async_redis_client", lambda: shared)

        first = await async_client.get(_DETAILED_HEALTH_URL, headers=auth_headers)
        second = await async_client.get(_DETAILED_HEALTH_URL, headers=auth_headers)
        assert first.status_code == 200
        assert second.status_code == 200

        first_component = first.json()["components"]["reconciler_heartbeat"]
        second_component = second.json()["components"]["reconciler_heartbeat"]
        assert first_component["status"] == "live"
        assert first_component["holder_id"] == lease.holder_id
        # Either replica's response reports the same current holder.
        assert second_component["holder_id"] == first_component["holder_id"]
        assert first_component["last_success_at"] is not None
        assert first_component["age_seconds"] is not None

    async def test_lease_turnover_cannot_refresh_previous_holder(
        self, async_client: AsyncClient, auth_headers: dict[str, str], monkeypatch
    ) -> None:
        """A previous holder cannot refresh its record after ownership turns over."""
        from datetime import UTC, datetime

        import mkobi.app as app_module
        from mkobi.core.reconciler_lease import (
            HEARTBEAT_KEY,
            HOLDER_KEY,
            LEASE_KEY,
            ReconcilerLease,
            ReconcilerStatus,
        )
        from mkobi.models.enums import (
            LeaseAcquisitionResult,
            ReconcilerLeaseState,
        )

        shared = _SharedHeartbeatRedis()
        # Replica A holds the lease and publishes a record.
        lease_a = ReconcilerLease(shared, holder_id="replica-a")
        assert await lease_a.acquire() == LeaseAcquisitionResult.ACQUIRED
        status_a = ReconcilerStatus()
        status_a.lease_state = ReconcilerLeaseState.HOLDER
        status_a.last_success_at = datetime.now(UTC)
        status_a.record_success(0)
        assert await lease_a.publish_heartbeat(status_a) is True
        stale_payload = shared._data[HEARTBEAT_KEY]

        # A's lease and holder key lapse; B wins the lease. The heartbeat record
        # from A may still exist briefly (its own short TTL has not elapsed).
        shared._data.pop(LEASE_KEY, None)
        shared._data.pop(HOLDER_KEY, None)
        lease_b = ReconcilerLease(shared, holder_id="replica-b")
        assert await lease_b.acquire() == LeaseAcquisitionResult.ACQUIRED

        # A still believes it holds its token, but its holder id is no longer the
        # owner, so the owner-checked write is refused and the record is untouched.
        assert await lease_a.publish_heartbeat(status_a) is False
        assert shared._data[HEARTBEAT_KEY] == stale_payload

        monkeypatch.setattr(app_module, "get_async_redis_client", lambda: shared)
        response = await async_client.get(_DETAILED_HEALTH_URL, headers=auth_headers)
        assert response.status_code == 200
        component = response.json()["components"]["reconciler_heartbeat"]
        # The record is bound to A, but B is the current owner: not live.
        assert component["status"] == "stale"
        assert component["holder_id"] == "replica-b"
        assert component["last_success_at"] is None
        assert component["last_tick_at"] is None

        # Once B publishes its own record, the aggregate is live again.
        status_b = ReconcilerStatus()
        status_b.lease_state = ReconcilerLeaseState.HOLDER
        status_b.last_success_at = datetime.now(UTC)
        status_b.record_success(0)
        assert await lease_b.publish_heartbeat(status_b) is True
        response = await async_client.get(_DETAILED_HEALTH_URL, headers=auth_headers)
        component = response.json()["components"]["reconciler_heartbeat"]
        assert component["status"] == "live"
        assert component["holder_id"] == "replica-b"

    async def test_partial_sweep_does_not_look_like_full_success(
        self, async_client: AsyncClient, auth_headers: dict[str, str], monkeypatch
    ) -> None:
        """A partial tick publishes the attempt and failures, not full success."""
        import mkobi.app as app_module
        from mkobi.core.reconciler_lease import ReconcilerLease, ReconcilerStatus
        from mkobi.models.enums import (
            LeaseAcquisitionResult,
            ReconcilerLeaseState,
            ReconcilerOperation,
        )

        shared = _SharedHeartbeatRedis()
        lease = ReconcilerLease(shared, holder_id="replica-a")
        assert await lease.acquire() == LeaseAcquisitionResult.ACQUIRED
        status = ReconcilerStatus()
        status.lease_state = ReconcilerLeaseState.HOLDER
        # One operation succeeded, a sibling failed: no record_success().
        status.record_operation(
            ReconcilerOperation.CLEANUP_STALE_TEMP_FILES, ok=True, count=2
        )
        status.record_operation(
            ReconcilerOperation.CLEANUP_STALE_PROCESSING_LOGS,
            ok=False,
            error_category="RuntimeError",
        )
        assert await lease.publish_heartbeat(status) is True

        monkeypatch.setattr(app_module, "get_async_redis_client", lambda: shared)
        response = await async_client.get(_DETAILED_HEALTH_URL, headers=auth_headers)
        component = response.json()["components"]["reconciler_heartbeat"]
        assert component["status"] == "live"
        assert component["last_tick_at"] is not None
        # A partial sweep must not look like full success.
        assert component["last_success_at"] is None
        operations = component["operations"]
        assert operations["cleanup_stale_temp_files"]["ok"] is True
        assert operations["cleanup_stale_processing_logs"]["ok"] is False
        assert (
            operations["cleanup_stale_processing_logs"]["error_category"]
            == "RuntimeError"
        )

    async def test_redis_unavailable_retains_replica_diagnostics(
        self, async_client: AsyncClient, auth_headers: dict[str, str], monkeypatch
    ) -> None:
        """On a Redis outage the aggregate is unavailable and local state is kept."""
        from datetime import UTC, datetime

        import mkobi.app as app_module
        from mkobi.core.reconciler_lease import ReconcilerStatus
        from mkobi.main import app
        from mkobi.models.enums import ReconcilerLeaseState

        status = ReconcilerStatus()
        status.lease_state = ReconcilerLeaseState.HOLDER
        status.last_success_at = datetime.now(UTC)
        status.record_success(0)
        app.state.reconciler_status = status

        monkeypatch.setattr(
            app_module, "get_async_redis_client", lambda: _UnreachableRedis()
        )

        response = await async_client.get(_DETAILED_HEALTH_URL, headers=auth_headers)
        assert response.status_code == 200
        data = response.json()
        # Overall liveness stays database-only.
        assert data["status"] == "healthy"
        assert data["components"]["reconciler_heartbeat"]["status"] == "unavailable"
        # Local replica diagnostics are retained, not replaced by the aggregate.
        local = data["components"]["stale_processing_reconciler"]
        assert local["lease_state"] == "holder"
        assert local["last_success_at"] is not None
        assert local["sweep_count"] >= 1
