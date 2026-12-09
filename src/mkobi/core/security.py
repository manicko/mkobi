"""Security module for password hashing and JWT token handling."""

import logging
from datetime import UTC, datetime, timedelta
from typing import Any, Final
from uuid import UUID

import bcrypt
import redis
import redis.asyncio as aioredis
from fastapi import Response
from jose import JWTError, jwt

from mkobi.config import get_config

logger = logging.getLogger(__name__)


def _get_config() -> Any:
    """Get config with validation that JWT secret is configured.

    Returns the cached config singleton. Does not mutate the config.

    Raises:
        ValueError: If JWT__SECRET_KEY is not configured (production always has it set).
    """
    config = get_config()
    if config.jwt.secret_key is None:
        raise ValueError(
            "JWT__SECRET_KEY must be configured. "
            "Set JWT__SECRET_KEY environment variable."
        )
    return config


# Constants
SALT_ROUNDS: int = 12
MAX_PASSWORD_LENGTH: int = 72
BLACKLIST_PREFIX: str = "token_blacklist:"
REFRESH_TOKEN_BLACKLIST_PREFIX: str = "refresh_token_blacklist:"

# Per-user withdrawal marker. The writer and the two readers spell the key
# through ``user_revocation_marker_key`` so the three cannot drift apart.
USER_REVOCATION_PREFIX: str = "user_tokens_revoked:"

# The claim that fixes a session family's authentication instant. It is minted
# on every freshly issued token and carried unchanged through refresh, so the
# user-wide withdrawal comparison and the absolute lifetime share one origin.
SESSION_STARTED_AT_CLAIM: str = "session_started_at"

MILLIS_PER_SECOND: int = 1000
MILLIS_PER_MINUTE: int = 60_000

# Cookie security defaults
COOKIE_HTTPONLY: bool = True
COOKIE_SAMESITE: str = "strict"
COOKIE_NAME: str = "mkobi_refresh_token"

# One server-side operation decides admission and establishes the fixed
# window, so a concurrent burst cannot slip through the read-then-write gap
# between two round trips. ``KEYS[1]`` is the bucket, ``ARGV[1]`` the ceiling
# and ``ARGV[2]`` the window in seconds.
#
# Semantics:
#   * blocked (``current >= max_attempts``): never increments; gives a legacy
#     counter without an expiry a bounded lifetime in the same operation while
#     retaining its count; returns ``{0, positive_remaining_seconds}``.
#   * allowed: increments; sets expiry only when the bucket had none (a new
#     key, or a legacy key that predates the atomic form); returns ``{1, 0}``.
# An existing live TTL is never refreshed, so the window is fixed rather than
# sliding. The remaining window is derived from the same PTTL the operation
# reads, so ``Retry-After`` cannot disagree with the actual deadline.
ATOMIC_RATE_LIMIT_SCRIPT: Final[str] = """
local key = KEYS[1]
local max_attempts = tonumber(ARGV[1])
local ttl = tonumber(ARGV[2])

local current = tonumber(redis.call('GET', key) or '0')

local function remaining_seconds()
    local pttl = redis.call('PTTL', key)
    if pttl and pttl > 0 then
        local seconds = math.ceil(pttl / 1000)
        if seconds < 1 then
            seconds = 1
        end
        return seconds
    end
    return ttl
end

if current >= max_attempts then
    if redis.call('PTTL', key) < 0 then
        redis.call('EXPIRE', key, ttl)
    end
    return {0, remaining_seconds()}
end

local new_value = redis.call('INCR', key)
if new_value == 1 then
    redis.call('EXPIRE', key, ttl)
elseif redis.call('PTTL', key) < 0 then
    redis.call('EXPIRE', key, ttl)
end
return {1, 0}
""".strip()


def current_time_millis() -> int:
    """Return the current UTC time in epoch **milliseconds**.

    This is the single clock seam for token minting, the absolute session
    deadline and the withdrawal marker, all of which use the same unit as the
    signed ``iat`` and ``session_started_at`` claims. Tests freeze time by
    monkeypatching this module attribute; no other wall-clock read participates
    in those decisions.
    """
    return int(datetime.now(UTC).timestamp() * MILLIS_PER_SECOND)


