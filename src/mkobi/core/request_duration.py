"""Application-level request duration instrumentation.

Every HTTP request the application handles emits exactly one structured log
record carrying the matched route template, the request method, the response
status and the handling duration in milliseconds. The concrete request path,
query string, headers, body, credentials and any user-supplied identifier are
never part of that record.

Why the route template instead of the path. The edge access log deliberately
prints ``$uri`` and never ``$request_uri`` so user-supplied values in a query
string never reach the log line (``docker/nginx/nginx.conf.template``). The
application record continues that rule by naming the router template
(``/api/v1/dashboards/{dashboard_id}``) instead of the resolved path, and a
request that matched no route logs the stable placeholder ``unmatched`` rather
than the raw path. Consequently an identifier present in the URL cannot appear
through this channel either.

The middleware follows the :class:`~mkobi.core.security_headers.SecurityHeadersMiddleware`
pattern: a Starlette ``BaseHTTPMiddleware`` registered from
``mkobi.app.create_app``. The measured duration covers request handling up to
the point the response starts (headers produced); a streamed body is not
awaited. Emitting the record is exception-safe on purpose: request
observability must never turn a served response into a failed one.
"""

import logging
import time
from typing import Any, Final

from fastapi import Request
from starlette.middleware.base import BaseHTTPMiddleware

from mkobi.core.operational_metrics import record_request_duration

logger = logging.getLogger(__name__)

# Stable placeholder for a request that matched no application route. The raw
# path is never used: it can carry a user-supplied identifier.
UNMATCHED_ROUTE: Final[str] = "unmatched"

# The record field names. Kept in one tuple so the test can pin the exact
# surface and a future addition cannot silently widen what is written.
DURATION_RECORD_FIELDS: Final[tuple[str, ...]] = (
    "route",
    "method",
    "status",
    "duration_ms",
)

# A request that raises an unhandled exception never produced a response, so the
# record reports the status the client finally receives from the error layer.
_INTERNAL_ERROR_STATUS: Final[int] = 500

# Milliseconds are rounded to microseconds before they reach the log line.
_DURATION_MS_PRECISION: Final[int] = 3


def _route_template(request: Request) -> str:
    """Return the matched route template, never the concrete request path.

    FastAPI stamps the resolved ``APIRoute`` on ``scope["route"]`` while
    routing. A mounted sub-application (the SPA static files) and an unmatched
    path leave it unset, which the stable placeholder covers.
    """
    route = request.scope.get("route")
    template = getattr(route, "path", None)
    if isinstance(template, str) and template:
        return template
    return UNMATCHED_ROUTE


def _emit_duration(request: Request, status_code: int, started_at: float) -> None:
    """Write the one duration record; a logging failure is swallowed.

    The field set is exactly :data:`DURATION_RECORD_FIELDS`. Nothing derived
    from ``request.url``, ``request.query_params``, ``request.headers`` or the
    request body is read, so a credential or parameter cannot reach the record.
    """
    try:
        duration_ms = (time.perf_counter() - started_at) * 1000.0
        route = _route_template(request)
        # The bounded histogram/counter observation carries the same route
        # template, a bounded method and the status class; it never reads the
        # path, query string, headers, body or credentials either.
        record_request_duration(
            route=route,
            method=request.method,
            status=status_code,
            duration_ms=duration_ms,
        )
        logger.info(
            "request_duration",
            extra={
                "route": route,
                "method": request.method,
                "status": status_code,
                "duration_ms": round(duration_ms, _DURATION_MS_PRECISION),
            },
        )
    except Exception:
        # Observability must never break the response it observes.
        pass


class RequestDurationMiddleware(BaseHTTPMiddleware):
    """Log one duration record per request, keyed by route template and status."""

    async def dispatch(self, request: Request, call_next: Any) -> Any:
        """Time the request and emit its record on both success and failure.

        Args:
            request: The incoming HTTP request.
            call_next: The next handler in the middleware chain.

        Returns:
            The response produced downstream, unchanged.
        """
        started_at = time.perf_counter()
        try:
            response = await call_next(request)
        except Exception:
            _emit_duration(request, _INTERNAL_ERROR_STATUS, started_at)
            raise
        _emit_duration(request, response.status_code, started_at)
        return response
