"""Issuer-local storage for one-time delegated temporary passwords.

The delegated credential is split across two components with different
responsibilities and different data:

* :class:`TempPasswordHolder` keeps the plaintext **only in the issuing
  process's memory**, bounded in size and expiring on a monotonic clock. It is
  never serialized, never written to Redis and never logged.
* :class:`TempPasswordStore` is the public contract used by ``AuthService`` and
  the admin routes. It publishes an **opaque locator** in Redis under the
  caller's handle and owns the one-time claim that returns the plaintext.

Redis therefore never receives a password: the key is the handle and the value
is a fixed marker. A reader that finds a locator but no local entry (for
example, a handle minted by a previous process) claims nothing and reports
"not found", because the plaintext died with the process that issued it.

Deployment gate
---------------
Issuer locality is a **hard release requirement**, not a runtime flag: a handle
is only readable by the process that minted it, so every deploy target must run
a single API issuer (plan 01's single issuer). A topology that still runs
multiple API workers without single-issuer routing must not enable delegated
credential issuance. The TTL-derived maximum for an outstanding handle is the
shipped ``TEMP_PASSWORD_TTL_SECONDS`` value of 86 400 seconds (24 hours);
process exit invalidates outstanding handles earlier than that.
"""

import asyncio
import logging
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Final

import redis.asyncio as aioredis

logger = logging.getLogger(__name__)

# The handle is the Redis key; the value is this fixed, non-secret marker. A
# distinct namespace keeps a locator from ever being confused with the legacy
# plaintext value written by a process that has not been upgraded yet.
_LOCATOR_KEY_PREFIX: Final[str] = "temp_pwd_locator:"
_LOCATOR_MARKER: Final[str] = "temporary-password-locator-v1"

# Outstanding-credential memory bound for one issuer process. Administrators
# issue credentials in human time; a three-figure bound is many orders of
# magnitude above the supported workload and keeps a stuck caller from growing
# the process without limit.
DEFAULT_HOLDER_CAPACITY: Final[int] = 1024

# How often the lifecycle task sweeps expired holder entries. Expiry is also
# enforced lazily on every access, so a longer interval never serves a stale
# credential.
DEFAULT_EXPIRY_CLEANUP_INTERVAL_SECONDS: Final[int] = 300


# --- Exceptions ---


class TempPasswordStoreUnavailableError(Exception):
    """Raised when the temporary-password store cannot be reached.

    A plain ``core``-level type: the store never imports the API or the error
    enum layer, matching the co-located exceptions in ``core/permissions.py``.
    """

    pass


# --- Process-local plaintext holder ---


@dataclass(frozen=True)
class _HolderEntry:
    """One outstanding credential: its plaintext and its monotonic deadline."""

    password: str
    expires_at: float