class InvalidSessionOriginError(ValueError):
    """Raised when a signed session origin is not a usable epoch-millisecond value.

    The caller must treat this as an invalid credential, never as "no origin":
    falling back to the request time would extend the family's absolute lifetime
    every time the claim is malformed.
    """


def session_origin_from_claims(claims: dict[str, Any]) -> int | None:
    """Return the session origin fixed at sign-in, in epoch milliseconds.

    The origin is the signed ``session_started_at`` claim when present. A legacy
    token without it falls back to its signed ``iat`` exactly once; the rotation
    that reads it mints the claim on the replacement token, so the fallback
    cannot repeat indefinitely. The refresh request time is never used.

    A malformed, boolean, negative or future-dated claim raises
    :class:`InvalidSessionOriginError` rather than being replaced, because a
    substituted origin would silently move the absolute deadline. A token with
    neither claim nor a usable ``iat`` returns ``None``; the refresh route
    refuses that case, while the access gate keeps its fail-closed marker
    comparison.
    """
    claim = claims.get(SESSION_STARTED_AT_CLAIM)
    if claim is not None:
        if isinstance(claim, bool) or not isinstance(claim, int) or claim < 0:
            raise InvalidSessionOriginError(
                "session origin claim is not an epoch-millisecond integer"
            )
        if claim > current_time_millis():
            raise InvalidSessionOriginError("session origin claim is in the future")
        return claim

    issued_at = claims.get("iat")
    if isinstance(issued_at, bool) or not isinstance(issued_at, int):
        return None
    return issued_at


def session_deadline_millis(session_started_at: int) -> int:
    """Return a refresh family's absolute deadline in epoch milliseconds.

    The configured refresh lifetime is the absolute lifetime of the session
    family, counted from the origin fixed at sign-in rather than from the most
    recent rotation.
    """
    lifetime_minutes = int(_get_config().jwt.refresh_token_expire_minutes)
    return session_started_at + lifetime_minutes * MILLIS_PER_MINUTE


