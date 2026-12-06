"""Utilities for data validation.

Provides the shared email-format pattern, the single canonical account-identity
rule, the published and enforced password policy, and the one raising validator
for the user-role vocabulary. Used for centralized validation throughout the
application.
"""

import logging
import re
from typing import Any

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


def validate_user_role(role: str | UserRole) -> UserRole:
    """Validate a role against the user-role vocabulary and return the member.

    Args:
        role: Role to validate, as a raw string or an existing ``UserRole``.

    Returns:
        The ``UserRole`` member corresponding to ``role``.

    Raises:
        ValueError: If ``role`` is not a valid user role.

    Example:
        >>> validate_user_role("admin")
        <UserRole.ADMIN: 'admin'>
    """
    try:
        return UserRole(role)
    except ValueError as err:
        logger.error(
            "Invalid role",
            extra={"role": role, "allowed_roles": [e.value for e in UserRole]},
        )
        raise ValueError(
            f"Invalid role: '{role}'. "
            f"Allowed values: {', '.join([e.value for e in UserRole])}"
        ) from err


def validate_password_or_raise(
    password: str, min_length: int = PASSWORD_MIN_LENGTH
) -> None:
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
