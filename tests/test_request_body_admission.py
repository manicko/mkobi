"""Contract and integration tests for scoped request-body admission (EXT-013).

The middleware (``mkobi.core.request_body_admission``) is proven on two levels:

* a small finite ASGI fixture drives the middleware directly with a scripted
  ``receive`` queue, so the abort mechanism, the single-response guarantee and
  the disconnect path are observed without the full application; and
* the real application is exercised through ``async_client`` for the routes the
  table names, proving declared and streamed over-limit bodies are refused with
  one RFC 9457 413 while in-limit bodies keep their existing behavior.

Uploads and managed admission keep their own limits and are covered by
``tests/test_streaming_size_limit.py``, ``tests/dashboard_packages/test_batch_transport.py``
and ``tests/test_dashboards_api.py``; they are not re-bound here.
"""

import json
from typing import Any

import pytest
from fastapi import status
from httpx import AsyncClient
from pydantic import ValidationError
from starlette.responses import JSONResponse

from mkobi.core.request_body_admission import (
    ADMISSION_ROUTE_LIMITS,
    RequestBodyAdmissionMiddleware,
)
from mkobi.models.auth import (
    MAX_AUTH_ENVELOPE_BYTES,
    ChangePasswordRequest,
    LoginRequest,
)
from mkobi.models.data import MAX_CLIENT_ERROR_BODY_BYTES

API_PREFIX = "/api/v1"
_CHUNK = 65536


