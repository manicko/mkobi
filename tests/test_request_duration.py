"""Contract for the request-duration middleware and its redaction guarantee.

The middleware emits exactly one structured record per request. The record may
name the matched route template, the request method, the response status and the
duration in milliseconds -- and nothing else. A concrete path, a query value, a
header, a credential or a user-supplied identifier must never appear, because
this channel is the application half of the same redaction rule the edge access
log already follows: ``docker/nginx/nginx.conf.template`` logs ``$loggable_uri``
(a ``map`` of ``$uri``) and never ``$request_uri``, so a ``filters=`` payload
cannot reach the log line.

The tests therefore pin three properties rather than the implementation:

1. the emitted field set is exactly the declared tuple, so a future addition
   cannot widen the record silently;
2. a request carrying a credential, a cookie, a query value, a user-supplied
   header and a body leaves none of those values in the record;
3. an unmatched path logs the stable ``unmatched`` placeholder, never the path.

The edge-format tests read the real template and prove the redaction rule this
module continues is still in force. They do not modify that format: plan 10 owns
the single ``log_format`` edit.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import httpx
import pytest
from fastapi import FastAPI
from httpx import ASGITransport

from mkobi.core import request_duration
from mkobi.core.request_duration import (
    DURATION_RECORD_FIELDS,
    UNMATCHED_ROUTE,
    RequestDurationMiddleware,
)

_NGINX_TEMPLATE = (
    Path(__file__).resolve().parent.parent / "docker" / "nginx" / "nginx.conf.template"
)

# Every attribute ``logging`` itself may stamp on a record. ``message`` and
# ``asctime`` are added by a Formatter after the call (pytest's capture handler
# formats the same record object), so they are excluded too.
_STANDARD_RECORD_KEYS = frozenset(
    logging.LogRecord("record", logging.INFO, "record.py", 0, "", (), None).__dict__
) | {"message", "asctime"}

# Planted values that must never reach the emitted record.
_SECRET_PATH_SEGMENT = "s3cr3t-dashboard-id"
_SECRET_QUERY_VALUE = "SECRET_QUERY_VALUE"
_SECRET_BEARER = "SECRET_BEARER_TOKEN"
_SECRET_COOKIE = "SECRET_COOKIE_VALUE"
_SECRET_HEADER = "SECRET_HEADER_VALUE@example.com"
_SECRET_AGENT = "SECRET-AGENT/1.0"
_SECRET_BODY = "SECRET_BODY_VALUE"
_SECRETS = (
    _SECRET_PATH_SEGMENT,
    _SECRET_QUERY_VALUE,
    _SECRET_BEARER,
    _SECRET_COOKIE,
    _SECRET_HEADER,
    _SECRET_AGENT,
    _SECRET_BODY,
)

# Edge access-log properties that can carry user-supplied or user-identifying
# data. The application record must name none of them; ``$status``,
# ``$body_bytes_sent``, ``$request_method`` and ``$server_protocol`` are omitted
# because they are server- or protocol-derived.
_USER_CARRYING_EDGE_PROPERTIES = frozenset(
    {
        "uri",
        "request_uri",
        "args",
        "query_string",
        "request",
        "http_referer",
        "http_user_agent",
        "http_cookie",
        "remote_user",
        "remote_addr",
    }
)


class _ListHandler(logging.Handler):
    """Collect emitted records in memory for assertion."""

    def __init__(self) -> None:
        super().__init__()
        self.records: list[logging.LogRecord] = []

    def emit(self, record: logging.LogRecord) -> None:
        self.records.append(record)


@contextmanager
def _capture_records() -> Iterator[list[logging.LogRecord]]:
    """Attach a collector to the middleware's own logger.

    The handler is attached directly because ``setup_logging`` configures the
    ``mkobi`` hierarchy with ``propagate = False``; a root-level capture would
    miss the record in the pinned test app.
    """
    handler = _ListHandler()
    log = request_duration.logger
    previous_level = log.level
    previous_disabled = log.disabled
    log.addHandler(handler)
    log.setLevel(logging.INFO)
    log.disabled = False
    try:
        yield handler.records
    finally:
        log.removeHandler(handler)
        log.setLevel(previous_level)
        log.disabled = previous_disabled


def _extra_fields(record: logging.LogRecord) -> dict[str, object]:
    """Return only the fields the middleware added to the record."""
    return {
        key: value
        for key, value in vars(record).items()
        if key not in _STANDARD_RECORD_KEYS
    }


def _record_text(record: logging.LogRecord) -> str:
    """Serialise the whole record, including every field, for absence checks."""
    return f"{record.getMessage()} {sorted(vars(record).items())!r}"


def _build_app() -> FastAPI:
    """A minimal app carrying the middleware under test."""
    app = FastAPI()
    app.add_middleware(RequestDurationMiddleware)

    @app.get("/dashboards/{dashboard_id}")
    async def read_dashboard(dashboard_id: str) -> dict[str, str]:
        return {"dashboard_id": dashboard_id}

    @app.post("/dashboards/{dashboard_id}")
    async def write_dashboard(dashboard_id: str) -> dict[str, str]:
        return {"dashboard_id": dashboard_id}

    return app


def _client(app: FastAPI, *, raise_app_exceptions: bool = True) -> httpx.AsyncClient:
    transport = ASGITransport(app=app, raise_app_exceptions=raise_app_exceptions)
    return httpx.AsyncClient(transport=transport, base_url="http://testserver")


async def _request_with_secrets(app: FastAPI) -> tuple[int, list[logging.LogRecord]]:
    """Issue one request stuffed with values that must not be logged."""
    query = f"token={_SECRET_QUERY_VALUE}&filters={_SECRET_QUERY_VALUE}"
    url = f"/dashboards/{_SECRET_PATH_SEGMENT}?{query}"
    headers = {
        "Authorization": f"Bearer {_SECRET_BEARER}",
        "Cookie": f"session={_SECRET_COOKIE}",
        "X-Profile-Identity": _SECRET_HEADER,
        "User-Agent": _SECRET_AGENT,
    }
    with _capture_records() as records:
        async with _client(app) as client:
            response = await client.post(url, headers=headers, content=_SECRET_BODY)
    return response.status_code, records


class TestRecordSurface:
    """The record carries the route template, method, status and duration only."""

    async def test_record_is_keyed_by_template_and_status(self) -> None:
        status, records = await _request_with_secrets(_build_app())

        assert status == 200
        assert len(records) == 1
        fields = _extra_fields(records[0])
        assert set(fields) == set(DURATION_RECORD_FIELDS)
        assert fields["route"] == "/dashboards/{dashboard_id}"
        assert fields["method"] == "POST"
        assert fields["status"] == 200
        duration = fields["duration_ms"]
        assert isinstance(duration, float)
        assert duration >= 0.0

    async def test_record_carries_no_credential_query_header_or_body(self) -> None:
        _status, records = await _request_with_secrets(_build_app())

        assert len(records) == 1
        text = _record_text(records[0])
        for secret in _SECRETS:
            assert secret not in text
        # The template is present, which is what makes the absence meaningful.
        assert "/dashboards/{dashboard_id}" in text

    async def test_unmatched_path_logs_the_placeholder_not_the_path(self) -> None:
        app = _build_app()
        with _capture_records() as records:
            async with _client(app) as client:
                response = await client.get(
                    f"/no/such/{_SECRET_PATH_SEGMENT}?token={_SECRET_QUERY_VALUE}"
                )

        assert response.status_code == 404
        assert len(records) == 1
        fields = _extra_fields(records[0])
        assert fields["route"] == UNMATCHED_ROUTE
        assert fields["status"] == 404
        assert _SECRET_PATH_SEGMENT not in _record_text(records[0])
        assert _SECRET_QUERY_VALUE not in _record_text(records[0])

    async def test_an_unhandled_failure_records_the_final_status(self) -> None:
        app = FastAPI()
        app.add_middleware(RequestDurationMiddleware)

        @app.get("/explode")
        async def explode() -> None:
            raise RuntimeError("boom")

        with _capture_records() as records:
            async with _client(app, raise_app_exceptions=False) as client:
                response = await client.get("/explode")

        assert response.status_code == 500
        assert len(records) == 1
        fields = _extra_fields(records[0])
        assert fields["route"] == "/explode"
        assert fields["status"] == 500

    async def test_a_logging_failure_does_not_break_the_response(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        def explode(*_args: object, **_kwargs: object) -> None:
            raise RuntimeError("logging is down")

        monkeypatch.setattr(request_duration.logger, "info", explode)
        async with _client(_build_app()) as client:
            response = await client.get("/dashboards/any-id")

        assert response.status_code == 200


class TestEdgeRedactionRemainsEffective:
    """The application record continues the redaction rule the edge format uses."""

    def test_edge_format_still_never_logs_the_query_string(self) -> None:
        text = _NGINX_TEMPLATE.read_text(encoding="utf-8")
        match = re.search(r"log_format\s+mkobi_redacted(.*?);", text, re.DOTALL)

        assert match is not None, "the redacted access-log format is missing"
        format_body = match.group(1)
        # The format logs the redacted path, which the map derives from ``$uri``
        # (the path only), never ``$request_uri`` with its query string.
        assert "$loggable_uri" in format_body
        assert "$request_uri" not in format_body
        # The redaction map that produces ``$loggable_uri`` is sourced from the
        # path-only ``$uri``, so no query string can reach the log line.
        assert re.search(r"map\s+\$uri\s+\$loggable_uri\s*\{", text) is not None

    def test_record_fields_never_name_a_user_carrying_edge_property(self) -> None:
        assert set(DURATION_RECORD_FIELDS).isdisjoint(_USER_CARRYING_EDGE_PROPERTIES)


class TestApplicationRegistration:
    """``create_app`` registers the middleware and it sees real application routes."""

    async def test_create_app_registers_the_middleware(self) -> None:
        import os

        os.environ.setdefault("ENV", "test")
        os.environ.setdefault("JWT__SECRET_KEY", "test_secret_key_change_in_production")

        from mkobi.config import clear_config_cache

        clear_config_cache()

        from mkobi.app import create_app

        app = create_app()
        with _capture_records() as records:
            async with _client(app) as client:
                response = await client.get("/")

        assert response.status_code == 200
        root_records = [
            record for record in records if _extra_fields(record).get("route") == "/"
        ]
        assert len(root_records) == 1
        assert _extra_fields(root_records[0])["status"] == 200