def remaining_session_lifetime_seconds(deadline_millis: int) -> int:
    """Return whole seconds remaining before ``deadline_millis``, at least one.

    The caller refuses an expired session before computing the cookie age. The
    floor of one second keeps a successful rotation from writing ``Max-Age=0``,
    which would delete the cookie it just minted when less than a second of
    lifetime remains.
    """
    remaining_millis = deadline_millis - current_time_millis()
    return max(1, remaining_millis // MILLIS_PER_SECOND)


def session_lifetime_expired(deadline_millis: int) -> bool:
    """Return True at or after a family's absolute deadline.

    The boundary convention is exclusive: a session is valid while
    ``now < deadline`` and refused once ``now >= deadline``. The minted token
    expiry uses the same instant, so the family cannot be used past it.
    """
    return current_time_millis() >= deadline_millis


class RevocationStoreUnavailableError(Exception):
    """Raised when the token revocation store cannot be read.

    This is a store fault, not a credential verdict: it says nothing about
    whether the token is valid or revoked, only that the store could not answer.
    Callers must map it to a dependency-outage response rather than to an
    authentication failure, so a degraded Redis does not become a mass logout.
    """

    pass


def _generate_jti() -> str:
    """Generate a unique JWT ID for token identification.

    Returns:
        str: Unique identifier string for JWT.
    """
    import secrets

    return secrets.token_urlsafe(32)


class RateLimiter:
    """Synchronous fixed-window rate limiter.

    This adapter shares the atomic Lua primitive with
    :class:`AsyncRateLimiter`, but it has no caller in ``src/`` today: every
    request path uses the async adapter. It is retained as a documented,
    tested parity implementation so the two forms cannot drift, not as dead
    code to delete.
    """

    def __init__(self, redis_client: redis.Redis, fail_closed: bool = True) -> None:
        self._redis = redis_client
        self._fail_closed = fail_closed

    def check_rate_limit(
        self, key: str, max_attempts: int, ttl: int
    ) -> tuple[bool, int | None]:
        """Check if request is allowed under rate limit.

        Admission and expiry are decided by a single atomic ``EVAL``, so no
        burst can pass between a read and a write.

        Args:
            key: Unique identifier for rate limiting scope (e.g., user ID or IP).
            max_attempts: Maximum allowed attempts within the TTL window.
            ttl: Time-to-live in seconds for the rate limit key.

        Returns:
            Tuple of (allowed, retry_after_seconds). If rate limit exceeded,
            retry_after_seconds contains the remaining TTL for Retry-After header.
        """
        try:
            result = self._redis.eval(
                ATOMIC_RATE_LIMIT_SCRIPT, 1, key, max_attempts, ttl
            )
            allowed_flag, retry_after = result[0], result[1]
            if int(allowed_flag) == 1:
                return True, None
            logger.warning("Rate limit exceeded for key: %s", key)
            retry_seconds = int(retry_after)
            return False, retry_seconds if retry_seconds > 0 else ttl
        except Exception as e:
            logger.error("Rate limiter Redis error for key %s: %s", key, e)
            if self._fail_closed:
                logger.critical(
                    "Rate limiter FAIL-CLOSED: rejecting request for key %s "
                    "(Redis unavailable)",
                    key,
                )
                return False, ttl
            logger.warning(
                "Rate limiter fail-open: allowing request for key %s "
                "(Redis unavailable)",
                key,
            )
            return True, None


class AsyncRateLimiter:
    def __init__(self, redis_client: aioredis.Redis, fail_closed: bool = True) -> None:
        self._redis = redis_client
        self._fail_closed = fail_closed

    async def check_rate_limit(
        self, key: str, max_attempts: int, ttl: int
    ) -> tuple[bool, int | None]:
        """Check if request is allowed under rate limit.

        Admission and expiry are decided by a single atomic ``EVAL``, so no
        concurrent request can pass between a read and a write.

        Args:
            key: Unique identifier for rate limiting scope (e.g., user ID or IP).
            max_attempts: Maximum allowed attempts within the TTL window.
            ttl: Time-to-live in seconds for the rate limit key.

        Returns:
            Tuple of (allowed, retry_after_seconds). If rate limit exceeded,
            retry_after_seconds contains the remaining TTL for Retry-After header.
        """
        try:
            result = await self._redis.eval(
                ATOMIC_RATE_LIMIT_SCRIPT, 1, key, max_attempts, ttl
            )
            allowed_flag, retry_after = result[0], result[1]
            if int(allowed_flag) == 1:
                return True, None
            logger.warning("Rate limit exceeded for key: %s", key)
            retry_seconds = int(retry_after)
            return False, retry_seconds if retry_seconds > 0 else ttl
        except Exception as e:
            logger.error("Rate limiter Redis error for key %s: %s", key, e)
            if self._fail_closed:
                logger.critical(
                    "Rate limiter FAIL-CLOSED: rejecting request for key %s "
                    "(Redis unavailable)",
                    key,
                )
                return False, ttl
            logger.warning(
                "Rate limiter fail-open: allowing request for key %s "
                "(Redis unavailable)",
                key,
            )
            return True, None


def _truncate_password(password: str) -> str:
    """Truncate password to 72 bytes (bcrypt limit) at character boundary.

    Bcrypt has a limitation on password length - 72 bytes.
    Truncation happens at character boundary to avoid splitting multi-byte UTF-8 characters.

    Args:
        password: Original password string.

    Returns:
        str: Password truncated to 72 bytes or less, preserving valid UTF-8.
    """
    encoded = password.encode("utf-8")
    if len(encoded) <= MAX_PASSWORD_LENGTH:
        return password

    # Truncate at character boundary to prevent invalid UTF-8 sequences
    truncated_chars = []
    current_byte_len = 0
    for char in password:
        char_byte_len = len(char.encode("utf-8"))
        if current_byte_len + char_byte_len > MAX_PASSWORD_LENGTH:
            break
        truncated_chars.append(char)
        current_byte_len += char_byte_len

    truncated = "".join(truncated_chars)
    truncated_byte_len = len(truncated.encode("utf-8"))
    logger.warning(
        "Password truncated from %d bytes to %d bytes (character boundary preservation)",
        len(encoded),
        truncated_byte_len,
    )
    return truncated


def hash_password(password: str) -> str:
    """Hash password using bcrypt.

    Uses bcrypt algorithm with specified number of salt rounds (SALT_ROUNDS=12).
    Password is truncated to 72 bytes before hashing, as bcrypt has
    a limitation on maximum password length.

    Args:
        password: Password as a regular string.

    Returns:
        str: Password hash in bcrypt format.

    Example:
        >>> hash = hash_password("my_secure_password")
        >>> isinstance(hash, str)
        True
    """
    truncated_password = _truncate_password(password)
    password_bytes = truncated_password.encode("utf-8")
    salt = bcrypt.gensalt(rounds=SALT_ROUNDS)
    password_hash = bcrypt.hashpw(password_bytes, salt)
    logger.debug("Password hashed successfully")
    return password_hash.decode("latin-1")


def verify_password(password: str, hashed_password: str) -> bool:
    """Verify password against hash.

    Compares provided password with stored bcrypt hash.
    Password is truncated to 72 bytes before verification.

    Args:
        password: Password as a regular string to verify.
        hashed_password: Password hash stored in database.

    Returns:
        bool: True if password matches hash, False otherwise.

    Example:
        >>> hash = hash_password("my_password")
        >>> verify_password("my_password", hash)
        True
        >>> verify_password("wrong_password", hash)
        False
    """
    truncated_password = _truncate_password(password)
    password_bytes = truncated_password.encode("utf-8")
    hash_bytes = hashed_password.encode("latin-1")
    try:
        result = bcrypt.checkpw(password_bytes, hash_bytes)
        if result:
            logger.debug("Password verified successfully")
        else:
            logger.warning("Password verification failed")
        return result
    except (ValueError, TypeError) as e:
        logger.error("Error verifying password: %s", e)
        return False


def create_access_token(
    data: dict[str, Any],
    expires_delta: timedelta | None = None,
    *,
    session_started_at: int | None = None,
    absolute_expiry: int | None = None,
) -> str:
    """Create JWT access token with specified data.

    Token contains provided data, expiration time (exp), issued-at time (iat)
    in epoch milliseconds, a signed session origin (``session_started_at``) in
    the same unit, and a jti (JWT ID) for token revocation support. The iat
    claim is the issuance time; the origin claim is the instant the session
    family authenticated, so a refreshed token never advances past a withdrawal
    marker. If the origin is not supplied it defaults to the issuance time, so
    hand-built tokens remain valid.
    If expires_delta is not specified, uses the configured lifetime
    (default 15 minutes, from ``jwt.access_token_expire_minutes``, the source
    of truth). ``absolute_expiry`` caps the result at a session family's
    deadline in epoch milliseconds.

    Args:
        data: Data to include in the token (e.g., user_id, email).
        expires_delta: Additional token lifetime.
            If None, uses value from config.
        session_started_at: Session origin in epoch milliseconds. When None,
            the current time is used.
        absolute_expiry: Absolute session deadline in epoch milliseconds, or
            None when no family deadline applies.

    Returns:
        str: Encoded JWT token.

    Example:
        >>> token = create_access_token({"user_id": 1, "email": "user@example.com"})
        >>> isinstance(token, str)
        True
    """
    config = _get_config()
    to_encode = data.copy()
    # Convert UUID objects to strings for JWT serialization
    for key, value in to_encode.items():
        if isinstance(value, UUID):
            to_encode[key] = str(value)

    now_millis = current_time_millis()
    if expires_delta:
        lifetime_millis = int(expires_delta.total_seconds() * MILLIS_PER_SECOND)
    else:
        lifetime_millis = config.jwt.access_token_expire_minutes * MILLIS_PER_MINUTE
    expiry_millis = now_millis + lifetime_millis
    if absolute_expiry is not None:
        expiry_millis = min(expiry_millis, absolute_expiry)
    to_encode.update({
        "exp": datetime.fromtimestamp(expiry_millis / MILLIS_PER_SECOND, tz=UTC),
        "iat": now_millis,
        SESSION_STARTED_AT_CLAIM: (
            now_millis if session_started_at is None else session_started_at
        ),
        "jti": _generate_jti(),
    })
    secret_key = config.jwt.secret_key
    if secret_key is None:
        raise ValueError("JWT_SECRET_KEY must be configured")
    encoded_jwt: str = jwt.encode(
        to_encode,
        secret_key,
        algorithm=config.jwt.algorithm,
    )
    logger.info("JWT token created successfully")
    return encoded_jwt


def create_refresh_token(
    data: dict[str, Any],
    *,
    session_started_at: int | None = None,
    absolute_expiry: int | None = None,
) -> str:
    """Create JWT refresh token with extended expiration.

    Token contains provided data, expiration time (exp), issued-at time (iat)
    in epoch milliseconds, a signed session origin (``session_started_at``) in
    the same unit, and a jti (JWT ID) for token revocation support. The iat
    claim stays the issuance time; the origin claim is carried unchanged through
    rotation. If the origin is not supplied it defaults to the issuance time,
    so hand-built tokens remain valid.
    Uses refresh_token_expire_minutes from config (default 7 days = 10080 minutes).
    ``absolute_expiry`` caps the expiry at a session family's deadline in epoch
    milliseconds.

    Args:
        data: Data to include in the token (e.g., user_id, email).
        session_started_at: Session origin in epoch milliseconds. When None,
            the current time is used.
        absolute_expiry: Absolute session deadline in epoch milliseconds, or
            None when no family deadline applies.

    Returns:
        str: Encoded JWT refresh token.

    Example:
        >>> token = create_refresh_token({"user_id": 1, "email": "user@example.com"})
        >>> isinstance(token, str)
        True
    """
    config = _get_config()
    to_encode = data.copy()
    # Convert UUID objects to strings for JWT serialization
    for key, value in to_encode.items():
        if isinstance(value, UUID):
            to_encode[key] = str(value)

    now_millis = current_time_millis()
    expiry_millis = (
        now_millis + config.jwt.refresh_token_expire_minutes * MILLIS_PER_MINUTE
    )
    if absolute_expiry is not None:
        expiry_millis = min(expiry_millis, absolute_expiry)
    to_encode.update({
        "exp": datetime.fromtimestamp(expiry_millis / MILLIS_PER_SECOND, tz=UTC),
        "iat": now_millis,
        SESSION_STARTED_AT_CLAIM: (
            now_millis if session_started_at is None else session_started_at
        ),
        "jti": _generate_jti(),
    })
    secret_key = config.jwt.secret_key
    if secret_key is None:
        raise ValueError("JWT_SECRET_KEY must be configured")
    encoded_jwt: str = jwt.encode(
        to_encode,
        secret_key,
        algorithm=config.jwt.algorithm,
    )
    logger.info("JWT refresh token created successfully")
    return encoded_jwt


def decode_token(token: str) -> dict[str, Any] | None:
    """Decode and validate JWT token.

    Verifies token signature and expiration time (exp).
    Returns None on decode or validation error.

    Args:
        token: JWT token to decode.

    Returns:
        dict[str, Any] | None: Decoded token data or None,
            if token is invalid.

    Example:
        >>> token = create_access_token({"user_id": 1})
        >>> data = decode_token(token)
        >>> data["user_id"]
        1
        >>> decode_token("invalid.token.here") is None
        True
    """
    config = _get_config()
    secret_key = config.jwt.secret_key
    if secret_key is None:
        raise ValueError("JWT_SECRET_KEY must be configured")
    try:
        payload: dict[str, Any] = jwt.decode(
            token,
            secret_key,
            algorithms=[config.jwt.algorithm],
        )
        logger.debug("JWT token decoded successfully")
        return payload
    except JWTError as e:
        logger.error("JWT token decode error: %s", e)
        return None
    except Exception as e:
        logger.error("Unexpected error decoding token: %s", e)
        return None


def validate_refresh_token(token: str) -> dict[str, Any] | None:
    """Validate a refresh token and return payload if valid.

    Verifies token signature and expiration time.
    Returns None for expired or invalid tokens.
    Used by the cookie-based refresh endpoint to extract user data.

    Args:
        token: JWT refresh token to validate.

    Returns:
        dict[str, Any] | None: Decoded token payload containing user_id,
            email, and role if valid; None if token is invalid or expired.
    """
    config = _get_config()
    secret_key = config.jwt.secret_key
    if secret_key is None:
        logger.warning("JWT_SECRET_KEY not configured for refresh token validation")
        return None
    try:
        payload: dict[str, Any] = jwt.decode(
            token,
            secret_key,
            algorithms=[config.jwt.algorithm],
        )
        logger.debug("Refresh token validated successfully")
        return payload
    except JWTError as exc:
        logger.warning("Invalid refresh token: %s", exc)
        return None
    except Exception as exc:
        logger.error("Unexpected error validating refresh token: %s", exc)
        return None


def set_secure_cookie(
    response: Response,
    key: str,
    value: str,
    max_age: int | None = None,
) -> None:
    """Set a secure cookie on the response.

    Uses security constants for httponly, secure, and samesite attributes.
    The secure attribute is configurable via environment variable.

    Args:
        response: FastAPI Response object to set cookie on.
        key: Cookie name.
        value: Cookie value.
        max_age: Cookie max age in seconds. If None, cookie becomes a session cookie.
    """
    config = get_config()
    response.set_cookie(
        key=key,
        value=value,
        httponly=COOKIE_HTTPONLY,
        secure=config.app.cookie_secure,
        samesite=COOKIE_SAMESITE,
        max_age=max_age,
    )


def delete_secure_cookie(response: Response, key: str) -> None:
    """Delete a cookie from the response.

    Uses security constants for httponly, secure, and samesite attributes.
    The secure attribute is configurable via environment variable.

    Args:
        response: FastAPI Response object to delete cookie from.
        key: Cookie name to delete.
    """
    config = get_config()
    response.delete_cookie(
        key=key,
        httponly=COOKIE_HTTPONLY,
        secure=config.app.cookie_secure,
        samesite=COOKIE_SAMESITE,
    )


# --- Token Revocation Functions ---

# The per-user withdrawal cutoff is a timestamped marker. Moving it backwards
# re-admits credentials issued between the old and new marks, so the write must
# be a single compare-and-set: a candidate at or before the stored value is
# ignored, and the TTL is never shortened below the value it is called with.
# Redis has no native "set-if-greater", so this runs as one atomic Lua script.
_REVOKE_ALL_USER_TOKENS_SCRIPT = """
local current = redis.call('GET', KEYS[1])
local candidate = tonumber(ARGV[1])
local ttl = tonumber(ARGV[2])
if current then
  local existing = tonumber(current)
  if existing and candidate <= existing then
    local remaining = redis.call('TTL', KEYS[1])
    if remaining < ttl then
      redis.call('EXPIRE', KEYS[1], ttl)
    end
    return 0
  end
end
redis.call('SET', KEYS[1], ARGV[1], 'EX', ttl)
return 1
"""


def user_revocation_marker_key(user_id: UUID) -> str:
    """Return the Redis key holding one user's withdrawal marker.

    The writer (``revoke_all_user_tokens``) and both readers
    (``is_user_tokens_revoked`` and ``are_tokens_revoked``) call this builder, so
    the key exists as one spelling instead of three f-strings.

    Args:
        user_id: The user whose marker key is wanted.

    Returns:
        str: ``USER_REVOCATION_PREFIX`` followed by the user identifier.
    """
    return f"{USER_REVOCATION_PREFIX}{user_id}"


async def revoke_token(
    redis_client: aioredis.Redis, jti: str, expires_in_seconds: int
) -> None:
    """Revoke a token by adding its jti to the Redis blacklist.

    Args:
        redis_client: Async Redis client.
        jti: JWT ID to revoke.
        expires_in_seconds: TTL for the blacklist entry in seconds.

    Raises:
        RevocationStoreUnavailableError: If the revocation store cannot be
            written. The caller must report a dependency outage rather than
            assert that revocation succeeded.
    """
    key = f"{BLACKLIST_PREFIX}{jti}"
    try:
        await redis_client.setex(key, expires_in_seconds, "revoked")
    except Exception as e:
        logger.error("Revocation store unavailable revoking token jti=%s: %s", jti, e)
        raise RevocationStoreUnavailableError(
            "Token revocation store is unavailable"
        ) from e
    logger.info("Token revoked in blacklist: jti=%s", jti)


async def revoke_refresh_token(
    redis_client: aioredis.Redis, jti: str, expires_in_seconds: int
) -> None:
    """Revoke a refresh token by adding its jti to the Redis blacklist.

    Args:
        redis_client: Async Redis client.
        jti: JWT ID to revoke.
        expires_in_seconds: TTL for the blacklist entry in seconds.

    Raises:
        RevocationStoreUnavailableError: If the revocation store cannot be
            written. The caller must report a dependency outage rather than
            assert that revocation succeeded.
    """
    key = f"{REFRESH_TOKEN_BLACKLIST_PREFIX}{jti}"
    try:
        await redis_client.setex(key, expires_in_seconds, "revoked")
    except Exception as e:
        logger.error(
            "Revocation store unavailable revoking refresh token jti=%s: %s", jti, e
        )
        raise RevocationStoreUnavailableError(
            "Refresh token revocation store is unavailable"
        ) from e
    logger.info("Refresh token revoked in blacklist: jti=%s", jti)


async def is_token_revoked(redis_client: aioredis.Redis, jti: str) -> bool:
    """Check if a token is revoked.

    Args:
        redis_client: Async Redis client.
        jti: JWT ID to check.

    Returns:
        bool: True if token is revoked, False otherwise.

    Raises:
        RevocationStoreUnavailableError: If the revocation store cannot be read.
    """
    key = f"{BLACKLIST_PREFIX}{jti}"
    try:
        exists = await redis_client.exists(key)
    except Exception as e:
        logger.error("Revocation store unavailable checking token jti=%s: %s", jti, e)
        raise RevocationStoreUnavailableError(
            "Token revocation store is unavailable"
        ) from e
    return bool(exists)


async def is_refresh_token_revoked(redis_client: aioredis.Redis, jti: str) -> bool:
    """Check if a refresh token is revoked.

    Args:
        redis_client: Async Redis client.
        jti: JWT ID to check.

    Returns:
        bool: True if token is revoked, False otherwise.

    Raises:
        RevocationStoreUnavailableError: If the revocation store cannot be read.
    """
    key = f"{REFRESH_TOKEN_BLACKLIST_PREFIX}{jti}"
    try:
        exists = await redis_client.exists(key)
    except Exception as e:
        logger.error(
            "Revocation store unavailable checking refresh token jti=%s: %s", jti, e
        )
        raise RevocationStoreUnavailableError(
            "Refresh token revocation store is unavailable"
        ) from e
    return bool(exists)


def _user_marker_is_revoked(value: Any, authenticated_at: int | None) -> bool:
    """Interpret a user-level revocation marker against a credential's origin.

    The comparison instant is the session origin fixed at sign-in: the signed
    ``session_started_at`` claim when present, otherwise a legacy token's signed
    ``iat``. ``is_user_tokens_revoked`` and ``are_tokens_revoked`` share this
    verdict so the two forms cannot drift. A ``None`` marker means "not
    revoked"; an unparseable marker fails closed; a credential with no usable
    instant fails closed; otherwise the credential is revoked only when its
    origin is at or before the marker instant.
    """
    if value is None:
        return False
    try:
        revoked_at = int(value)
    except (TypeError, ValueError):
        # Unknown value (for example a legacy "revoked" literal written by a
        # deployment that has not restarted). Fail closed so a rolling deploy
        # never re-admits sessions that were already withdrawn.
        logger.warning("Unparseable user revocation marker; failing closed")
        return True
    if authenticated_at is None:
        # A credential that cannot be dated cannot be proven newer than the
        # revocation. Fail closed.
        return True
    return authenticated_at <= revoked_at


async def are_tokens_revoked(
    redis_client: aioredis.Redis,
    jti: str | None,
    user_id: UUID,
    authenticated_at: int | None,
) -> bool:
    """Check the per-token and per-user revocation stores in one round trip.

    Both checks that protect an authenticated request are issued as a single
    pipeline execution, so they cross the wire once instead of twice. The
    verdicts are identical to calling ``is_token_revoked`` and
    ``is_user_tokens_revoked`` separately: a ``None`` from either read means
    "not revoked", a truthy token-blacklist entry means revoked, and a user
    marker that cannot be parsed or dated fails closed.

    Args:
        redis_client: Async Redis client.
        jti: JWT ID to check, or ``None`` when the token carries none.
        user_id: User ID whose revocation marker is checked.
        authenticated_at: The session origin in epoch milliseconds: the signed
            ``session_started_at`` claim when present, otherwise a legacy
            token's signed ``iat``. The refresh request time is never used.

    Returns:
        bool: True if either check says the credential must be rejected.

    Raises:
        RevocationStoreUnavailableError: If the revocation store cannot be read.
    """
    jti_key = f"{BLACKLIST_PREFIX}{jti}" if jti else None
    marker_key = user_revocation_marker_key(user_id)
    try:
        if jti_key is None:
            # No per-token check to piggyback on; one GET still beats a bare
            # sequential call because the caller issues this as its only round
            # trip either way.
            marker_value = await redis_client.get(marker_key)
            return _user_marker_is_revoked(marker_value, authenticated_at)

        async with redis_client.pipeline(transaction=False) as pipeline:
            pipeline.exists(jti_key)
            pipeline.get(marker_key)
            results = await pipeline.execute()
    except Exception as e:
        logger.error(
            "Revocation store unavailable checking revocation for user_id=%s: %s",
            user_id,
            e,
        )
        raise RevocationStoreUnavailableError(
            "Token revocation store is unavailable"
        ) from e

    token_exists, marker_value = results
    if token_exists:
        return True
    return _user_marker_is_revoked(marker_value, authenticated_at)


async def revoke_all_user_tokens(
    redis_client: aioredis.Redis, user_id: UUID, access_ttl: int, refresh_ttl: int
) -> None:
    """Revoke all tokens for a user by storing a timestamped revocation marker.

    The marker's value is the epoch **millisecond** at which the revocation
    happened. ``is_user_tokens_revoked`` compares a credential's session origin
    (also in epoch milliseconds) against it, so credentials authenticated before
    the marker are rejected while credentials authenticated afterwards (for
    example, after re-login) are accepted. Millisecond precision matters: at
    one-second granularity a re-login in the same second as the change would
    share the marker's instant and be rejected by the fail-closed comparison, so
    the two clocks must agree at a finer resolution than the requests they span.

    The write is monotonic for the same user: two revocations that race cannot
    rewind the marker to the older instant, which would re-admit credentials
    issued between the two. The compare-and-set and the TTL update run as one
    atomic Lua script. The TTL is the longer of the two token lifetimes, so the
    marker outlives the oldest still-presentable refresh credential; the write
    never shortens an existing longer TTL.

    This is what distinguishes credential rotation from deactivation, where
    every future token is blocked by the ``is_active`` checks instead.

    Args:
        redis_client: Async Redis client.
        user_id: User ID whose tokens should be revoked.
        access_ttl: TTL for access token blacklist entries.
        refresh_ttl: TTL for refresh token blacklist entries.

    Raises:
        RevocationStoreUnavailableError: If the revocation store cannot be
            written. The caller must treat this as a dependency outage, not as
            a completed revocation, so it can report the partial state (the
            credential change committed, the revocation did not).
    """
    key = user_revocation_marker_key(user_id)
    # The marker only has to outlive the oldest still-presentable token, so the
    # longer TTL is sufficient; nothing issued after it is affected.
    ttl = max(access_ttl, refresh_ttl)
    revoked_at = current_time_millis()
    # Mirrors the three revocation readers (``is_token_revoked``,
    # ``is_refresh_token_revoked``, ``is_user_tokens_revoked``): a store fault
    # is raised as the typed error so the caller can distinguish it from any
    # other failure and answer a dependency-outage response.
    try:
        await redis_client.eval(
            _REVOKE_ALL_USER_TOKENS_SCRIPT,
            1,
            key,
            str(revoked_at),
            ttl,
        )
    except Exception as e:
        logger.error(
            "Revocation store unavailable writing revocation marker user_id=%s: %s",
            user_id,
            e,
        )
        raise RevocationStoreUnavailableError(
            "Token revocation store is unavailable"
        ) from e
    logger.info("All tokens revoked for user: id=%s", user_id)


async def is_user_tokens_revoked(
    redis_client: aioredis.Redis,
    user_id: UUID,
    authenticated_at: int | None = None,
) -> bool:
    """Check whether a credential predates the user's revocation marker.

    The marker stores the epoch millisecond of the revocation. A credential is
    revoked only when its session origin is at or before that instant; a session
    authenticated later is already newer than the withdrawal and is allowed.

    Args:
        redis_client: Async Redis client.
        user_id: User ID to check.
        authenticated_at: The session origin in epoch milliseconds: the signed
            ``session_started_at`` claim when present, otherwise a legacy
            token's signed ``iat``.

    Returns:
        bool: True if the credential must be rejected, False otherwise.

    Raises:
        RevocationStoreUnavailableError: If the revocation store cannot be read.
    """
    key = user_revocation_marker_key(user_id)
    try:
        value = await redis_client.get(key)
    except Exception as e:
        logger.error(
            "Revocation store unavailable checking user marker user_id=%s: %s",
            user_id,
            e,
        )
        raise RevocationStoreUnavailableError(
            "User token revocation store is unavailable"
        ) from e
    return _user_marker_is_revoked(value, authenticated_at)
