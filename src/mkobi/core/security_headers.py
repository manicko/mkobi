"""Security headers shared by the middleware and the unhandled-500 handler.

Provides the single definition of the baseline security headers and the
middleware that stamps them on every response. Both live in ``core/`` - the
lowest layer that can own a cross-stack primitive - so the middleware (used by
``mkobi.app``) and the error layer (``mkobi.utils.exceptions``) can import them
without creating an import cycle.
"""

import logging
from typing import Any

from fastapi import Request
from starlette.middleware.base import BaseHTTPMiddleware

from mkobi.models.enums import EnvironmentEnum

logger = logging.getLogger(__name__)


def build_security_headers() -> dict[str, str]:
    """Return the baseline security headers stamped on every response.

    The single definition both the ``SecurityHeadersMiddleware`` and the
    unhandled-500 handler in ``mkobi.utils.exceptions`` read. The middleware
    adds the two production-only headers (HSTS and CSP) on top; the three
    returned here apply in every environment, so an unhandled 500 that never
    traverses the middleware still carries them (SECB-3).

    Returns:
        dict[str, str]: Header name to value for the environment-independent set.
    """
    return {
        "X-Content-Type-Options": "nosniff",
        "X-XSS-Protection": "1; mode=block",
        "Referrer-Policy": "strict-origin-when-cross-origin",
    }


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    """Middleware to add security headers to all responses.

    Sets security headers at the application layer. Nginx proxies handle X-Frame-Options
    (SAMEORIGIN for iframe compatibility during Dash migration) and other baseline headers.

    Headers include:
    - X-Content-Type-Options: Prevents MIME type sniffing (all environments)
    - X-XSS-Protection: Enables browser XSS filter (all environments)
    - Referrer-Policy: Controls referrer information (all environments)
    - Strict-Transport-Security: Enforces HTTPS connections (HSTS) - production only
    - Content-Security-Policy: Prevents XSS and injection attacks (CSP) - production only
    """

    async def dispatch(self, request: Request, call_next: Any) -> Any:
        """Add security headers to response.

        Args:
            request: The incoming HTTP request.
            call_next: The next handler in the middleware chain.

        Returns:
            Response with security headers added.
        """
        response = await call_next(request)
        for header_name, header_value in build_security_headers().items():
            response.headers[header_name] = header_value

        # Imported lazily: mkobi.config imports mkobi.models, which imports
        # mkobi.utils.exceptions, which imports this module at module level.
        # A module-level get_config import here would close that cycle before
        # mkobi.config has finished initializing.
        from mkobi.config import get_config

        config = get_config()
        if config.environment == EnvironmentEnum.PRODUCTION:
            response.headers["Strict-Transport-Security"] = (
                "max-age=31536000; includeSubDomains"
            )
            response.headers["Content-Security-Policy"] = "default-src 'self'"

        return response
