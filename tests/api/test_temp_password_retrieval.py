"""Tests for the one-time temporary password retrieval endpoint.

The credential's plaintext lives in the issuing process's memory; Redis holds an
opaque locator. These tests assert the HTTP contract from that arrangement and
inspect the Redis double directly to prove no password is written to it.

The credential-bearing ``GET /admin/temp-passwords/{retrieval_token}`` operation
was retired (task 287): the handle is only ever accepted in the POST body. The
retired path is asserted uncallable and absent from the published contract, and
a request carrying a live handle in the path is proven to leave no copy of it in
the application log.
"""

import asyncio
import logging
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from fastapi import status
from httpx import AsyncClient

from mkobi.app import API_PREFIX
from mkobi.core.temp_password_store import (
    _LOCATOR_KEY_PREFIX,
    _LOCATOR_MARKER,
    TempPasswordHolder,
    TempPasswordStore,
)
from mkobi.main import app
from mkobi.models.enums import ErrorCode


class _FaultingRedis:
    """Locator registry whose claim always faults."""

    async def getdel(self, key: str) -> str | None:
        raise RuntimeError("redis unavailable")


def _make_faulting_store() -> TempPasswordStore:
    """Build a real TempPasswordStore over a faulting Redis client."""
    return TempPasswordStore(_FaultingRedis())


class _PublishFaultRedis:
    """Locator registry that accepts claims but refuses publication."""

    def __init__(self) -> None:
        self.data: dict[str, str] = {}

    async def set(self, key: str, value: str, ex: int | None = None) -> None:
        raise RuntimeError("redis unavailable")

    async def getdel(self, key: str) -> str | None:
        return self.data.pop(key, None)


async def _create_admin(async_db_session, email: str) -> tuple[UUID, str]:
    """Create an administrator and return its id and a bearer token."""
    from mkobi.core.security import create_access_token, hash_password
    from mkobi.db.repositories.user_repo import UserRepository
    from mkobi.models.enums import UserRole

    user = await UserRepository().create(
        db=async_db_session,
        email=email,
        password_hash=hash_password("AdminPass123!"),
        role=UserRole.ADMIN,
    )
    await async_db_session.commit()
    token = create_access_token({"user_id": str(user.id), "email": user.email})
    return user.id, token


def _fixture_store() -> TempPasswordStore:
    """Return the store the endpoint dependency used for this test."""
    store: TempPasswordStore = app.state.temp_password_store
    return store


