"""Utilities for data validation.

Provides the email-format pattern and functions for checking roles, UUIDs,
strings and password strength. Used for centralized validation throughout the
application.
"""

import logging
import re
from typing import Any
from uuid import UUID

from mkobi.models.enums import UserRole

logger = logging.getLogger(__name__)

# Regular expression for email validation
EMAIL_REGEX = re.compile(r"^[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$")

# Public password policy. The OpenAPI field metadata built by
# ``password_policy_schema_extra`` imports these values, and
# ``validate_password_or_raise`` enforces the same rules, so the published
# contract cannot drift from the validation it describes.
PASSWORD_MIN_LENGTH: int = 8
PASSWORD_REQUIRES_ASCII_LETTER: bool = True
PASSWORD_REQUIRES_DECIMAL_DIGIT: bool = True


def password_policy_schema_extra(schema: dict[str, Any]) -> None:
    """Publish the password policy as allow-listed OpenAPI field metadata.

    Standard JSON Schema keywords cannot express "at least one ASCII letter",
    "at least one decimal digit" or a UTF-8 byte ceiling, so the policy travels
    as a single namespaced extension. The TypeScript contract generator projects
    this extension into the client form schema; the server validator remains the
    authority for every request.

    The byte ceiling is imported lazily from its owner (``mkobi.core.security``)
    when the schema is generated, for the same reason the validator imports it at
    call time: a module-level import would close a circular import through
    ``mkobi.config`` and ``mkobi.models``.
    """
    from mkobi.core.security import MAX_PASSWORD_LENGTH

    schema["x-password-policy"] = {
        "minLength": PASSWORD_MIN_LENGTH,
        "maxBytes": MAX_PASSWORD_LENGTH,
        "requiresAsciiLetter": PASSWORD_REQUIRES_ASCII_LETTER,
        "requiresDecimalDigit": PASSWORD_REQUIRES_DECIMAL_DIGIT,
    }


def canonical_email(value: str) -> str:
    """Return the canonical account identity for an already-validated address.

    The application keeps exactly one lower-case rule for account identities:
    surrounding whitespace is stripped and the address is lower-cased. It is
    applied to a value that has already passed the request-level address
    predicate (``pydantic.EmailStr``), so it never invents, repairs or
    re-interprets an address; in particular the punycode domain normalization
    that ``EmailStr`` performs has already happened. Passwords, identifiers and
    roles are never passed through this function.

    The stored value and every lookup use this same function, so the existing
    byte-exact unique constraints over canonical values are the concurrency
    guard; no functional index re-applies a second case transform.

    Args:
        value: A validated email address.

    Returns:
        The canonical form actually stored and compared: ``strip().lower()``.

    Example:
        >>> canonical_email("  Admin@Example.COM ")
        'admin@example.com'
    """
    return value.strip().lower()


def validate_role(role: str | UserRole) -> bool:
    """Check if role is valid.

    Args:
        role: Role to validate (string or UserRole).

    Returns:
        True if role is valid, False otherwise.

    Example:
        >>> validate_role("admin")
        True
        >>> validate_role("invalid_role")
        False
    """
    try:
        if isinstance(role, UserRole):
            return True
        UserRole(role)
        return True
    except (ValueError, TypeError):
        logger.warning("Invalid role: %s", role)
        return False


def validate_uuid(uuid_str: str) -> bool:
    """Check if string is a valid UUID.

    Args:
        uuid_str: String to validate.

    Returns:
        True if string is a valid UUID, False otherwise.

    Example:
        >>> validate_uuid("550e8400-e29b-41d4-a716-446655440000")
        True
        >>> validate_uuid("not-a-uuid")
        False
    """
    try:
        UUID(uuid_str)
        return True
    except (ValueError, AttributeError):
        logger.warning("Invalid UUID: %s", uuid_str)
        return False


def validate_string(
    value: str,
    min_length: int = 0,
    max_length: int | None = None,
    required: bool = True,
) -> bool:
    """Check string against criteria.

    Args:
        value: String to validate.
        min_length: Minimum string length.
        max_length: Maximum string length (None - no limit).
        required: Whether field is required.

    Returns:
        True if string is valid, False otherwise.

    Example:
        >>> validate_string("hello", min_length=1, max_length=10)
        True
        >>> validate_string("", required=True)
        False
    """
    if value is None:
        if required:
            logger.warning("String is required but None was received")
            return False
        return True

    if not isinstance(value, str):
        logger.warning("Value is not a string: %s", type(value))
        return False

    if required and len(value) == 0:
        logger.warning("String cannot be empty")
        return False

    if len(value) < min_length:
        logger.warning(
            "String too short: %s < %s", len(value), min_length
        )
        return False

    if max_length is not None and len(value) > max_length:
        logger.warning(
            "String too long: %s > %s", len(value), max_length
        )
        return False

    return True


def validate_password_or_raise(password: str, min_length: int = PASSWORD_MIN_LENGTH) -> None:
    """Validate password and raise ValueError if invalid.

    Enforces the bcrypt byte budget in addition to the strength rules, because
    the hasher cannot represent more than ``MAX_PASSWORD_LENGTH`` bytes: a value
    beyond it would be silently truncated at mint time, letting a later submitter
    who supplies only the truncated prefix authenticate. The check is bytes, not
    characters, so a multibyte password under the character limit but over the
    byte budget is refused.

    The byte constant is read from its owning module (``mkobi.core.security``) at
    call time rather than imported at module load: ``mkobi.config`` imports
    ``mkobi.models`` during its own import, and this module is reached from
    ``mkobi.models.auth``, so a top-level import of ``mkobi.core.security`` (which
    imports ``mkobi.config``) would close a circular import.

    Args:
        password: Password to validate.
        min_length: Minimum password length.

    Raises:
        ValueError: If password does not meet strength requirements or exceeds
            the bcrypt byte budget.
    """
    from mkobi.core.security import MAX_PASSWORD_LENGTH

    if not password or not isinstance(password, str):
        raise ValueError("Password is required")

    if len(password) < min_length:
        raise ValueError(f"Password must be at least {min_length} characters long")

    if not re.search(r"\d", password):
        raise ValueError("Password must contain at least one digit")

    if not re.search(r"[a-zA-Z]", password):
        raise ValueError("Password must contain at least one letter")

    if len(password.encode("utf-8")) > MAX_PASSWORD_LENGTH:
        raise ValueError(
            f"Password is too long: at most {MAX_PASSWORD_LENGTH} bytes are allowed"
        )

    return None

def raise_if_invalid(condition: bool, message: str, exception_type: type = ValueError) -> None:
    """Raise exception if condition is false.

    Args:
        condition: Condition to check.
        message: Error message.
        exception_type: Exception type.

    Raises:
        exception_type: If condition is False.
    """
    if not condition:
        logger.error("Validation error: %s", message)
        raise exception_type(message)