class TempPasswordHolder:
    """Bounded, process-local holder for outstanding plaintext credentials.

    Purpose
    -------
    Keep a delegated temporary password in the **issuing process's memory only**
    until it is claimed or expires. Nothing here is serialized, and no method
    returns credential material in a log-safe form, so the caller that needs the
    plaintext must claim it explicitly.

    Bound policy
    ------------
    The holder refuses a new entry once it holds ``capacity`` live entries. It
    never evicts an existing entry to make room: dropping a credential that an
    administrator was already told about would be worse than reporting the new
    issuance as failed, so ``put`` returns ``False`` and the caller reports
    ``credential_stored: false``.

    Expiry
    ------
    Deadlines are absolute values on ``time.monotonic``, which is immune to
    wall-clock adjustments. Expired entries are purged lazily on every ``put``
    and are never returned by ``pop``; :meth:`purge_expired` performs the sweep
    explicitly so the application lifecycle can drive it, and
    :meth:`run_expiry_cleanup` is the periodic loop the lifespan starts.

    The plaintext is removed by the claim winner only (``pop``), by a failed
    publication (``discard``), or by process shutdown (``clear``).
    """

    def __init__(
        self,
        capacity: int = DEFAULT_HOLDER_CAPACITY,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        """Initialize the holder.

        Args:
            capacity: Maximum number of live entries. Must be positive.
            clock: Monotonic clock source; tests inject a controllable one.

        Raises:
            ValueError: If ``capacity`` is below one.
        """
        if capacity < 1:
            raise ValueError("TempPasswordHolder capacity must be positive")
        self._capacity = capacity
        self._clock = clock
        self._entries: dict[str, _HolderEntry] = {}

    @property
    def capacity(self) -> int:
        """Return the configured maximum number of live entries."""
        return self._capacity

    def __len__(self) -> int:
        """Return the number of stored entries, expired ones included."""
        return len(self._entries)

    def __contains__(self, token: object) -> bool:
        """Report whether an entry for a handle exists, ignoring expiry."""
        return token in self._entries

    def put(self, token: str, password: str, ttl_seconds: int) -> bool:
        """Store a plaintext credential under ``token`` until it expires.

        Purges expired entries first, then refuses the new entry when the live
        bound is reached. Existing entries are never evicted or overwritten to
        make room.

        Args:
            token: Opaque handle the credential is claimed with.
            password: Plaintext credential. Never logged, never serialized.
            ttl_seconds: Lifetime measured on the holder's monotonic clock.

        Returns:
            bool: ``True`` when the entry was stored, ``False`` when the holder
            is at its bound.
        """
        self.purge_expired()
        if token not in self._entries and len(self._entries) >= self._capacity:
            return False
        self._entries[token] = _HolderEntry(
            password=password,
            expires_at=self._clock() + ttl_seconds,
        )
        return True

    def pop(self, token: str) -> str | None:
        """Remove and return the credential for ``token``.

        The entry is removed whether or not it had already expired, so a spent
        or stale entry cannot be claimed twice.

        Args:
            token: Opaque handle to claim.

        Returns:
            The plaintext credential, or ``None`` when no live entry exists.
        """
        entry = self._entries.pop(token, None)
        if entry is None or entry.expires_at <= self._clock():
            return None
        return entry.password

    def discard(self, token: str) -> None:
        """Remove the entry for ``token`` if one exists."""
        self._entries.pop(token, None)

    def purge_expired(self) -> int:
        """Remove every expired entry and return how many were removed."""
        now = self._clock()
        expired = [
            token
            for token, entry in self._entries.items()
            if entry.expires_at <= now
        ]
        for token in expired:
            del self._entries[token]
        return len(expired)

    def clear(self) -> int:
        """Remove every entry and return how many were discarded."""
        discarded = len(self._entries)
        self._entries.clear()
        return discarded

    async def run_expiry_cleanup(
        self,
        interval_seconds: float = DEFAULT_EXPIRY_CLEANUP_INTERVAL_SECONDS,
    ) -> None:
        """Sweep expired entries on a fixed interval until cancelled.

        Started once by the application lifespan and cancelled on shutdown.
        Access is already expiry-checked, so this only bounds the memory of
        credentials that are issued and never claimed.
        """
        while True:
            await asyncio.sleep(interval_seconds)
            self.purge_expired()


# --- Redis-facing locator registry ---


def _is_locator(value: object) -> bool:
    """Report whether a Redis value is the store's own locator marker."""
    if isinstance(value, bytes):
        return value == _LOCATOR_MARKER.encode("ascii")
    return value == _LOCATOR_MARKER


class TempPasswordStore:
    """One-time temporary password delivery over an opaque Redis locator.

    Purpose
    -------
    A freshly generated temporary password is handed to an administrator once,
    after a registration approval or an admin password reset. The plaintext
    lives only in the issuing process (:class:`TempPasswordHolder`); Redis holds
    an expiring locator under the random ``uuid4()`` handle returned to the
    caller. The handle is never persisted; it exists only in the caller's
    response, in this store's Redis locator and in the holder entry.

    Claim semantics
    ---------------
    ``retrieve`` claims the locator atomically in Redis (``GETDEL``) and only
    then removes the matching holder entry and returns the plaintext, so two
    concurrent claimants -- in this process or in any other -- cannot both win.
    A missing, expired or already spent locator is "not found". A locator
    without a local entry (a previous process, or a credential that expired
    locally first) is also "not found", and the locator is consumed so it cannot
    be replayed.

    TTL is the only expiry. The configured window (``TEMP_PASSWORD_TTL_SECONDS``,
    86 400 seconds by default) bounds both the Redis locator and the holder
    entry, so 86 400 seconds is the TTL-derived maximum for an outstanding
    handle. Process exit invalidates outstanding handles sooner than that. This
    store exposes no revocation surface: no method removes a live token early.

    Write/read contracts
    --------------------
    ``store`` fails open because by the time it runs the caller has already
    committed the credential and raising would destroy a real account;
    ``retrieve`` fails loud because a fault there is not a missing token, and
    reporting "not found" would be a lie the caller cannot detect. A caller that
    wants the fail-open behaviour must ask for it by handling the returned
    ``bool``; the store never chooses it for them.

    Neither operation logs the handle, any fragment of it, or the credential.
    """

    def __init__(
        self,
        redis_client: aioredis.Redis,
        ttl_seconds: int = 86400,
        holder: TempPasswordHolder | None = None,
    ) -> None:
        """Initialize the temporary password store.

        Args:
            redis_client: Async Redis client instance. It only ever sees opaque
                locators.
            ttl_seconds: Time-to-live for an outstanding handle in seconds
                (default: 24 hours).
            holder: Process-local plaintext holder. The lifespan supplies the
                one store per process; a standalone store gets its own so unit
                tests and lifespan-less clients work without extra wiring.
        """
        self._redis = redis_client
        self._ttl = ttl_seconds
        self._holder = holder if holder is not None else TempPasswordHolder()

    @property
    def holder(self) -> TempPasswordHolder:
        """Return the process-local plaintext holder this store reads from."""
        return self._holder

    @property
    def ttl_seconds(self) -> int:
        """Return the configured lifetime of an outstanding handle."""
        return self._ttl

    @staticmethod
    def _locator_key(token: str) -> str:
        """Build the opaque locator key for a handle."""
        return f"{_LOCATOR_KEY_PREFIX}{token}"

    async def store(self, token: str, password: str) -> bool:
        """Hold the credential locally, then publish an opaque locator.

        The plaintext enters the issuer's memory first; the Redis locator is
        published only if that succeeded, and is discarded from memory again if
        the publication faults. That order means a locator never exists without
        a local credential behind it, and a failed publication never leaves a
        phantom entry that a later claim would report as absent after the caller
        was told the credential was stored.

        Fails open on Redis errors: it never raises, and returns ``False`` so the
        caller can report ``credential_stored: false``. ``True`` means the
        locator write completed without a client-visible Redis error.

        Args:
            token: Opaque handle the credential is claimed with.
            password: The plaintext credential. Never sent to Redis.

        Returns:
            bool: ``True`` when the locator was published, ``False`` when the
            holder is full or a Redis fault was caught and swallowed.
        """
        if not self._holder.put(token, password, self._ttl):
            logger.error(
                "Temporary credential holder is full; credential not stored "
                "(capacity=%d)",
                self._holder.capacity,
            )
            return False
        try:
            await self._redis.set(
                self._locator_key(token), _LOCATOR_MARKER, ex=self._ttl
            )
        except Exception as exc:
            self._holder.discard(token)
            # The exception type only: a driver message must never be the thing
            # that carries handle or credential material into a log record.
            logger.error(
                "Failed to publish temporary credential locator: %s",
                type(exc).__name__,
            )
            return False
        logger.info("Temporary credential stored (TTL=%ds)", self._ttl)
        return True

    async def retrieve(self, token: str) -> str | None:
        """Claim the locator atomically, then return the local credential.

        Uses Redis ``GETDEL`` so exactly one claimant can observe the locator.
        Only the winner proceeds to remove the matching holder entry and return
        the plaintext.

        Args:
            token: Opaque handle to claim.

        Returns:
            The stored password string, or ``None`` if the locator is absent,
            expired or already spent, or when no local entry backs it (a
            previous process issued the handle).

        Raises:
            TempPasswordStoreUnavailableError: If the Redis claim faults. The
                store fails loud on a read so a caller can never mistake an
                outage for a missing or spent token.
        """
        try:
            locator = await self._redis.getdel(self._locator_key(token))
        except Exception as exc:
            logger.error(
                "Failed to claim temporary credential locator: %s",
                type(exc).__name__,
            )
            raise TempPasswordStoreUnavailableError(
                "Temporary password store is temporarily unavailable"
            ) from exc

        if not _is_locator(locator):
            logger.warning("Temporary credential not found or already retrieved")
            return None

        password = self._holder.pop(token)
        if password is None:
            logger.warning(
                "Temporary credential locator claimed without a local entry"
            )
            return None
        logger.info("Temporary credential retrieved")
        return password