class TestTempPasswordRetrievalEndpoint:
    """Tests for one-time temporary password retrieval endpoint."""

    async def test_retrieve_temp_password_success(
        self, async_client: AsyncClient, async_db_session
    ) -> None:
        """Test admin can retrieve a temporary password with valid token."""
        _, admin_token = await _create_admin(
            async_db_session, f"admin_retrieval_{uuid4().hex[:8]}@example.com"
        )

        temp_password = "TempPass123!@#ABC"
        retrieval_token = f"test_retrieval_token_{uuid4().hex}"

        assert await _fixture_store().store(retrieval_token, temp_password) is True

        response = await async_client.post(
            "/admin/temp-passwords",
            headers={"Authorization": f"Bearer {admin_token}"},
            json={"retrieval_token": retrieval_token},
        )
        assert response.status_code == status.HTTP_200_OK
        assert response.json()["temp_password"] == temp_password

    async def test_retrieve_temp_password_nonexistent_token(
        self, async_client: AsyncClient, async_db_session
    ) -> None:
        """Test retrieving with nonexistent token returns 404."""
        _, admin_token = await _create_admin(
            async_db_session, f"admin_nonexistent_{uuid4().hex[:8]}@example.com"
        )

        response = await async_client.post(
            "/admin/temp-passwords",
            headers={"Authorization": f"Bearer {admin_token}"},
            json={"retrieval_token": "nonexistent_token_12345"},
        )
        assert response.status_code == status.HTTP_404_NOT_FOUND
        body = response.json()
        # RFC 9457 format: check detail field, not error
        assert "detail" in body
        assert "not found" in body["detail"].lower()

    async def test_retrieve_temp_password_single_use(
        self, async_client: AsyncClient, async_db_session
    ) -> None:
        """Test that temp password can only be retrieved once."""
        _, admin_token = await _create_admin(
            async_db_session, f"admin_single_use_{uuid4().hex[:8]}@example.com"
        )

        temp_password = "OneTimeOnlyPass!"
        retrieval_token = f"single_use_token_{uuid4().hex}"
        await _fixture_store().store(retrieval_token, temp_password)

        response1 = await async_client.post(
            "/admin/temp-passwords",
            headers={"Authorization": f"Bearer {admin_token}"},
            json={"retrieval_token": retrieval_token},
        )
        assert response1.status_code == status.HTTP_200_OK
        assert response1.json()["temp_password"] == temp_password

        # Second retrieval sees a spent locator and an empty holder entry.
        response2 = await async_client.post(
            "/admin/temp-passwords",
            headers={"Authorization": f"Bearer {admin_token}"},
            json={"retrieval_token": retrieval_token},
        )
        assert response2.status_code == status.HTTP_404_NOT_FOUND
        body = response2.json()
        assert "detail" in body
        assert "not found" in body["detail"].lower()

    async def test_retrieve_temp_password_non_admin_forbidden(
        self, async_client: AsyncClient, async_db_session
    ) -> None:
        """Test non-admin user cannot access temp password retrieval endpoint."""
        from mkobi.core.security import create_access_token, hash_password
        from mkobi.db.repositories.user_repo import UserRepository
        from mkobi.models.enums import UserRole

        viewer_user = await UserRepository().create(
            db=async_db_session,
            email=f"viewer_retrieval_{uuid4().hex[:8]}@example.com",
            password_hash=hash_password("ViewerPass123!"),
            role=UserRole.VIEWER,
        )
        await async_db_session.commit()

        viewer_token = create_access_token({
            "user_id": str(viewer_user.id),
            "email": viewer_user.email,
        })

        response = await async_client.post(
            "/admin/temp-passwords",
            headers={"Authorization": f"Bearer {viewer_token}"},
            json={"retrieval_token": "some_token"},
        )
        assert response.status_code == status.HTTP_403_FORBIDDEN

    async def test_retrieve_temp_password_expired_token(
        self, async_client: AsyncClient, async_db_session
    ) -> None:
        """An expired handle returns 404.

        The locator is gone in production once its Redis TTL elapses, so the
        observable state is the same as a handle that was never issued.
        """
        _, admin_token = await _create_admin(
            async_db_session, f"admin_expired_{uuid4().hex[:8]}@example.com"
        )

        expired_token = str(uuid4())

        response = await async_client.post(
            "/admin/temp-passwords",
            headers={"Authorization": f"Bearer {admin_token}"},
            json={"retrieval_token": expired_token},
        )
        assert response.status_code == status.HTTP_404_NOT_FOUND
        body = response.json()
        assert "detail" in body
        assert "not found" in body["detail"].lower()

    async def test_previous_process_handle_returns_404(
        self, async_client: AsyncClient, async_db_session
    ) -> None:
        """A locator with no local plaintext behind it is not found.

        This is the documented cost of issuer locality: the process that minted
        the credential is gone, so its memory is gone too.
        """
        _, admin_token = await _create_admin(
            async_db_session, f"admin_prev_proc_{uuid4().hex[:8]}@example.com"
        )
        retrieval_token = f"previous_process_{uuid4().hex}"
        # Only the Redis locator survives; the fixture holder stays empty.
        app.state.mock_redis._data[f"{_LOCATOR_KEY_PREFIX}{retrieval_token}"] = (
            _LOCATOR_MARKER
        )

        response = await async_client.post(
            "/admin/temp-passwords",
            headers={"Authorization": f"Bearer {admin_token}"},
            json={"retrieval_token": retrieval_token},
        )

        assert response.status_code == status.HTTP_404_NOT_FOUND
        assert (
            f"{_LOCATOR_KEY_PREFIX}{retrieval_token}" not in app.state.mock_redis._data
        )

    async def test_retrieve_temp_password_store_fault_returns_503(
        self, async_client: AsyncClient, async_db_session
    ) -> None:
        """A store fault must answer 503, never 404.

        An unreachable store and a spent handle are different states; collapsing
        them would let a retry loop against a 404 be mistaken for an outage.
        """
        from mkobi.api.deps import get_temp_password_store

        _, admin_token = await _create_admin(
            async_db_session, f"admin_store_fault_{uuid4().hex[:8]}@example.com"
        )

        app.dependency_overrides[get_temp_password_store] = _make_faulting_store
        try:
            response = await async_client.post(
                "/admin/temp-passwords",
                headers={"Authorization": f"Bearer {admin_token}"},
                json={"retrieval_token": "some_token"},
            )
        finally:
            app.dependency_overrides.pop(get_temp_password_store, None)

        assert response.status_code == status.HTTP_503_SERVICE_UNAVAILABLE
        body = response.json()
        assert body["code"] == "SERVICE_UNAVAILABLE"
        assert body["title"] == "Service unavailable"
        assert response.status_code != status.HTTP_404_NOT_FOUND

    async def test_retrieve_via_post_body(
        self, async_client: AsyncClient, async_db_session
    ) -> None:
        """The POST returns the password and keeps the handle out of the URL."""
        _, admin_token = await _create_admin(
            async_db_session, f"admin_post_{uuid4().hex[:8]}@example.com"
        )

        temp_password = "PostBodyPass123"
        retrieval_token = f"post_body_token_{uuid4().hex}"
        await _fixture_store().store(retrieval_token, temp_password)

        response = await async_client.post(
            "/admin/temp-passwords",
            headers={"Authorization": f"Bearer {admin_token}"},
            json={"retrieval_token": retrieval_token},
        )

        assert response.status_code == status.HTTP_200_OK
        assert response.json()["temp_password"] == temp_password
        # The handle must not have travelled in the request line.
        assert retrieval_token not in str(response.request.url)

    async def test_retired_get_path_answers_not_found(
        self, async_client: AsyncClient, async_db_session
    ) -> None:
        """The retired credential GET cannot retrieve a stored password."""
        _, admin_token = await _create_admin(
            async_db_session, f"admin_legacy_{uuid4().hex[:8]}@example.com"
        )

        temp_password = "LegacyGetPass123"
        retrieval_token = f"legacy_get_token_{uuid4().hex}"
        await _fixture_store().store(retrieval_token, temp_password)

        response = await async_client.get(
            f"/admin/temp-passwords/{retrieval_token}",
            headers={"Authorization": f"Bearer {admin_token}"},
        )

        assert response.status_code in (
            status.HTTP_404_NOT_FOUND,
            status.HTTP_405_METHOD_NOT_ALLOWED,
        )
        assert temp_password not in response.text
        # The refusal did not consume the handle: the POST still claims it.
        claim = await async_client.post(
            "/admin/temp-passwords",
            headers={"Authorization": f"Bearer {admin_token}"},
            json={"retrieval_token": retrieval_token},
        )
        assert claim.status_code == status.HTTP_200_OK
        assert claim.json()["temp_password"] == temp_password

    def test_retired_get_path_is_absent_from_the_published_contract(self) -> None:
        """No GET operation is published or mounted for the retired path."""
        retired_path = f"{API_PREFIX}/admin/temp-passwords/{{retrieval_token}}"

        assert retired_path not in app.openapi()["paths"]
        mounted = [
            route
            for route in app.routes
            if getattr(route, "path", None) == retired_path
        ]
        assert mounted == []

    async def test_retired_get_path_leaves_no_handle_in_the_application_log(
        self, async_client: AsyncClient, async_db_session, tmp_path: Path
    ) -> None:
        """A refused request carrying a live handle writes no copy of it."""
        from mkobi.config import get_config
        from mkobi.core.logging_config import setup_logging

        _, admin_token = await _create_admin(
            async_db_session, f"admin_legacy_log_{uuid4().hex[:8]}@example.com"
        )
        retrieval_token = f"retired_path_log_token_{uuid4().hex}"
        await _fixture_store().store(retrieval_token, "RetiredLogPass123")

        log_file = tmp_path / "application.log"
        config = get_config()
        setup_logging(log_level="INFO", log_file=str(log_file), json_logging=True)
        try:
            response = await async_client.get(
                f"/admin/temp-passwords/{retrieval_token}",
                headers={"Authorization": f"Bearer {admin_token}"},
            )
        finally:
            setup_logging(
                log_level=config.log_level,
                log_file=config.log_file,
                json_logging=config.logging.json_logging,
            )

        assert response.status_code in (
            status.HTTP_404_NOT_FOUND,
            status.HTTP_405_METHOD_NOT_ALLOWED,
        )
        emitted = log_file.read_text(encoding="utf-8") if log_file.exists() else ""
        assert retrieval_token not in emitted
        assert retrieval_token[:8] not in emitted

    async def test_post_route_non_admin_forbidden(
        self, async_client: AsyncClient, async_db_session
    ) -> None:
        """The admin guard covers the only remaining retrieval operation."""
        from mkobi.core.security import create_access_token, hash_password
        from mkobi.db.repositories.user_repo import UserRepository
        from mkobi.models.enums import UserRole

        viewer_user = await UserRepository().create(
            db=async_db_session,
            email=f"viewer_post_{uuid4().hex[:8]}@example.com",
            password_hash=hash_password("ViewerPass123!"),
            role=UserRole.VIEWER,
        )
        await async_db_session.commit()

        viewer_token = create_access_token({
            "user_id": str(viewer_user.id),
            "email": viewer_user.email,
        })

        post_response = await async_client.post(
            "/admin/temp-passwords",
            headers={"Authorization": f"Bearer {viewer_token}"},
            json={"retrieval_token": "some_token"},
        )
        assert post_response.status_code == status.HTTP_403_FORBIDDEN


