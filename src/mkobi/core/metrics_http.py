"""Shared stdlib HTTP handling for the internal metrics listeners.

Both internal exposition surfaces - the process metrics listener on port 9102
(``core/operational_metrics.py``) and the RQ queue exporter on port 9101
(``queue_exporter.py``) - serve the same tiny request/response protocol. This
module owns that request handling once so the two listeners cannot drift
apart.

Design boundaries:

* standard library only, and no import of any ``mkobi`` module, so either
  listener can import it without introducing a cycle;
* wire behaviour is fixed: ``GET``/``HEAD`` only (anything else is
  ``405 method not allowed``), ``/healthz`` answers ``ok``, ``/metrics``
  answers the caller's renderer output with the Prometheus content type and
  every other path is ``404 not found``; responses carry an exact
  ``Content-Length``, ``Connection: close`` and omit the body for ``HEAD``;
* bounds are supplied by the caller: each surface keeps its own request
  timeout and request-header line cap instead of sharing one value;
* transport failures are handled the same way on both surfaces: a timeout or
  dropped connection returns silently, an unexpected exception is logged and
  answered with a best-effort ``500 internal error``, and the connection is
  always closed with ``wait_closed`` errors swallowed.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable
from http import HTTPStatus
from typing import Final

PROMETHEUS_CONTENT_TYPE: Final = "text/plain; version=0.0.4; charset=utf-8"
PLAIN_TEXT_CONTENT_TYPE: Final = "text/plain; charset=utf-8"


def _http_response(
    status_code: int,
    content_type: str,
    body: bytes,
    *,
    head_only: bool = False,
) -> bytes:
    """Build a minimal HTTP/1.1 response with an exact ``Content-Length``."""
    reason = HTTPStatus(status_code).phrase
    headers = (
        f"HTTP/1.1 {status_code} {reason}\r\n"
        f"Content-Type: {content_type}\r\n"
        f"Content-Length: {len(body)}\r\n"
        "Connection: close\r\n"
        "\r\n"
    ).encode("latin-1")
    return headers + (b"" if head_only else body)


async def _discard_request_headers(
    reader: asyncio.StreamReader,
    *,
    request_timeout_seconds: float,
    max_header_lines: int,
) -> None:
    """Drain request headers under the caller's bounded budget.

    Only the request line is needed. Closing with unread bytes in the receive
    buffer can turn the close into a reset and discard the response, so the
    remaining header block is drained before the connection closes.
    """
    try:
        async with asyncio.timeout(request_timeout_seconds):
            for _ in range(max_header_lines):
                line = await reader.readline()
                if line in (b"\r\n", b"\n", b""):
                    return
    except TimeoutError:
        return


async def _render_metrics(render: Callable[[], str | Awaitable[str]]) -> str:
    """Resolve one renderer payload, awaiting it when the renderer is async."""
    payload = render()
    if isinstance(payload, str):
        return payload
    return await payload


async def serve_metrics_http_client(
    reader: asyncio.StreamReader,
    writer: asyncio.StreamWriter,
    *,
    render_metrics: Callable[[], str | Awaitable[str]],
    request_timeout_seconds: float,
    max_header_lines: int,
    logger: logging.Logger,
    failure_message: str,
) -> None:
    """Serve one internal exposition request, then close the connection.

    Args:
        reader: The request stream.
        writer: The response stream; it is always closed before returning.
        render_metrics: Caller-owned renderer for ``/metrics``; a synchronous
            renderer returns the exposition text directly, an asynchronous one
            returns an awaitable of it.
        request_timeout_seconds: Per-surface request-line timeout.
        max_header_lines: Per-surface request-header line drain cap.
        logger: The caller's module logger for the unexpected-exception path.
        failure_message: The log message for that unexpected-exception path.
    """
    try:
        request_line = await asyncio.wait_for(
            reader.readline(), timeout=request_timeout_seconds
        )
        parts = request_line.decode("latin-1", errors="replace").split()
        method = parts[0] if parts else ""
        path = parts[1].split("?", 1)[0] if len(parts) >= 2 else ""
        await _discard_request_headers(
            reader,
            request_timeout_seconds=request_timeout_seconds,
            max_header_lines=max_header_lines,
        )

        if method not in ("GET", "HEAD"):
            response = _http_response(
                405,
                PLAIN_TEXT_CONTENT_TYPE,
                b"method not allowed\n",
                head_only=method == "HEAD",
            )
        elif path == "/healthz":
            response = _http_response(
                200,
                PLAIN_TEXT_CONTENT_TYPE,
                b"ok\n",
                head_only=method == "HEAD",
            )
        elif path == "/metrics":
            response = _http_response(
                200,
                PROMETHEUS_CONTENT_TYPE,
                (await _render_metrics(render_metrics)).encode("utf-8"),
                head_only=method == "HEAD",
            )
        else:
            response = _http_response(
                404,
                PLAIN_TEXT_CONTENT_TYPE,
                b"not found\n",
                head_only=method == "HEAD",
            )
        writer.write(response)
        await writer.drain()
    except (TimeoutError, ConnectionError):
        return
    except Exception:
        logger.exception(failure_message)
        try:
            writer.write(
                _http_response(500, PLAIN_TEXT_CONTENT_TYPE, b"internal error\n")
            )
            await writer.drain()
        except (ConnectionError, OSError):
            pass
    finally:
        writer.close()
        try:
            await writer.wait_closed()
        except (ConnectionError, OSError):
            pass
