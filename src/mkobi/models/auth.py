from datetime import datetime
from typing import Final
from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator, model_validator
from uuid import UUID

from mkobi.models.enums import RegistrationStatus, UserRole
from mkobi.models.user import UserRead
from mkobi.utils.validators import password_policy_schema_extra, validate_password_or_raise


# 256 KiB ceiling for the whole credential envelope of the anonymous auth body
# routes (JSON login, form login and registration request). It is an internal
# technical constant, not an ENV setting: the transport admission middleware
# (``mkobi.core.request_body_admission``) and the DTO byte bound below must agree
# on one value, so it lives in the module that owns the credential DTOs. Plan 15
# consumes this bound for the change-password current-password field and must not
# re-add a second copy.
MAX_AUTH_ENVELOPE_BYTES: Final[int] = 262144


def validate_credential_envelope(value: str, *, field_name: str) -> str:
    """Reject a credential string above the auth-envelope UTF-8 byte ceiling.

    The bound is measured in encoded bytes rather than characters so a
    multi-byte payload cannot slip past the transport ceiling's intent. Raising
    ``ValueError`` lets Pydantic report an ordinary 422 validation failure,
    matching the JSON DTO path.

    Args:
        value: The submitted credential string.
        field_name: Field name used in the validation message.

    Returns:
        str: The unchanged value when it is within the ceiling.

    Raises:
        ValueError: When the value's UTF-8 encoding exceeds the ceiling.
    """
    if len(value.encode("utf-8")) > MAX_AUTH_ENVELOPE_BYTES:
        raise ValueError(f"{field_name} exceeds the maximum allowed size")
    return value


class LoginRequest(BaseModel):
    """Login request model."""

    email: EmailStr
    password: str

    @field_validator("password")
    @classmethod
    def validate_password_envelope(cls, v: str) -> str:
        """Bound the submitted password to the auth-envelope byte ceiling."""
        return validate_credential_envelope(v, field_name="password")

    model_config = ConfigDict(
        from_attributes=True,
        json_schema_extra={
            "example": {
                "email": "user@example.com",
                "password": "secure_password123",
            }
        },
    )


class TempPasswordRetrievalRequest(BaseModel):
    """Request body for the temp-password retrieval operation.

    The handle is carried in the body so it never reaches the request line and,
    therefore, never appears in the application access log.
    """

    retrieval_token: str

    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "retrieval_token": "a1b2c3d4-e5f6-7890-abcd-ef1234567890",
            }
        },
    )


class RegistrationRequestCreate(BaseModel):
    """Registration request model."""

    email: EmailStr

    model_config = ConfigDict(
        from_attributes=True,
        json_schema_extra={
            "example": {
                "email": "user@example.com",
            }
        },
    )


class RegistrationRequestResponse(BaseModel):
    """Registration request response model."""

    id: UUID
    email: EmailStr
    status: RegistrationStatus

    model_config = ConfigDict(
        from_attributes=True,
        json_schema_extra={
            "example": {
                "id": "550e8400-e29b-41d4-a716-446655440000",
                "email": "user@example.com",
                "status": "pending",
            }
        },
    )


class RegistrationRequestItem(BaseModel):
    """Registration request item for admin listing."""

    id: UUID
    email: EmailStr
    status: RegistrationStatus
    requested_by_ip: str | None = None
    reviewed_by: UUID | None = None
    reviewed_at: datetime | None = None
    created_at: datetime

    model_config = ConfigDict(
        from_attributes=True,
        json_schema_extra={
            "example": {
                "id": "550e8400-e29b-41d4-a716-446655440000",
                "email": "user@example.com",
                "status": "pending",
                "requested_by_ip": "192.168.1.1",
                "reviewed_by": None,
                "reviewed_at": None,
                "created_at": "2026-04-24T16:02:46+03:00",
            }
        },
    )

    @field_validator("requested_by_ip", mode="before")
    @classmethod
    def serialize_ip(cls, v: object) -> str | None:
        """Convert IP address object to string representation."""
        if v is None:
            return None
        return str(v)