class TestClaimCompetition:
    """Concurrency, duplicate claims and unauthorized callers."""

    async def test_two_concurrent_authorized_claimants_single_winner(
        self, async_client: AsyncClient, async_db_session, async_session_maker
    ) -> None:
        """One claim wins with the plaintext; the other answers 404.

        The two requests must not share the fixture's single ``AsyncSession``:
        the auth gate of one request would be provisioning a connection while
        the other reads. Each request therefore gets its own session from the
        session-scoped factory, and the store they contend for is still the one
        store the fixture published for this process.
        """
        from contextlib import asynccontextmanager

        from mkobi.api.deps import get_db_dependency, get_identity_session_factory

        _, admin_token = await _create_admin(
            async_db_session, f"admin_race_{uuid4().hex[:8]}@example.com"
        )
        retrieval_token = f"race_token_{uuid4().hex}"
        temp_password = "RaceWinner123"
        assert await _fixture_store().store(retrieval_token, temp_password) is True

        @asynccontextmanager
        async def fresh_session():
            async with async_session_maker() as session:
                yield session

        async def override_fresh_db():
            async with async_session_maker() as session:
                yield session

        def override_fresh_factory():
            return fresh_session

        saved_db = app.dependency_overrides[get_db_dependency]
        saved_factory = app.dependency_overrides[get_identity_session_factory]
        app.dependency_overrides[get_db_dependency] = override_fresh_db
        app.dependency_overrides[get_identity_session_factory] = override_fresh_factory
        try:
            first, second = await asyncio.gather(
                async_client.post(
                    "/admin/temp-passwords",
                    headers={"Authorization": f"Bearer {admin_token}"},
                    json={"retrieval_token": retrieval_token},
                ),
                async_client.post(
                    "/admin/temp-passwords",
                    headers={"Authorization": f"Bearer {admin_token}"},
                    json={"retrieval_token": retrieval_token},
                ),
            )
        finally:
            app.dependency_overrides[get_db_dependency] = saved_db
            app.dependency_overrides[get_identity_session_factory] = saved_factory

        statuses = sorted([first.status_code, second.status_code])
        assert statuses == [status.HTTP_200_OK, status.HTTP_404_NOT_FOUND]
        winner = first if first.status_code == status.HTTP_200_OK else second
        assert winner.json()["temp_password"] == temp_password

    async def test_duplicate_claim_after_the_winner_returns_404(
        self, async_client: AsyncClient, async_db_session
    ) -> None:
        """A second claim after a completed claim is a spent handle."""
        _, admin_token = await _create_admin(
            async_db_session, f"admin_duplicate_{uuid4().hex[:8]}@example.com"
        )
        retrieval_token = f"duplicate_token_{uuid4().hex}"
        await _fixture_store().store(retrieval_token, "DuplicatePass1")

        first = await async_client.post(
            "/admin/temp-passwords",
            headers={"Authorization": f"Bearer {admin_token}"},
            json={"retrieval_token": retrieval_token},
        )
        second = await async_client.post(
            "/admin/temp-passwords",
            headers={"Authorization": f"Bearer {admin_token}"},
            json={"retrieval_token": retrieval_token},
        )

        assert first.status_code == status.HTTP_200_OK
        assert second.status_code == status.HTTP_404_NOT_FOUND

    async def test_unauthorized_claim_does_not_consume_the_credential(
        self, async_client: AsyncClient, async_db_session
    ) -> None:
        """A refused caller must not burn the handle for the administrator."""
        from mkobi.core.security import create_access_token, hash_password
        from mkobi.db.repositories.user_repo import UserRepository
        from mkobi.models.enums import UserRole

        viewer = await UserRepository().create(
            db=async_db_session,
            email=f"viewer_race_{uuid4().hex[:8]}@example.com",
            password_hash=hash_password("ViewerPass123!"),
            role=UserRole.VIEWER,
        )
        await async_db_session.commit()
        viewer_token = create_access_token({
            "user_id": str(viewer.id),
            "email": viewer.email,
        })
        _, admin_token = await _create_admin(
            async_db_session, f"admin_after_refusal_{uuid4().hex[:8]}@example.com"
        )

        retrieval_token = f"refused_then_claimed_{uuid4().hex}"
        temp_password = "StillClaimable1"
        await _fixture_store().store(retrieval_token, temp_password)

        refused = await async_client.post(
            "/admin/temp-passwords",
            headers={"Authorization": f"Bearer {viewer_token}"},
            json={"retrieval_token": retrieval_token},
        )
        assert refused.status_code == status.HTTP_403_FORBIDDEN

        allowed = await async_client.post(
            "/admin/temp-passwords",
            headers={"Authorization": f"Bearer {admin_token}"},
            json={"retrieval_token": retrieval_token},
        )
        assert allowed.status_code == status.HTTP_200_OK
        assert allowed.json()["temp_password"] == temp_password


