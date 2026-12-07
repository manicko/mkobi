"""Tests for validator utility functions.

Tests:
- Password strength validation (including the bcrypt byte budget)
- Role validation
- UUID validation
- String validation
- raise_if_invalid function

Email-format validation is exercised through ``AuthService`` (see
``tests/test_auth_service.py``); the shared pattern is ``validators.EMAIL_REGEX``.
"""

import pytest

from mkobi.models.enums import UserRole
from mkobi.utils.validators import (
    canonical_email,
    raise_if_invalid,
    validate_password_or_raise,
    validate_role,
    validate_string,
    validate_uuid,
)
from mkobi.core.security import MAX_PASSWORD_LENGTH


class TestValidateRole:
    """Tests for validate_role function."""

    def test_validate_admin_role(self):
        """Test admin role returns True."""
        assert validate_role("admin") is True

    def test_validate_editor_role(self):
        """Test editor role returns True."""
        assert validate_role("editor") is True

    def test_validate_viewer_role(self):
        """Test viewer role returns True."""
        assert validate_role("viewer") is True

    def test_validate_role_with_enum(self):
        """Test UserRole enum returns True."""
        assert validate_role(UserRole.ADMIN) is True
        assert validate_role(UserRole.EDITOR) is True
        assert validate_role(UserRole.VIEWER) is True

    def test_validate_invalid_role(self):
        """Test invalid role returns False."""
        assert validate_role("superadmin") is False

    def test_validate_invalid_role_empty(self):
        """Test empty role returns False."""
        assert validate_role("") is False


class TestValidateUuid:
    """Tests for validate_uuid function."""

    def test_validate_valid_uuid(self):
        """Test valid UUID returns True."""
        assert validate_uuid("550e8400-e29b-41d4-a716-446655440000") is True

    def test_validate_valid_uuid_generated(self):
        """Test generated UUID returns True."""
        from uuid import uuid4
        test_uuid = str(uuid4())
        assert validate_uuid(test_uuid) is True

    def test_validate_invalid_uuid(self):
        """Test invalid UUID returns False."""
        assert validate_uuid("not-a-uuid") is False

    def test_validate_invalid_uuid_partial(self):
        """Test partial UUID returns False."""
        assert validate_uuid("550e8400-e29b-41d4") is False

    def test_validate_invalid_uuid_empty(self):
        """Test empty string returns False."""
        assert validate_uuid("") is False


class TestValidateString:
    """Tests for validate_string function."""

    def test_validate_valid_string(self):
        """Test valid string returns True."""
        assert validate_string("hello") is True

    def test_validate_string_min_length(self):
        """Test string meets min length returns True."""
        assert validate_string("hello", min_length=3) is True

    def test_validate_string_too_short(self):
        """Test string shorter than min length returns False."""
        assert validate_string("hi", min_length=3) is False

    def test_validate_string_max_length(self):
        """Test string within max length returns True."""
        assert validate_string("hello", max_length=10) is True

    def test_validate_string_too_long(self):
        """Test string longer than max length returns False."""
        assert validate_string("hello world", max_length=5) is False

    def test_validate_string_required_empty(self):
        """Test required empty string returns False."""
        assert validate_string("", required=True) is False

    def test_validate_string_optional_empty(self):
        """Test optional empty string returns True."""
        assert validate_string("", required=False) is True

    def test_validate_string_none_required(self):
        """Test None with required=True returns False."""
        assert validate_string(None, required=True) is False

    def test_validate_string_none_optional(self):
        """Test None with required=False returns True."""
        assert validate_string(None, required=False) is True

    def test_validate_string_not_string(self):
        """Test non-string value returns False."""
        assert validate_string(12345) is False


class TestRaiseIfInvalid:
    """Tests for raise_if_invalid function."""

    def test_raise_if_invalid_condition_true(self):
        """Test no exception raised when condition is True."""
        raise_if_invalid(True, "error")  # Should not raise

    def test_raise_if_invalid_condition_false(self):
        """Test exception raised when condition is False."""
        with pytest.raises(ValueError):
            raise_if_invalid(False, "error message")

    def test_raise_if_invalid_custom_exception(self):
        """Test custom exception type can be raised."""
        with pytest.raises(TypeError):
            raise_if_invalid(False, "custom error", exception_type=TypeError)

    def test_raise_if_invalid_message_content(self):
        """Test exception message is correct."""
        with pytest.raises(ValueError) as exc_info:
            raise_if_invalid(False, "test error message")
        assert "test error message" in str(exc_info.value)

