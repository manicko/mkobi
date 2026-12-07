"""Scoped byte admission for anonymous request bodies, before application parsing.

FastAPI aggregates and decodes a request body before any ``Depends`` runs, so a
dependency cannot bound the bytes that reach the JSON/form parser. This pure
ASGI middleware sits in front of the router for an exact, small table of
anonymous body routes and refuses an oversized body with one RFC 9457 413 - by
declared ``Content-Length`` when the client announces too much, and otherwise by
counting the bytes actually delivered from ``receive``.

Nothing outside the table is inspected. Uploads, managed-batch admission and
every authenticated route match no entry and pass straight through, so their
own (already stronger) limits are untouched. The middleware does not buffer:
every ``http.request`` chunk is forwarded to the wrapped application unchanged,
which is what keeps it compatible with a future streaming multipart parser.
"""

from __future__ import annotations

import logging
from typing import Final

from starlette.types import ASGIApp, Message, Receive, Scope, Send

from mkobi.models.auth import MAX_AUTH_ENVELOPE_BYTES
from mkobi.models.data import MAX_CLIENT_ERROR_BODY_BYTES
from mkobi.models.enums import ErrorCode
from mkobi.utils.exceptions import build_problem_response

logger = logging.getLogger(__name__)


class _BodyTooLarge(BaseException):
    """Private control-flow signal raised from the wrapped ``receive``.

    It derives from ``BaseException`` rather than ``Exception`` on purpose. The
    installed FastAPI wraps the body read in ``try/except Exception`` and turns
    any ordinary exception into a generic 400 ("There was an error parsing the
    body"); Starlette's ``ExceptionMiddleware`` and the route-level
    ``wrap_app_handling_exceptions`` also catch ``Exception``. A ``BaseException``
    passes through all of them untouched, so the sentinel reaches this
    middleware, which consumes it and renders the single 413 response. It is
    private and never escapes the middleware.
    """


# One ``(method, suffix, ceiling, detail)`` entry per anonymous body route. The
# suffix is joined to the live API prefix at construction, so ``app.py`` remains
# the single authority for the mount path and this table can never hard-code a
# second copy of it. Uploads and managed admission are deliberately absent: they
# are parameterized routes with their own limits.
ADMISSION_ROUTE_LIMITS: Final[tuple[tuple[str, str, int, str], ...]] = (
    (
        "POST",
        "/client-errors",
        MAX_CLIENT_ERROR_BODY_BYTES,
        "Client error report exceeds the maximum allowed size",
    ),
    (
        "POST",
        "/auth/login",
        MAX_AUTH_ENVELOPE_BYTES,
        "Request body exceeds the maximum allowed size",
    ),
    (
        "POST",
        "/auth/login/form",
        MAX_AUTH_ENVELOPE_BYTES,
        "Request body exceeds the maximum allowed size",
    ),
    (
        "POST",
        "/auth/register-request",
        MAX_AUTH_ENVELOPE_BYTES,
        "Request body exceeds the maximum allowed size",
    ),
)


def _declared_content_length(scope: Scope) -> int | None:
    """Return the declared ``Content-Length``, or ``None`` when unusable.

    An absent, non-integer or negative value is ignored rather than trusted:
    the receive wrapper still counts the delivered bytes, so an unusable
    declaration can never become a bypass.
    """
    for name, value in scope.get("headers", []):
        if name.lower() == b"content-length":
            try:
                declared = int(value)
            except (TypeError, ValueError):
                return None
            return declared if declared >= 0 else None
    return None


class RequestBodyAdmissionMiddleware:
    """Bound declared and delivered bytes for the anonymous body routes.

    The middleware is registered before the CORS/GZip/SecurityHeaders layers so
    it is wrapped by them at runtime (Starlette inserts each new middleware at
    the front): the 413 it produces therefore still receives the security
    headers and, in a deployment with an allowed origin, the CORS headers. It
    sits outside ``ExceptionMiddleware`` and cannot raise ``AppException``, so
    it renders its own problem document through
    :func:`mkobi.utils.exceptions.build_problem_response`.

    Extension seam for plan 10 (streaming multipart): ``route_limits`` accepts
    additional **exact** ``(method, suffix, ceiling, detail)`` entries only.
    Multipart routes are parameterized, so no table entry can match them: plan
    10 must extend the matcher (or supply resolved paths) and can then reuse
    the wrapped ``receive``, which is the genuinely shared seam - the single
    attach point for byte accounting, parser-slot acquire/release and
    parser-tempfile tracking. Every ``http.request`` chunk is forwarded
    unchanged - never buffered and never pre-filled into ``request._body`` - so
    the parser spools exactly as it would without this middleware.
    """

    def __init__(
        self,
        app: ASGIApp,
        api_prefix: str,
        route_limits: tuple[tuple[str, str, int, str], ...] = ADMISSION_ROUTE_LIMITS,
    ) -> None:
        self.app = app
        self._route_limits: dict[tuple[str, str], tuple[int, str]] = {
            (method, api_prefix + suffix): (ceiling, detail)
            for method, suffix, ceiling, detail in route_limits
        }

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        limit = self._route_limits.get((
            scope.get("method", "").upper(),
            scope.get("path", ""),
        ))
        if limit is None:
            # Not one of the bounded routes: no inspection, no accounting. This
            # is how uploads, managed admission and authenticated routes keep
            # their own limits.
            await self.app(scope, receive, send)
            return

        ceiling, detail = limit
        declared = _declared_content_length(scope)
        if declared is not None and declared > ceiling:
            # Refuse before the application is invoked at all.
            response = build_problem_response(ErrorCode.FILE_TOO_LARGE, detail=detail)
            await response(scope, receive, send)
            return

        await self._guard_delivered_bytes(scope, receive, send, ceiling, detail)

    async def _guard_delivered_bytes(
        self,
        scope: Scope,
        receive: Receive,
        send: Send,
        ceiling: int,
        detail: str,
    ) -> None:
        """Forward the body unchanged while counting it and abort on overflow.

        Every ``http.request`` chunk is passed through untouched so the parser
        streams it exactly as delivered. Once the cumulative total exceeds the
        ceiling the wrapped ``receive`` raises the private sentinel, which
        unwinds the body read and the route handler before either can run.
        """
        delivered = 0
        disconnected = False
        response_started = False
        breached = False

        async def guarded_receive() -> Message:
            nonlocal delivered, disconnected
            message = await receive()
            if message["type"] == "http.request":
                if not disconnected:
                    delivered += len(message.get("body", b""))
                    if delivered > ceiling:
                        raise _BodyTooLarge
            elif message["type"] == "http.disconnect":
                # A disconnect is not an oversize event: stop accounting and
                # forward it so the application sees the normal signal.
                disconnected = True
            return message

        async def guarded_send(message: Message) -> None:
            nonlocal response_started
            if message["type"] == "http.response.start":
                response_started = True
            if breached:
                # Suppress anything still trying to send while the aborted
                # request unwinds, so the client receives exactly one response.
                return
            await send(message)

        try:
            await self.app(scope, guarded_receive, guarded_send)
        except _BodyTooLarge:
            if response_started:
                # The response was already begun before the abort; it cannot be
                # replaced with a 413, so record the anomaly and leave it alone.
                logger.error(
                    "Body admission breach after response start: path=%s",
                    scope.get("path"),
                )
                return
            breached = True
            logger.warning(
                "Request body exceeds the admission ceiling: path=%s ceiling=%d",
                scope.get("path"),
                ceiling,
            )
            response = build_problem_response(ErrorCode.FILE_TOO_LARGE, detail=detail)
            await response(scope, receive, send)