class TestIssuanceRecovery:
    """Post-commit publication failure keeps the documented recovery path."""

    async def test_publish_failure_reports_false_and_admin_reset_recovers(
        self, async_client: AsyncClient, async_db_session
    ) -> None:
        """credential_stored collapses to false; a second reset recovers.

        The account change is committed either way. The handle returned by the
        failed issuance is not a working handle, which is exactly what the
        documented recovery says: issue a new admin reset.
        """
        from mkobi.api.deps import get_temp_password_store
        from mkobi.core.security import hash_password
        from mkobi.db.repositories.user_repo import UserRepository
        from mkobi.models.enums import UserRole

        _, admin_token = await _create_admin(
            async_db_session, f"admin_recovery_{uuid4().hex[:8]}@example.com"
        )
        target = await UserRepository().create(
            db=async_db_session,
            email=f"target_recovery_{uuid4().hex[:8]}@example.com",
            password_hash=hash_password("TargetPass123!"),
            role=UserRole.VIEWER,
        )
        await async_db_session.commit()

        app.dependency_overrides[get_temp_password_store] = lambda: TempPasswordStore(
            _PublishFaultRedis(), holder=TempPasswordHolder()
        )
        try:
            failed = await async_client.post(
                f"/admin/users/{target.id}/reset-password",
                headers={"Authorization": f"Bearer {admin_token}"},
            )
            assert failed.status_code == status.HTTP_200_OK
            failed_body = failed.json()
            assert failed_body["credential_stored"] is False

            unmet = await async_client.post(
                "/admin/temp-passwords",
                headers={"Authorization": f"Bearer {admin_token}"},
                json={"retrieval_token": failed_body["retrieval_token"]},
            )
            assert unmet.status_code == status.HTTP_404_NOT_FOUND
        finally:
            app.dependency_overrides.pop(get_temp_password_store, None)

        recovered = await async_client.post(
            f"/admin/users/{target.id}/reset-password",
            headers={"Authorization": f"Bearer {admin_token}"},
        )
        assert recovered.status_code == status.HTTP_200_OK
        recovered_body = recovered.json()
        assert recovered_body["credential_stored"] is True

        claim = await async_client.post(
            "/admin/temp-passwords",
            headers={"Authorization": f"Bearer {admin_token}"},
            json={"retrieval_token": recovered_body["retrieval_token"]},
        )
        assert claim.status_code == status.HTTP_200_OK
        assert claim.json()["temp_password"]

    async def test_redis_receives_no_password_on_either_issuance_path(
        self, async_client: AsyncClient, async_db_session
    ) -> None:
        """Both issuance paths leave only opaque locators in the Redis double."""
        from mkobi.core.security import hash_password
        from mkobi.db.repositories.registration_request_repo import (
            RegistrationRequestRepository,
        )
        from mkobi.db.repositories.user_repo import UserRepository
        from mkobi.models.enums import UserRole

        _, admin_token = await _create_admin(
            async_db_session, f"admin_inspect_{uuid4().hex[:8]}@example.com"
        )
        target = await UserRepository().create(
            db=async_db_session,
            email=f"target_inspect_{uuid4().hex[:8]}@example.com",
            password_hash=hash_password("TargetPass123!"),
            role=UserRole.VIEWER,
        )
        request_email = f"approve_inspect_{uuid4().hex[:8]}@example.com"
        request = await RegistrationRequestRepository().create(
            request_email, "127.0.0.1", async_db_session
        )
        assert request is not None
        await async_db_session.commit()

        approval = await async_client.post(
            f"/admin/registration-requests/{request.id}/approve",
            headers={"Authorization": f"Bearer {admin_token}"},
        )
        assert approval.status_code == status.HTTP_200_OK
        reset = await async_client.post(
            f"/admin/users/{target.id}/reset-password",
            headers={"Authorization": f"Bearer {admin_token}"},
        )
        assert reset.status_code == status.HTTP_200_OK

        tokens = [
            approval.json()["retrieval_token"],
            reset.json()["retrieval_token"],
        ]
        # Snapshot before claiming: a claim consumes the locator by design.
        redis_snapshot: dict[str, str] = dict(app.state.mock_redis._data)
        passwords = [
            (
                await async_client.post(
                    "/admin/temp-passwords",
                    headers={"Authorization": f"Bearer {admin_token}"},
                    json={"retrieval_token": token},
                )
            ).json()["temp_password"]
            for token in tokens
        ]

        locator_keys = [
            key for key in redis_snapshot if key.startswith(_LOCATOR_KEY_PREFIX)
        ]
        assert sorted(locator_keys) == sorted(
            f"{_LOCATOR_KEY_PREFIX}{token}" for token in tokens
        )
        for key, value in redis_snapshot.items():
            for password in passwords:
                assert password not in key
                assert password not in value
        for key in locator_keys:
            assert redis_snapshot[key] == _LOCATOR_MARKER