class TestValidatePasswordOrRaise:
    """Tests for validate_password_or_raise function."""

    def test_valid_password_no_exception(self):
        """Test valid password does not raise."""
        validate_password_or_raise("SecurePass123")  # Should not raise

    def test_invalid_password_too_short_raises(self):
        """Test short password raises ValueError."""
        with pytest.raises(ValueError) as exc_info:
            validate_password_or_raise("short")
        assert "at least" in str(exc_info.value).lower()

    def test_invalid_password_no_digit_raises(self):
        """Test password without digit raises ValueError."""
        with pytest.raises(ValueError) as exc_info:
            validate_password_or_raise("NoDigitsHere")
        assert "digit" in str(exc_info.value).lower()

    def test_invalid_password_no_letter_raises(self):
        """Test password without letter raises ValueError."""
        with pytest.raises(ValueError) as exc_info:
            validate_password_or_raise("12345678")
        assert "letter" in str(exc_info.value).lower()

    def test_invalid_password_empty_raises(self):
        """Test empty password raises ValueError."""
        with pytest.raises(ValueError) as exc_info:
            validate_password_or_raise("")
        assert "required" in str(exc_info.value).lower()

    def test_min_length_parameter_is_honoured(self):
        """A custom min_length moves the boundary for the strength rule."""
        validate_password_or_raise("Short1", min_length=6)  # Should not raise
        with pytest.raises(ValueError) as exc_info:
            validate_password_or_raise("Short1", min_length=8)
        assert "at least" in str(exc_info.value).lower()


class TestPasswordByteBudget:
    """SECB-10: the mint validator must measure the bcrypt byte budget.

    The bound is bytes, not characters: a 72-character multibyte password is over
    the budget and must be refused, while a 72-byte ASCII password is accepted.
    """

    def test_72_byte_ascii_password_accepted(self):
        """Exactly the byte budget is accepted."""
        password = "a" * (MAX_PASSWORD_LENGTH - 1) + "1"
        assert len(password.encode("utf-8")) == MAX_PASSWORD_LENGTH
        validate_password_or_raise(password)  # Should not raise

    def test_73_byte_ascii_password_refused(self):
        """One byte over the budget is refused."""
        password = "a" * MAX_PASSWORD_LENGTH + "1"
        assert len(password.encode("utf-8")) == MAX_PASSWORD_LENGTH + 1
        with pytest.raises(ValueError) as exc_info:
            validate_password_or_raise(password)
        assert "too long" in str(exc_info.value).lower() or "byte" in str(
            exc_info.value
        ).lower()

    def test_72_character_multibyte_password_refused(self):
        """A 72-character password over 72 bytes is refused.

        Each 'я' is 2 bytes in UTF-8, so 69 Cyrillic characters plus 'ab1'
        is 72 characters and 141 bytes: over the budget even though the
        character count equals the limit and the strength rules are met.
        """
        password = ("я" * 69) + "ab1"
        assert len(password) == 72
        assert len(password.encode("utf-8")) > MAX_PASSWORD_LENGTH
        with pytest.raises(ValueError):
            validate_password_or_raise(password)