class RegisterRequest(BaseModel):
    """Register request model."""

    email: EmailStr
    password: str = Field(json_schema_extra=password_policy_schema_extra)
    role: UserRole = UserRole.VIEWER

    model_config = ConfigDict(
        from_attributes=True,
        json_schema_extra={
            "example": {
                "email": "user@example.com",
                "password": "secure_password123",
                "role": UserRole.VIEWER,
            }
        },
    )

    @field_validator("password")
    @classmethod
    def validate_password_field(cls, v: str) -> str:
        """Validate password meets strength requirements."""
        validate_password_or_raise(v)
        return v


class Token(BaseModel):
    """Access token model."""

    access_token: str
    token_type: str

    model_config = ConfigDict(
        from_attributes=True,
        json_schema_extra={
            "example": {
                "access_token": "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9...",
                "token_type": "bearer",
            }
        },
    )


class TokenWithUser(Token):
    """Access token model with user data."""

    user: UserRead

    model_config = ConfigDict(
        from_attributes=True,
        json_schema_extra={
            "example": {
                "access_token": "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9...",
                "token_type": "bearer",
                "user": {
                    "id": "550e8400-e29b-41d4-a716-446655440000",
                    "email": "user@example.com",
                    "role": "viewer",
                    "created_at": "2026-04-24T16:02:46+03:00",
                },
            }
        },
    )


class TokenData(BaseModel):
    """Token data model."""

    email: EmailStr | None = None
    user_id: UUID | None = None

    model_config = ConfigDict(
        from_attributes=True,
        json_schema_extra={
            "example": {
                "email": "user@example.com",
                "user_id": "550e8400-e29b-41d4-a716-446655440000",
            }
        },
    )


class ChangePasswordRequest(BaseModel):
    """Password change request model."""

    current_password: str
    new_password: str = Field(json_schema_extra=password_policy_schema_extra)
    confirm_password: str

    model_config = ConfigDict(
        from_attributes=True,
        json_schema_extra={
            "example": {
                "current_password": "old_password123",
                "new_password": "new_secure_password456",
                "confirm_password": "new_secure_password456",
            }
        },
    )

    @model_validator(mode="after")
    def check_passwords_match(self) -> "ChangePasswordRequest":
        """Validate that new password matches confirmation."""
        if self.new_password != self.confirm_password:
            raise ValueError("Passwords do not match")
        return self

    @field_validator("current_password")
    @classmethod
    def validate_current_password_envelope(cls, v: str) -> str:
        """Bound the current password to the auth-envelope byte ceiling.

        The verification path still applies bcrypt's own truncation; this only
        stops an oversized envelope from reaching it, matching the transport
        bound plan 15 relies on.
        """
        return validate_credential_envelope(v, field_name="current_password")

    @field_validator("new_password")
    @classmethod
    def validate_new_password_field(cls, v: str) -> str:
        """Validate new password meets strength requirements."""
        validate_password_or_raise(v)
        return v


class SuccessResponse(BaseModel):
    """Standardized success response model."""

    message: str

    model_config = ConfigDict(
        from_attributes=True,
        json_schema_extra={
            "example": {
                "message": "Logged out successfully",
            }
        },
    )


class TempPasswordResponse(BaseModel):
    """Response for a one-time temporary password retrieval.

    Names the ``temp_password`` field so the published document describes the
    credential handle rather than an open object. The handle is deleted from the
    store after the first successful retrieval.
    """

    temp_password: str

    model_config = ConfigDict(
        from_attributes=True,
        json_schema_extra={
            "example": {
                "temp_password": "Xy7#mK2!pQ9",
            }
        },
    )


class CredentialIssuedResponse(BaseModel):
    """Response for a freshly issued temporary credential.

    Shared by the admin password reset and the registration-request approval:
    both provision a temporary password and return the same handle the caller
    must present to ``/admin/temp-passwords`` to read it back. ``credential_stored``
    reports whether the write to the credential store was attempted without a
    fault; it is ``False`` when the store failed open, in which case
    ``retrieval_token`` may not be a working handle even though the credential
    change itself landed.
    """

    message: str
    user_id: str
    retrieval_token: str
    credential_stored: bool

    model_config = ConfigDict(
        from_attributes=True,
        json_schema_extra={
            "example": {
                "message": "Password reset successfully",
                "user_id": "550e8400-e29b-41d4-a716-446655440000",
                "retrieval_token": "b2f1c9a4e7",
                "credential_stored": True,
            }
        },
    )