def _http_scope(
    path: str,
    *,
    method: str = "POST",
    headers: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Build the minimal HTTP scope the middleware inspects."""
    return {
        "type": "http",
        "method": method,
        "path": path,
        "headers": [
            (name.lower().encode("latin-1"), value.encode("latin-1"))
            for name, value in (headers or {}).items()
        ],
        "query_string": b"",
    }


def _request_messages(total_bytes: int, *, chunk: int = _CHUNK) -> list[dict[str, Any]]:
    """Split ``total_bytes`` of filler into ordered ASGI request messages."""
    messages: list[dict[str, Any]] = []
    remaining = total_bytes
    while remaining > 0:
        size = min(chunk, remaining)
        remaining -= size
        messages.append({
            "type": "http.request",
            "body": b"x" * size,
            "more_body": remaining > 0,
        })
    return messages


class _BodyDrainingApp:
    """Downstream double that reads the full body before responding.

    It stands in for the JSON/form parser and route handler: if the middleware
    lets it finish reading, it responds 200; if the body read is aborted, the
    private sentinel propagates through it untouched (it has no ``except``), as
    it does through FastAPI's parser.
    """

    def __init__(self) -> None:
        self.entries = 0
        self.bytes_read = 0
        self.completed = False

    async def __call__(self, scope: Any, receive: Any, send: Any) -> None:
        self.entries += 1
        while True:
            message = await receive()
            if message["type"] == "http.request":
                self.bytes_read += len(message.get("body", b""))
                if not message.get("more_body", False):
                    self.completed = True
                    break
            elif message["type"] == "http.disconnect":
                break
        await JSONResponse({"ok": True}, status_code=status.HTTP_200_OK)(
            scope, receive, send
        )


async def _drive(
    middleware: RequestBodyAdmissionMiddleware,
    scope: dict[str, Any],
    messages: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Run the middleware over a finite receive queue and capture sends."""
    sent: list[dict[str, Any]] = []
    pending = list(messages)

    async def receive() -> dict[str, Any]:
        if pending:
            return pending.pop(0)
        return {"type": "http.disconnect"}

    async def send(message: dict[str, Any]) -> None:
        sent.append(message)

    await middleware(scope, receive, send)
    return sent


def _single_response(
    sent: list[dict[str, Any]],
) -> tuple[dict[str, Any], bytes]:
    """Return the one response start and its concatenated body."""
    starts = [message for message in sent if message["type"] == "http.response.start"]
    assert len(starts) == 1, f"expected exactly one response, got {len(starts)}"
    body = b"".join(
        message.get("body", b"")
        for message in sent
        if message["type"] == "http.response.body"
    )
    return starts[0], body


def _header(start: dict[str, Any], name: str) -> str | None:
    """Return one response header value from an ASGI start message."""
    for key, value in start.get("headers", []):
        if key.decode("latin-1").lower() == name:
            return str(value.decode("latin-1"))
    return None


def _limiter_clients(async_client: AsyncClient) -> tuple[Any, ...]:
    """Return every mock Redis a route could write a limiter counter to.

    Body-bounded routes build their limiter from one of two clients: the
    dependency-injected client (stored on the app by the fixture) or the
    module-level factory that the autouse Redis mock replaces. Checking both
    keeps the assertion honest whichever wiring the route uses.
    """
    from mkobi.core import redis_client

    return (
        async_client._transport.app.state.mock_redis,
        redis_client.get_async_redis_client(),
    )


def _assert_no_limiter_keys(async_client: AsyncClient, *prefixes: str) -> None:
    """Assert no mock Redis holds a limiter key under ``prefixes``.

    The handler's first action is the rate limit, so an absent counter proves
    the handler did not run and the refusal consumed no attempt.
    """
    for client in _limiter_clients(async_client):
        assert not any(key.startswith(prefixes) for key in client._data), (
            f"a 413 must not consume a rate-limit attempt ({prefixes})"
        )


class TestAdmissionTable:
    """The table is exactly the four anonymous body routes."""

    def test_table_matches_only_the_four_anonymous_body_routes(self) -> None:
        keys = {(method, suffix) for method, suffix, _, _ in ADMISSION_ROUTE_LIMITS}
        assert keys == {
            ("POST", "/client-errors"),
            ("POST", "/auth/login"),
            ("POST", "/auth/login/form"),
            ("POST", "/auth/register-request"),
        }
        assert all(method == "POST" for method, _, _, _ in ADMISSION_ROUTE_LIMITS)


class TestMiddlewareContract:
    """Finite ASGI fixtures prove the middleware's own contract."""

    async def test_declared_over_limit_is_refused_before_app_invocation(self) -> None:
        """A declared oversize body never reaches the application."""
        app = _BodyDrainingApp()
        middleware = RequestBodyAdmissionMiddleware(app, api_prefix=API_PREFIX)
        scope = _http_scope(
            f"{API_PREFIX}/client-errors",
            headers={"content-length": str(MAX_CLIENT_ERROR_BODY_BYTES + 1)},
        )

        sent = await _drive(
            middleware,
            scope,
            [{"type": "http.request", "body": b'{"x":1}', "more_body": False}],
        )

        assert app.entries == 0, "the application must not be invoked"
        start, payload = _single_response(sent)
        assert start["status"] == status.HTTP_413_CONTENT_TOO_LARGE
        assert _header(start, "content-type") == "application/problem+json"
        assert json.loads(payload)["code"] == "FILE_TOO_LARGE"

    async def test_unusable_declared_length_is_ignored(self) -> None:
        """A malformed or negative Content-Length falls back to byte counting."""
        for declared in ("not-a-number", "-1"):
            app = _BodyDrainingApp()
            middleware = RequestBodyAdmissionMiddleware(app, api_prefix=API_PREFIX)
            scope = _http_scope(
                f"{API_PREFIX}/client-errors",
                headers={"content-length": declared},
            )

            sent = await _drive(
                middleware,
                scope,
                [{"type": "http.request", "body": b'{"x":1}', "more_body": False}],
            )

            assert app.entries == 1, f"declared={declared!r} must not refuse"
            assert app.completed is True
            start, _ = _single_response(sent)
            assert start["status"] == status.HTTP_200_OK

    async def test_streamed_over_limit_aborts_the_body_read(self) -> None:
        """No declared length: the read is aborted mid-stream, one 413 total."""
        app = _BodyDrainingApp()
        middleware = RequestBodyAdmissionMiddleware(app, api_prefix=API_PREFIX)
        scope = _http_scope(f"{API_PREFIX}/auth/login")

        sent = await _drive(
            middleware,
            scope,
            _request_messages(MAX_AUTH_ENVELOPE_BYTES + _CHUNK * 2),
        )

        assert app.entries == 1, "the downstream app is entered"
        assert app.completed is False, "the body read must be aborted"
        assert app.bytes_read <= MAX_AUTH_ENVELOPE_BYTES, (
            "no over-ceiling bytes forwarded"
        )
        start, payload = _single_response(sent)
        assert start["status"] == status.HTTP_413_CONTENT_TOO_LARGE
        assert json.loads(payload)["code"] == "FILE_TOO_LARGE"

    async def test_disconnect_mid_body_is_forwarded_without_a_413(self) -> None:
        """A disconnect stops accounting and is never treated as oversize."""
        app = _BodyDrainingApp()
        middleware = RequestBodyAdmissionMiddleware(app, api_prefix=API_PREFIX)
        scope = _http_scope(f"{API_PREFIX}/auth/login")

        sent = await _drive(
            middleware,
            scope,
            [
                {"type": "http.request", "body": b"partial", "more_body": True},
                {"type": "http.disconnect"},
            ],
        )

        assert app.entries == 1
        start, _ = _single_response(sent)
        assert start["status"] == status.HTTP_200_OK
        assert start["status"] != status.HTTP_413_CONTENT_TOO_LARGE

    async def test_parameterized_route_is_not_inspected(self) -> None:
        """A non-table route (upload shape) streams untouched despite a huge cap."""
        app = _BodyDrainingApp()
        middleware = RequestBodyAdmissionMiddleware(app, api_prefix=API_PREFIX)
        scope = _http_scope(
            f"{API_PREFIX}/upload/550e8400-e29b-41d4-a716-446655440000",
            headers={"content-length": str(MAX_AUTH_ENVELOPE_BYTES * 8)},
        )

        sent = await _drive(
            middleware,
            scope,
            _request_messages(MAX_AUTH_ENVELOPE_BYTES + _CHUNK),
        )

        assert app.entries == 1
        assert app.completed is True, "the body must be delivered in full"
        start, _ = _single_response(sent)
        assert start["status"] == status.HTTP_200_OK


def _telemetry_payload(stack_bytes: int = 32) -> dict[str, Any]:
    """Return a caller-shaped client-error payload for the integration tests."""
    return {
        "error": {"name": "TypeError", "message": "boom", "stack": "s" * stack_bytes},
        "componentStack": "in App",
        "url": "/dashboard/1",
        "userAgent": "pytest/1.0",
        "timestamp": "2026-10-03T00:00:00.000Z",
    }


class TestClientErrorAdmissionIntegration:
    """The real application refuses over-limit telemetry with one 413."""

    async def test_declared_over_limit_is_one_problem_response(
        self, async_client: AsyncClient
    ) -> None:
        body = json.dumps(_telemetry_payload(MAX_CLIENT_ERROR_BODY_BYTES)).encode(
            "utf-8"
        )
        assert len(body) > MAX_CLIENT_ERROR_BODY_BYTES

        response = await async_client.post(
            "/client-errors",
            content=body,
            headers={"Content-Type": "application/json"},
        )

        assert response.status_code == status.HTTP_413_CONTENT_TOO_LARGE
        assert response.headers["content-type"].startswith("application/problem+json")
        problem = response.json()
        assert problem["code"] == "FILE_TOO_LARGE"
        assert problem["status"] == status.HTTP_413_CONTENT_TOO_LARGE

        # The handler's first action is the rate limit, so absent counters
        # prove the handler never ran and the refusal consumed no attempt.
        _assert_no_limiter_keys(async_client, "client-errors:")

    async def test_streamed_over_limit_is_refused(
        self, async_client: AsyncClient
    ) -> None:
        """Chunked delivery with no declared length is bounded by actual bytes."""

        async def chunks():
            for _ in range(5):
                yield b'{"error":' + b"x" * _CHUNK

        response = await async_client.post(
            "/client-errors",
            content=chunks(),
            headers={"Content-Type": "application/json"},
        )

        assert response.status_code == status.HTTP_413_CONTENT_TOO_LARGE
        assert response.json()["code"] == "FILE_TOO_LARGE"

        # The handler's first action is the rate limit, so absent counters
        # prove the handler never ran and the refusal consumed no attempt.
        _assert_no_limiter_keys(async_client, "client-errors:")

    async def test_streamed_just_under_ceiling_keeps_truncation(
        self, async_client: AsyncClient
    ) -> None:
        """~37 KiB (< 256 KiB) is accepted and its values truncated as before."""
        body = json.dumps(_telemetry_payload(37000)).encode("utf-8")
        assert len(body) < MAX_CLIENT_ERROR_BODY_BYTES

        async def chunks():
            yield body

        response = await async_client.post(
            "/client-errors",
            content=chunks(),
            headers={"Content-Type": "application/json"},
        )

        assert response.status_code == status.HTTP_204_NO_CONTENT, response.text

    async def test_malformed_in_limit_body_keeps_422(
        self, async_client: AsyncClient
    ) -> None:
        response = await async_client.post(
            "/client-errors",
            content=b'{"error": ',
            headers={"Content-Type": "application/json"},
        )

        assert response.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT
        assert response.json()["code"] == "VALIDATION_ERROR"

    async def test_413_carries_security_headers_and_no_cors_for_test_origin(
        self, async_client: AsyncClient
    ) -> None:
        """Record the actual layering of the middleware-produced 413.

        The test application is built with no CORS origin configured
        (``CORS_ORIGINS`` is unset, so ``allow_origins`` is empty), therefore the
        outer CORS layer does not stamp ``Access-Control-Allow-Origin`` for this
        origin. The security headers are unconditional, so they must be present.
        In a deployment with an allowed origin the CORS layer would add the
        header because it wraps the admission middleware.
        """
        body = json.dumps(_telemetry_payload(MAX_CLIENT_ERROR_BODY_BYTES)).encode(
            "utf-8"
        )

        response = await async_client.post(
            "/client-errors",
            content=body,
            headers={
                "Content-Type": "application/json",
                "Origin": "http://localhost:3000",
            },
        )

        assert response.status_code == status.HTTP_413_CONTENT_TOO_LARGE
        assert response.headers["x-content-type-options"] == "nosniff"
        assert response.headers["x-xss-protection"] == "1; mode=block"
        assert response.headers["referrer-policy"] == "strict-origin-when-cross-origin"
        assert "access-control-allow-origin" not in response.headers


class TestAuthRouteAdmissionIntegration:
    """In-limit auth bodies keep their behavior; over-limit ones are refused."""

    async def test_in_limit_json_login_unchanged(
        self, async_client: AsyncClient, test_user: dict[str, str | object]
    ) -> None:
        response = await async_client.post(
            "/auth/login",
            json={"email": test_user["email"], "password": "TestPass123!"},
        )
        assert response.status_code == status.HTTP_200_OK

    async def test_in_limit_form_login_unchanged(
        self, async_client: AsyncClient, test_user: dict[str, str | object]
    ) -> None:
        response = await async_client.post(
            "/auth/login/form",
            data={"username": test_user["email"], "password": "TestPass123!"},
        )
        assert response.status_code == status.HTTP_200_OK

    async def test_register_request_over_limit_is_refused(
        self, async_client: AsyncClient
    ) -> None:
        body = json.dumps({
            "email": "new@example.com",
            "filler": "x" * MAX_AUTH_ENVELOPE_BYTES,
        }).encode("utf-8")
        assert len(body) > MAX_AUTH_ENVELOPE_BYTES

        response = await async_client.post(
            "/auth/register-request",
            content=body,
            headers={"Content-Type": "application/json"},
        )

        assert response.status_code == status.HTTP_413_CONTENT_TOO_LARGE
        assert response.json()["code"] == "FILE_TOO_LARGE"

    async def test_form_login_over_limit_is_refused(
        self, async_client: AsyncClient
    ) -> None:
        body = b"username=x&password=" + b"y" * MAX_AUTH_ENVELOPE_BYTES

        response = await async_client.post(
            "/auth/login/form",
            content=body,
            headers={"Content-Type": "application/x-www-form-urlencoded"},
        )

        assert response.status_code == status.HTTP_413_CONTENT_TOO_LARGE

        # The handler's first action is the rate limit, so absent counters prove
        # the handler never ran and the refusal consumed no attempt.
        _assert_no_limiter_keys(async_client, "login:", "login:id:")


class TestAuthEnvelopeBound:
    """The DTO byte bound is defence in depth behind the transport ceiling."""

    def test_login_request_rejects_over_bound_password(self) -> None:
        with pytest.raises(ValidationError):
            LoginRequest(
                email="user@example.com",
                password="a" * (MAX_AUTH_ENVELOPE_BYTES + 1),
            )

    def test_change_password_request_rejects_over_bound_current_password(self) -> None:
        with pytest.raises(ValidationError):
            ChangePasswordRequest(
                current_password="a" * (MAX_AUTH_ENVELOPE_BYTES + 1),
                new_password="NewPass123!",
                confirm_password="NewPass123!",
            )

    async def test_change_password_current_password_over_bound_returns_422(
        self, authenticated_client: AsyncClient
    ) -> None:
        """The authenticated route is not table-matched: the DTO answers 422.

        ``/auth/change-password`` is authenticated and therefore outside the
        admission table, so the over-bound ``current_password`` is refused by
        the DTO validator (422) before any verification runs, not by the
        middleware (413).
        """
        response = await authenticated_client.post(
            "/auth/change-password",
            json={
                "current_password": "a" * (MAX_AUTH_ENVELOPE_BYTES + 1),
                "new_password": "NewPass123!",
                "confirm_password": "NewPass123!",
            },
        )

        assert response.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT
        assert response.json()["code"] == "VALIDATION_ERROR"