class _StubStore:
    """Minimal store double returning (or not returning) a known credential."""

    def __init__(self, password: str | None) -> None:
        self._password = password

    async def retrieve(self, token: str) -> str | None:
        return self._password


class _CollectorHandler(logging.Handler):
    """A handler that keeps every record it is given."""

    def __init__(self, records: list[logging.LogRecord], level: int) -> None:
        super().__init__(level=level)
        self._records = records

    def emit(self, record: logging.LogRecord) -> None:
        self._records.append(record)


class _LogCollector:
    """Attach a collector handler to a logger and restore its state on exit.

    The test tier runs with ``LOGGING__LEVEL=WARNING``, so an ``INFO`` record is
    dropped before it reaches any handler. The collector raises the emitting
    logger's level explicitly and restores it afterwards.
    """

    def __init__(self, logger_name: str, level: int) -> None:
        self.records: list[logging.LogRecord] = []
        self._logger = logging.getLogger(logger_name)
        self._level = level
        self._original_level = self._logger.level
        self._was_disabled = self._logger.disabled
        self._handler = _CollectorHandler(self.records, level)

    def __enter__(self) -> list[logging.LogRecord]:
        self._logger.addHandler(self._handler)
        self._logger.setLevel(self._level)
        self._logger.disabled = False
        return self.records

    def __exit__(self, *exc_info: object) -> None:
        self._logger.removeHandler(self._handler)
        self._logger.setLevel(self._original_level)
        self._logger.disabled = self._was_disabled


