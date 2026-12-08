from datetime import datetime
from uuid import UUID

from pydantic import (
    BaseModel,
    ConfigDict,
    EmailStr,
    Field,
    computed_field,
    field_validator,
)

from mkobi.models.enums import UserRole
from mkobi.utils.validators import (
    canonical_email,
    password_policy_schema_extra,
    validate_password_or_raise,
)


class UserBase(BaseModel):
    """Base user model."""

    email: EmailStr
    role: UserRole

    model_config = ConfigDict(
        from_attributes=True,
        json_schema_extra={
            "example": {
                "email": "user@example.com",
                "role": UserRole.VIEWER,
            }
        },
    )


class UserCreate(UserBase):
    """Model for creating new user."""

    password: str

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
        """Refuse a password the hasher cannot represent (SECB-10)."""
        validate_password_or_raise(v)
        return v

    @field_validator("email")
    @classmethod
    def canonicalize_email(cls, value: str) -> str:
        """Store the canonical account identity for the validated address."""
        return canonical_email(value)


class UserRead(UserBase):
    """Model for reading user data (without password)."""

    id: UUID
    is_active: bool
    created_at: datetime
    updated_at: datetime | None = None
    force_password_change: bool = False

    @computed_field  # type: ignore[prop-decorator]
    @property
    def display_name(self) -> str:
        """Derive display name from email prefix (text before @)."""
        email_str = self.email.split("@")[0]
        assert isinstance(email_str, str)
        return email_str

    model_config = ConfigDict(
        from_attributes=True,
        json_schema_extra={
            "example": {
                "id": "550e8400-e29b-41d4-a716-446655440000",
                "email": "user@example.com",
                "role": UserRole.VIEWER,
                "created_at": "2026-04-24T16:02:46+03:00",
                "updated_at": "2026-04-24T16:02:46+03:00",
            }
        },
    )


class UserDB(UserBase):
    """User model for database (with password hash)."""

    id: UUID
    password_hash: str
    is_active: bool
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(
        from_attributes=True,
        json_schema_extra={
            "example": {
                "id": "550e8400-e29b-41d4-a716-446655440000",
                "email": "user@example.com",
                "password_hash": "$2b$12$examplehash",
                "role": UserRole.VIEWER,
                "created_at": "2026-04-24T16:02:46+03:00",
                "updated_at": "2026-04-24T16:02:46+03:00",
            }
        },
    )


class UserUpdate(BaseModel):
    """Model for updating user."""

    email: EmailStr | None = None
    role: UserRole | None = None
    password: str | None = None

    model_config = ConfigDict(
        from_attributes=True,
        json_schema_extra={
            "example": {
                "email": "newemail@example.com",
                "role": UserRole.EDITOR,
                "password": "new_secure_password",
            }
        },
    )

    @field_validator("password")
    @classmethod
    def validate_password_field(cls, v: str | None) -> str | None:
        """Refuse a password the hasher cannot represent (SECB-10)."""
        if v is not None:
            validate_password_or_raise(v)
        return v

    @field_validator("email")
    @classmethod
    def canonicalize_email(cls, value: str | None) -> str | None:
        """Store the canonical account identity for the validated address."""
        if value is None:
            return None
        return canonical_email(value)


class UserCreateRequest(BaseModel):
    """Request model for creating a new user.

    A closed write envelope with no open extension map: ``extra="forbid"``
    refuses an undeclared top-level key with a field-level 422.
    """

    email: EmailStr
    password: str = Field(json_schema_extra=password_policy_schema_extra)
    role: UserRole

    model_config = ConfigDict(
        extra="forbid",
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
        """Refuse a password the hasher cannot represent (SECB-10)."""
        validate_password_or_raise(v)
        return v

    @field_validator("email")
    @classmethod
    def canonicalize_email(cls, value: str) -> str:
        """Store the canonical account identity for the validated address."""
        return canonical_email(value)


class UserUpdateRequest(BaseModel):
    """Request model for updating user role.

    Shared by the deprecated ``PUT /users/{user_id}`` route and
    ``PATCH /admin/users/{user_id}/role``; both are closed write envelopes, so
    ``extra="forbid"`` applies to both and an undeclared top-level key is a
    field-level 422.
    """

    role: UserRole

    model_config = ConfigDict(
        extra="forbid",
        from_attributes=True,
        json_schema_extra={
            "example": {
                "role": UserRole.EDITOR,
            }
        },
    )


class UserUpdateActiveRequest(BaseModel):
    """Request model for updating user active status.

    A closed write envelope: ``extra="forbid"`` refuses an undeclared top-level
    key with a field-level 422.
    """

    is_active: bool

    model_config = ConfigDict(
        extra="forbid",
        from_attributes=True,
        json_schema_extra={
            "example": {
                "is_active": False,
            }
        },
    )
