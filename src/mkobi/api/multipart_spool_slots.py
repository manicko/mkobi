"""Process-wide bound on the multipart bodies that may be parsed at once.

FastAPI parses a form/multipart body inside the generated request handler,
*before* the endpoint and before any ``Depends`` resolves: ``get_request_handler``
calls ``await request.form()`` itself (``fastapi/routing.py``). Starlette's
``MultiPartParser`` is what spools an oversized part into ``TMPDIR``. A slot
taken in the route function, or in a dependency, is therefore taken after the
spooled part already exists, and it bounds handler throughput rather than spool
residency.

The bound therefore wraps the generated handler, following the shipped
``AdmissionJsonGuardRoute`` pattern: :class:`MultipartSpoolSlotRoute` acquires
one slot before the body is read and releases it when the handler returns, so
at most ``upload.spool_parser_slots`` admissions hold a spooled body at a time --
the same count ``UploadSettings.validate_spool_capacity`` sized the mount for.

The slot is held for the whole request, not just the parse. Starlette spools the
part first and then hands it to the endpoint as an ``UploadFile``, so the
spooled bytes still occupy ``TMPDIR`` while the handler streams them; releasing
early would leave that residency unbounded. The operational consequence is
deliberate and documented: concurrent multipart admissions are capped at the
configured slot count.

A full set of slots is refused immediately, never waited on. A queue of waiting
admissions would hold their own bytes in the server or the network while the
spool fills with the admitted ones, which is exactly the exhaustion the startup
capacity check exists to rule out. The refusal reuses the published retryable
capacity problem (``UPLOAD_STORAGE_UNAVAILABLE`` with ``Retry-After``), so an
over-capacity admission is never reported as a spool write failure.
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable, Coroutine
from dataclasses import dataclass
from typing import Any, Final

from fastapi import FastAPI, Request, Response
from fastapi.routing import APIRoute

from mkobi.config import get_config
from mkobi.utils import staging_capacity

logger = logging.getLogger(__name__)

# Where the limiter lives on the application. One attribute name so the factory
# that installs it and the guard that reads it cannot drift apart.
STATE_ATTRIBUTE: Final[str] = "multipart_spool_slots"

# The refusal reason. It names no path, no byte count and no configured slot
# count: the guard runs before authorization, so an unadmitted caller must not
# read the deployment's capacity policy off it.
REFUSAL_REASON: Final[str] = "every multipart parser slot is in use"


@dataclass(frozen=True)
class MultipartSpoolObservation:
    """A read-only snapshot of the process-wide parser-slot state.

    A fixed-size record, not a second admission object: it copies the values
    the limiter already owns, so the health surface can never enforce a bound
    the request path does not.

    Attributes:
        slots: The configured number of concurrent parser slots.
        in_use: Slots held right now; the same value the guard enforces.
        refusals: Admissions refused because every slot was held, cumulative
            since the process started.
        peak_in_use: The largest ``in_use`` any acquisition has produced in
            this process. Updated on every acquisition, so it is a whole-run
            high-water mark rather than a periodic sample, and it can never
            exceed ``slots``.
    """

    slots: int
    in_use: int
    refusals: int
    peak_in_use: int


class MultipartSpoolSlotLimiter:
    """A process-wide, non-blocking bound on concurrent multipart parsers.

    The count is read and changed on the event loop thread only: one request is
    parsed and handled in one loop, and no path hands this object to a worker
    thread. :meth:`try_acquire` therefore decides and takes a slot in one
    uninterrupted step, and it never waits -- waiting is what would let queued
    admissions compete for the spool the check sized for the admitted ones.

    The operational counters (:attr:`refusals` and :attr:`peak_in_use`) inherit
    that guarantee: the only mutation sites in the tree are
    :meth:`MultipartSpoolSlotRoute.guarded`'s synchronous acquire and its
    ``finally`` release, both on the loop thread, so the increments need no lock
    and cannot block. :meth:`observation` reads them with no ``await`` in
    between, so a reader on that thread sees one complete snapshot.

    Args:
        slots: The number of admissions that may hold a spooled body at once.
    """

    def __init__(self, slots: int) -> None:
        """Create a limiter that admits at most ``slots`` parsers at once.

        Raises:
            ValueError: If ``slots`` is not at least 1.
        """
        if slots < 1:
            raise ValueError(f"multipart parser slots must be at least 1, got {slots}")
        self._slots = slots
        self._in_use = 0
        # Operational counters beside the authoritative admission state, not a
        # copy of it: the bound is decided by ``_in_use``/``_slots`` alone.
        self._refusals = 0
        self._peak_in_use = 0

    @property
    def slots(self) -> int:
        """The configured number of concurrent parser slots."""
        return self._slots

    @property
    def in_use(self) -> int:
        """Slots currently held, exposed so the bound is observable."""
        return self._in_use

    @property
    def refusals(self) -> int:
        """Admissions refused for lack of a free slot, cumulative."""
        return self._refusals

    @property
    def peak_in_use(self) -> int:
        """The whole-run high-water mark of :attr:`in_use`; ``<= slots``."""
        return self._peak_in_use

    def observation(self) -> MultipartSpoolObservation:
        """Return a read-only snapshot of the current slot state.

        Returns:
            MultipartSpoolObservation: ``slots``, ``in_use``, ``refusals`` and
                ``peak_in_use`` exactly as this limiter holds them.
        """
        return MultipartSpoolObservation(
            slots=self._slots,
            in_use=self._in_use,
            refusals=self._refusals,
            peak_in_use=self._peak_in_use,
        )

    def try_acquire(self) -> bool:
        """Take one slot if one is free, without ever waiting.

        A successful acquisition advances the high-water mark in the same
        constant-time step that takes the slot, so the peak is built from every
        admission rather than from a periodic sample.

        Returns:
            bool: ``True`` when a slot was taken, ``False`` when every slot is
                already held. A ``False`` result must be refused, not retried.
        """
        if self._in_use >= self._slots:
            self._refusals += 1
            return False
        self._in_use += 1
        if self._in_use > self._peak_in_use:
            self._peak_in_use = self._in_use
        return True

    def release(self) -> None:
        """Return one slot taken by :meth:`try_acquire`.

        Raises:
            RuntimeError: If no slot is held, which means a release path ran
                without a matching acquisition. Failing loudly keeps a double
                release from silently widening the bound.
        """
        if self._in_use < 1:
            raise RuntimeError("multipart parser slot released without an acquisition")
        self._in_use -= 1


def install(app: FastAPI, slots: int) -> MultipartSpoolSlotLimiter:
    """Create the process-wide limiter and publish it on ``app.state``.

    Called once by :func:`mkobi.app.create_app`, so one application owns exactly
    one limiter for every multipart admission it serves.

    Args:
        app: The application the limiter belongs to.
        slots: The configured ``upload.spool_parser_slots`` count.

    Returns:
        MultipartSpoolSlotLimiter: The installed limiter.
    """
    limiter = MultipartSpoolSlotLimiter(slots)
    setattr(app.state, STATE_ATTRIBUTE, limiter)
    return limiter


# Guards the lazy arm below so two first requests can never install two limiters
# on one application, which would double the admitted count.
_INSTALL_GUARD = threading.Lock()


def limiter_for(app: FastAPI) -> MultipartSpoolSlotLimiter:
    """Return the application's limiter, installing the configured one once.

    ``create_app`` installs it eagerly. The lazy arm covers an application
    assembled without the factory -- a router mounted on a bare ``FastAPI`` in a
    test, for instance. The bound is a property of the process, so such an
    application must still enforce it instead of admitting without a limit.

    Args:
        app: The application serving the multipart admission.

    Returns:
        MultipartSpoolSlotLimiter: The application's process-wide limiter.
    """
    existing: MultipartSpoolSlotLimiter | None = getattr(
        app.state, STATE_ATTRIBUTE, None
    )
    if existing is not None:
        return existing
    with _INSTALL_GUARD:
        existing = getattr(app.state, STATE_ATTRIBUTE, None)
        if existing is None:
            existing = install(app, get_config().upload.spool_parser_slots)
    return existing


class MultipartSpoolSlotRoute(APIRoute):
    """An ``APIRoute`` that holds one parser slot for one multipart admission.

    ``get_route_handler`` returns the generated handler wrapped by the slot
    guard, so the slot is taken before ``await request.form()`` and released in a
    ``finally``. A validation refusal, a capacity refusal, an unhandled exception
    and a client disconnect all return the slot through that one path.

    Attach it with ``route_class_override`` on the two multipart admissions only:
    the legacy ``POST /upload/{dashboard_id}`` and the managed
    ``PUT .../ingestion-batches/{batch_id}/members/{member_id}``.
    """

    def get_route_handler(self) -> Callable[[Request], Coroutine[Any, Any, Response]]:
        """Return the parent handler wrapped by the parser-slot guard."""
        handler = super().get_route_handler()

        async def guarded(request: Request) -> Response:
            limiter = limiter_for(request.app)
            if not limiter.try_acquire():
                logger.warning(
                    "Multipart parser slots exhausted; refusing the admission",
                    extra={"in_use": limiter.in_use, "slots": limiter.slots},
                )
                raise staging_capacity.storage_unavailable_error(REFUSAL_REASON)
            try:
                return await handler(request)
            finally:
                limiter.release()

        return guarded


__all__ = [
    "MultipartSpoolObservation",
    "MultipartSpoolSlotLimiter",
    "MultipartSpoolSlotRoute",
    "REFUSAL_REASON",
    "STATE_ATTRIBUTE",
    "install",
    "limiter_for",
]