class TestFormContractServiceBoundaries:
    """Task 225: the description and password limits hold at the DTO boundary.

    These are the contract the client form mirrors: the dashboard description is
    bounded in Unicode code points (Python ``len``), while the password is
    bounded in UTF-8 bytes. Constructing the request models exercises the exact
    validation a live request reaches, not the helper in isolation.
    """

    def test_dashboard_description_of_200_code_points_is_accepted(self):
        """Exactly the published bound is accepted by create and update."""
        from mkobi.models.dashboard import DashboardCreate, DashboardUpdate

        description = "a" * 200
        assert DashboardCreate(name="Valid name", description=description).description == description
        assert DashboardUpdate(description=description).description == description

    def test_dashboard_description_of_201_code_points_is_refused(self):
        """One code point over the bound is refused by create and update."""
        from pydantic import ValidationError

        from mkobi.models.dashboard import DashboardCreate, DashboardUpdate

        description = "a" * 201
        with pytest.raises(ValidationError):
            DashboardCreate(name="Valid name", description=description)
        with pytest.raises(ValidationError):
            DashboardUpdate(description=description)

    def test_astral_description_counts_code_points_not_utf16_units(self):
        """200 astral characters (400 UTF-16 units) are accepted; 201 are not.

        This proves the server bound is code points: a UTF-16-unit count would
        reject 200 emoji at 400 units.
        """
        from pydantic import ValidationError

        from mkobi.models.dashboard import DashboardCreate

        accepted = "😀" * 200
        assert len(accepted) == 200
        assert DashboardCreate(name="Valid name", description=accepted).description == accepted

        refused = "😀" * 201
        with pytest.raises(ValidationError):
            DashboardCreate(name="Valid name", description=refused)

    def test_password_at_72_bytes_is_accepted_at_the_request_boundary(self):
        """A 72-byte ASCII password is accepted by the register DTO."""
        from mkobi.models.auth import RegisterRequest

        password = "a" * (MAX_PASSWORD_LENGTH - 1) + "1"
        assert len(password.encode("utf-8")) == MAX_PASSWORD_LENGTH
        request = RegisterRequest(email="user@example.com", password=password)
        assert request.password == password

    def test_password_at_73_bytes_is_refused_at_the_request_boundary(self):
        """One byte over the budget is refused by the register DTO."""
        from pydantic import ValidationError

        from mkobi.models.auth import RegisterRequest

        password = "a" * MAX_PASSWORD_LENGTH + "1"
        assert len(password.encode("utf-8")) == MAX_PASSWORD_LENGTH + 1
        with pytest.raises(ValidationError):
            RegisterRequest(email="user@example.com", password=password)

    def test_multibyte_password_over_the_byte_budget_is_refused(self):
        """A 72-code-point password over 72 bytes is refused at the boundary."""
        from pydantic import ValidationError

        from mkobi.models.auth import RegisterRequest

        password = ("я" * 69) + "ab1"
        assert len(password) == 72
        assert len(password.encode("utf-8")) > MAX_PASSWORD_LENGTH
        with pytest.raises(ValidationError):
            RegisterRequest(email="user@example.com", password=password)

    def test_missing_letter_and_missing_digit_are_refused(self):
        """The ASCII-letter and decimal-digit rules are enforced at the boundary."""
        from pydantic import ValidationError

        from mkobi.models.auth import RegisterRequest

        with pytest.raises(ValidationError):
            RegisterRequest(email="user@example.com", password="12345678")
        with pytest.raises(ValidationError):
            RegisterRequest(email="user@example.com", password="abcdefgh")

class TestCanonicalEmail:
    """Tests for the single account-identity normalization rule."""

    def test_strips_surrounding_whitespace_and_lowercases(self):
        assert canonical_email("  Admin@Example.COM  ") == "admin@example.com"

    def test_is_idempotent(self):
        once = canonical_email("Mixed.Case@Example.Com")
        assert canonical_email(once) == once

    def test_normalizes_only_and_does_not_validate_or_repair(self):
        assert canonical_email("Not-An-Address") == "not-an-address"

    def test_leaves_a_password_like_value_to_its_own_owner(self):
        password = "  SecretPass123  "
        assert canonical_email(password) != password  # rule is address-only


class TestRequestModelsCanonicalizeEmail:
    """Every identity writer DTO normalizes the validated address, not passwords."""

    def test_login_request(self):
        from mkobi.models.auth import LoginRequest

        assert LoginRequest(email="  User@Example.COM ", password="x").email == (
            "user@example.com"
        )

    def test_register_request(self):
        from mkobi.models.auth import RegisterRequest

        request = RegisterRequest(
            email="  User@Example.COM ", password="  SecretPass123  "
        )
        assert request.email == "user@example.com"
        assert request.password == "  SecretPass123  "

    def test_registration_request_create(self):
        from mkobi.models.auth import RegistrationRequestCreate

        assert RegistrationRequestCreate(
            email="  User@Example.COM "
        ).email == "user@example.com"

    def test_user_create_and_update(self):
        from mkobi.models.user import UserCreate, UserUpdate

        created = UserCreate(
            email="  User@Example.COM ", password="SecretPass123", role=UserRole.VIEWER
        )
        assert created.email == "user@example.com"

        updated = UserUpdate(email="  Other@Example.COM ")
        assert updated.email == "other@example.com"
        assert UserUpdate().email is None

    def test_user_create_request(self):
        from mkobi.models.user import UserCreateRequest

        request = UserCreateRequest(
            email="  User@Example.COM ",
            password="SecretPass123",
            role=UserRole.VIEWER,
        )
        assert request.email == "user@example.com"