class TestTempPasswordRetrievalLogging:
    """The retrieval body logs the administrator and the outcome, never the handle."""

    async def test_success_logs_no_part_of_the_handle(self) -> None:
        """A successful retrieval emits no substring of the handle or credential."""
        from mkobi.api.routes.admin import _retrieve_temp_password

        handle = "fixtureHandle9b3c7e1d4a"
        credential = "TempPassFixture123"
        admin_user_id = uuid4()
        with _LogCollector("mkobi.api.routes.admin", logging.INFO) as records:
            response = await _retrieve_temp_password(
                handle, _StubStore(credential), admin_user_id
            )

        assert response.temp_password == credential
        assert records, "retrieval must emit at least one operational record"
        for record in records:
            message = record.getMessage()
            assert handle not in message
            assert handle[:8] not in message
            assert credential not in message
        joined = " ".join(record.getMessage() for record in records)
        assert str(admin_user_id) in joined
        assert "outcome=retrieved" in joined

    async def test_missing_handle_logs_no_part_of_the_handle(self) -> None:
        """A 404 outcome logs neither the handle nor a prefix of it."""
        from mkobi.api.routes.admin import _retrieve_temp_password
        from mkobi.utils.exceptions import AppException

        handle = "fixtureHandleNeverIssued"
        admin_user_id = uuid4()
        with _LogCollector("mkobi.api.routes.admin", logging.INFO) as records:
            with pytest.raises(AppException) as exc_info:
                await _retrieve_temp_password(handle, _StubStore(None), admin_user_id)

        assert exc_info.value.code == ErrorCode.NOT_FOUND
        assert records, "the failed retrieval must emit an operational record"
        for record in records:
            message = record.getMessage()
            assert handle not in message
            assert handle[:8] not in message
        joined = " ".join(record.getMessage() for record in records)
        assert str(admin_user_id) in joined
        assert "outcome=not_found_or_retrieved" in joined

    async def test_no_credential_or_handle_in_logs_across_both_issuance_paths(
        self, async_client: AsyncClient, async_db_session
    ) -> None:
        """Issuance and claim never write the credential or handle to a record."""
        from mkobi.core.security import hash_password
        from mkobi.db.repositories.registration_request_repo import (
            RegistrationRequestRepository,
        )
        from mkobi.db.repositories.user_repo import UserRepository
        from mkobi.models.enums import UserRole

        _, admin_token = await _create_admin(
            async_db_session, f"admin_logs_{uuid4().hex[:8]}@example.com"
        )
        target = await UserRepository().create(
            db=async_db_session,
            email=f"target_logs_{uuid4().hex[:8]}@example.com",
            password_hash=hash_password("TargetPass123!"),
            role=UserRole.VIEWER,
        )
        request = await RegistrationRequestRepository().create(
            f"approve_logs_{uuid4().hex[:8]}@example.com",
            "127.0.0.1",
            async_db_session,
        )
        assert request is not None
        await async_db_session.commit()

        collectors = [
            _LogCollector("mkobi.services.auth_service", logging.INFO),
            _LogCollector("mkobi.api.routes.admin", logging.INFO),
            _LogCollector("mkobi.core.temp_password_store", logging.INFO),
        ]
        for collector in collectors:
            collector.__enter__()
        try:
            approval = await async_client.post(
                f"/admin/registration-requests/{request.id}/approve",
                headers={"Authorization": f"Bearer {admin_token}"},
            )
            reset = await async_client.post(
                f"/admin/users/{target.id}/reset-password",
                headers={"Authorization": f"Bearer {admin_token}"},
            )
            tokens = [
                approval.json()["retrieval_token"],
                reset.json()["retrieval_token"],
            ]
            passwords = [
                (
                    await async_client.post(
                        "/admin/temp-passwords",
                        headers={"Authorization": f"Bearer {admin_token}"},
                        json={"retrieval_token": token},
                    )
                ).json()["temp_password"]
                for token in tokens
            ]
        finally:
            for collector in collectors:
                collector.__exit__()

        records = [record for collector in collectors for record in collector.records]
        assert records, "issuance and claim must emit operational records"
        for record in records:
            message = record.getMessage()
            for token in tokens:
                assert token not in message
                assert token[:8] not in message
            for password in passwords:
                assert password not in message


class TestCredentialRecoveryDocumentation:
    """AUTH-012: a committed approval with no stored credential recovers by reset."""

    @staticmethod
    def _docs_root() -> Path:
        return Path(__file__).resolve().parents[2] / "docs"

    def test_auth_and_admin_guides_name_the_reset_recovery(self) -> None:
        """Both guides document the reset route and the non-repeatable approval."""
        auth_api = (self._docs_root() / "01-auth" / "auth-api.md").read_text(
            encoding="utf-8"
        )
        admin_api = (self._docs_root() / "04-admin" / "admin-api.md").read_text(
            encoding="utf-8"
        )
        reset_route = "/api/v1/admin/users/{user_id}/reset-password"

        for name, text in (("auth-api.md", auth_api), ("admin-api.md", admin_api)):
            assert "credential_stored" in text, name
            assert reset_route in text, name
            assert "cannot be repeated" in text, name
            assert "user_id" in text, name
